"""Offline transaction tests; every prefix and executable is temporary."""
import base64
import json
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import notification_files as nf


class NotificationFileTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.prefix = self.root / "prefix"
        self.target = self.prefix / nf.TARGET
        self.target.parent.mkdir(parents=True)
        self.original = b"synthetic original executable\n"
        self.modified = b"synthetic diagnostic executable\n"
        self.target.write_bytes(self.original)
        self.target.chmod(0o751)
        self.candidate = self.root / "candidate.exe"
        self.candidate.write_bytes(self.modified)
        self.state = self.root / "state"
        self.state.mkdir(mode=0o700)
        self.options = {
            "prefix": self.prefix, "target": nf.TARGET,
            "candidate": self.candidate, "state": self.state,
            "original_sha256": nf.sha256(self.original),
            "candidate_sha256": nf.sha256(self.modified),
        }

    def prepare(self):
        return nf.prepare(**self.options)

    def apply(self):
        return nf.apply(self.state, confirm_processes_stopped=True)

    def restore(self):
        return nf.restore(self.state)

    def mode(self, path):
        return stat.S_IMODE(path.stat().st_mode)

    def test_prepare_private_backup_and_no_target_change(self):
        inode = self.target.stat().st_ino
        self.prepare()
        self.assertEqual(self.target.stat().st_ino, inode)
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertEqual((self.state / nf.BACKUP).read_bytes(), self.original)
        for name in (nf.RECORD, nf.BACKUP, ".lock"):
            self.assertEqual(self.mode(self.state / name), 0o600)
        record = json.loads((self.state / nf.RECORD).read_text())
        self.assertEqual(record["original_mode"], 0o751)
        self.assertEqual(nf.status(self.state)["target_content"], "original")

    def test_unknown_original_and_candidate_hash_rejected(self):
        for name in ("original_sha256", "candidate_sha256"):
            with self.subTest(name=name):
                options = dict(self.options, **{name: "0" * 64})
                with self.assertRaisesRegex(ValueError, "SHA256 mismatch"):
                    nf.prepare(**options)
                self.assertFalse((self.state / nf.RECORD).exists())
                self.assertEqual(self.target.read_bytes(), self.original)

    def test_candidate_tampering_rejected_before_apply(self):
        self.prepare()
        self.candidate.write_bytes(b"unexpected change")
        with self.assertRaisesRegex(ValueError, "SHA256 mismatch"):
            self.apply()
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_target_changed_before_apply_is_not_overwritten(self):
        self.prepare()
        self.target.write_bytes(b"external upgrade")
        with self.assertRaisesRegex(ValueError, "SHA256 mismatch"):
            self.apply()
        self.assertEqual(self.target.read_bytes(), b"external upgrade")

    def test_target_changed_during_copy_is_not_overwritten(self):
        self.prepare()
        real_write = nf.atomic_write

        def changed(path, data, mode, before_replace=None, xattrs=None,
                    owner=None):
            self.target.write_bytes(b"concurrent upgrade")
            return real_write(path, data, mode, before_replace, xattrs, owner)

        with patch.object(nf, "atomic_write", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "SHA256 mismatch"):
                self.apply()
        self.assertEqual(self.target.read_bytes(), b"concurrent upgrade")
        self.assertEqual(list(self.target.parent.glob(".*.exe.*")), [])

    def test_symlink_target_rejected(self):
        alias = self.root / "other.exe"
        self.target.rename(alias)
        self.target.symlink_to(alias)
        with self.assertRaisesRegex(ValueError, "symlink"):
            self.prepare()
        self.assertEqual(alias.read_bytes(), self.original)

    def test_symlink_candidate_rejected(self):
        real = self.root / "real-candidate.exe"
        self.candidate.rename(real)
        self.candidate.symlink_to(real)
        with self.assertRaisesRegex(ValueError, "symlink"):
            self.prepare()

    def test_symlink_prefix_and_target_parent_rejected(self):
        other = self.root / "other-prefix"
        self.prefix.rename(other)
        self.prefix.symlink_to(other, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "symlink"):
            self.prepare()
        self.prefix.unlink()
        other.rename(self.prefix)
        real = self.root / "real-system32"
        self.target.parent.rename(real)
        self.target.parent.symlink_to(real, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "symlink"):
            self.prepare()

    def test_symlink_target_after_prepare_rejected(self):
        self.prepare()
        alias = self.root / "alias.exe"
        self.target.rename(alias)
        self.target.symlink_to(alias)
        for action in (self.apply, self.restore):
            with self.subTest(action=action):
                with self.assertRaisesRegex(ValueError, "symlink"):
                    action()
        self.assertEqual(alias.read_bytes(), self.original)

    def test_hard_link_alias_not_modified_by_apply_or_restore(self):
        alias = self.root / "shared-original.exe"
        os.link(self.target, alias)
        original_inode = alias.stat().st_ino
        self.prepare()
        self.apply()
        self.assertEqual(alias.stat().st_ino, original_inode)
        self.assertEqual(alias.read_bytes(), self.original)
        self.assertEqual(self.mode(alias), 0o751)
        self.assertNotEqual(self.target.stat().st_ino, original_inode)
        modified_alias = self.root / "shared-candidate.exe"
        os.link(self.target, modified_alias)
        self.restore()
        self.assertEqual(modified_alias.read_bytes(), self.modified)
        self.assertEqual(alias.read_bytes(), self.original)
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_restore_exact_content_mode_and_idempotence(self):
        info = self.target.stat()
        self.prepare()
        self.apply()
        self.assertEqual(self.target.read_bytes(), self.modified)
        self.assertEqual(self.mode(self.target), 0o751)
        self.assertEqual(self.target.stat().st_uid, info.st_uid)
        self.assertEqual(self.target.stat().st_gid, info.st_gid)
        self.target.chmod(0o700)
        self.restore()
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertEqual(self.mode(self.target), 0o751)
        restored_inode = self.target.stat().st_ino
        self.restore()
        self.assertEqual(self.target.stat().st_ino, restored_inode)
        self.assertEqual(nf.status(self.state)["phase"], "restored")

    def test_original_content_with_changed_mode_is_repaired(self):
        self.prepare()
        self.target.chmod(0o600)
        self.restore()
        self.assertEqual(self.mode(self.target), 0o751)

    def test_xattrs_preserved_and_repaired(self):
        name = "user.notification_test"
        try:
            os.setxattr(self.target, name, b"original metadata\x00\xff")
        except OSError as error:
            self.skipTest(f"xattrs unavailable: {error}")
        self.prepare()
        self.apply()
        self.assertEqual(os.getxattr(self.target, name),
                         b"original metadata\x00\xff")
        os.setxattr(self.target, name, b"changed metadata")
        os.setxattr(self.target, "user.extra", b"must disappear")
        self.restore()
        self.assertEqual(os.getxattr(self.target, name),
                         b"original metadata\x00\xff")
        self.assertNotIn("user.extra", os.listxattr(self.target))
        os.removexattr(self.target, name)
        self.restore()
        self.assertEqual(os.getxattr(self.target, name),
                         b"original metadata\x00\xff")

    def test_xattr_restore_failure_leaves_current_file_intact(self):
        try:
            os.setxattr(self.target, "user.test", b"metadata")
        except OSError as error:
            self.skipTest(f"xattrs unavailable: {error}")
        self.prepare()
        with patch.object(nf.os, "setxattr", side_effect=OSError("denied")):
            with self.assertRaisesRegex(OSError, "denied"):
                self.apply()
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertEqual(list(self.target.parent.iterdir()), [self.target])

    def test_posix_acl_preserved(self):
        # Linux ACL xattr version 2; add a named user without granting write.
        entries = [(1, 7, 0xffffffff), (2, 4, os.getuid()),
                   (4, 5, 0xffffffff), (16, 5, 0xffffffff),
                   (32, 1, 0xffffffff)]
        acl = struct.pack("<I", 2) + b"".join(
            struct.pack("<HHI", *entry) for entry in entries
        )
        name = "system.posix_acl_access"
        try:
            os.setxattr(self.target, name, acl)
        except OSError as error:
            self.skipTest(f"POSIX ACL unavailable: {error}")
        self.prepare()
        self.apply()
        self.assertEqual(os.getxattr(self.target, name), acl)
        os.removexattr(self.target, name)
        self.restore()
        self.assertEqual(os.getxattr(self.target, name), acl)
        self.assertEqual(self.mode(self.target), 0o751)

    def acl_attrs(self, name, tag, identity):
        data = struct.pack("<IHHI", 2, tag, 7, identity)
        return {name: base64.b64encode(data).decode()}

    def test_unmapped_named_acl_rejected_for_access_and_default(self):
        for name in ("system.posix_acl_access", "system.posix_acl_default"):
            for tag in (2, 8):
                with self.subTest(name=name, tag=tag):
                    attrs = self.acl_attrs(name, tag, 0xffffffff)
                    with self.assertRaisesRegex(ValueError, "unmapped"):
                        nf.validate_xattrs(attrs)
            # Object, mask and other entries intentionally have no identity.
            for tag in (1, 4, 16, 32):
                nf.validate_xattrs(self.acl_attrs(name, tag, 0xffffffff))
            for tag in (2, 8):
                nf.validate_xattrs(self.acl_attrs(name, tag, 959))

    def test_prepare_rejects_unmapped_acl_before_backup(self):
        attrs = self.acl_attrs("system.posix_acl_access", 2, 0xffffffff)
        with patch.object(nf, "verified",
                          return_value=(self.original, 0o751, attrs)):
            with self.assertRaisesRegex(ValueError, "host user namespace"):
                self.prepare()
        self.assertFalse((self.state / nf.RECORD).exists())
        self.assertFalse((self.state / nf.BACKUP).exists())
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_load_rejects_preexisting_unmapped_acl_before_replace(self):
        self.prepare()
        path = self.state / nf.RECORD
        record = json.loads(path.read_text())
        record["original_xattrs"] = self.acl_attrs(
            "system.posix_acl_access", 2, 0xffffffff,
        )
        path.write_text(json.dumps(record))
        for action in (self.apply, self.restore):
            with self.subTest(action=action):
                with self.assertRaisesRegex(ValueError, "unmapped"):
                    action()
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_restore_conflict_never_overwrites(self):
        self.prepare()
        self.apply()
        self.target.write_bytes(b"unrelated third version")
        with self.assertRaisesRegex(ValueError, "conflict"):
            self.restore()
        self.assertEqual(self.target.read_bytes(), b"unrelated third version")
        self.assertEqual(nf.status(self.state)["target_content"], "conflict")

    def test_restore_does_not_need_candidate_after_prepare(self):
        self.prepare()
        self.apply()
        self.candidate.unlink()
        self.restore()
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_backup_tampering_blocks_apply_and_restore(self):
        self.prepare()
        (self.state / nf.BACKUP).write_bytes(b"corrupt backup")
        for action in (self.apply, self.restore):
            with self.subTest(action=action):
                with self.assertRaisesRegex(ValueError, "SHA256 mismatch"):
                    action()
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_unsafe_state_directory_rejected(self):
        self.state.chmod(0o755)
        with self.assertRaisesRegex(ValueError, "mode 700"):
            self.prepare()
        self.state.chmod(0o700)
        with patch.object(nf.os, "getuid", return_value=os.getuid() + 1):
            with self.assertRaisesRegex(ValueError, "owned"):
                self.prepare()

    def test_symlink_state_and_backup_rejected(self):
        real = self.root / "real-state"
        self.state.rename(real)
        self.state.symlink_to(real, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "symlink"):
            self.prepare()
        self.state.unlink()
        real.rename(self.state)
        self.prepare()
        (self.state / nf.BACKUP).unlink()
        (self.state / nf.BACKUP).symlink_to(self.target)
        with self.assertRaisesRegex(ValueError, "symlink"):
            self.apply()

    def test_wrong_target_and_relative_paths_rejected(self):
        cases = [
            {"target": "drive_c/windows/explorer.exe"},
            {"target": str(self.target)},
            {"target": "../" + nf.TARGET},
            {"candidate": Path("relative.exe")},
            {"prefix": Path("relative")},
        ]
        for extra in cases:
            with self.subTest(extra=extra):
                with self.assertRaises(ValueError):
                    nf.prepare(**dict(self.options, **extra))

    def test_system_prefix_rejected_before_target_lookup(self):
        for prefix in (Path("/"), Path("/usr")):
            with self.subTest(prefix=prefix):
                with self.assertRaisesRegex(ValueError, "system paths"):
                    nf.target_path(prefix, nf.TARGET)

    def test_non_regular_candidate_rejected(self):
        self.candidate.unlink()
        self.candidate.mkdir()
        with self.assertRaisesRegex(ValueError, "wrong file type"):
            self.prepare()

    def test_only_apply_requires_explicit_process_confirmation(self):
        self.prepare()
        with self.assertRaisesRegex(ValueError, "confirm"):
            nf.apply(self.state)
        self.apply()
        # A mapped candidate may survive; this confirms only on-disk recovery.
        self.assertEqual(nf.restore(self.state)["scope"], "on-disk file only")
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_recovery_when_record_update_was_interrupted(self):
        self.prepare()
        with patch.object(nf, "write_record", side_effect=OSError("crash")):
            with self.assertRaisesRegex(OSError, "crash"):
                self.apply()
        self.assertEqual(nf.status(self.state)["phase"], "prepared")
        self.assertEqual(nf.status(self.state)["target_content"], "candidate")
        self.restore()
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_replace_failure_keeps_original_and_cleans_temporary(self):
        self.prepare()
        with patch.object(nf.os, "replace", side_effect=OSError("crash")):
            with self.assertRaisesRegex(OSError, "crash"):
                self.apply()
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertEqual(list(self.target.parent.iterdir()), [self.target])

    def test_prepare_refuses_overwriting_existing_transaction(self):
        self.prepare()
        record = (self.state / nf.RECORD).read_bytes()
        with self.assertRaisesRegex(ValueError, "already contains"):
            self.prepare()
        self.assertEqual((self.state / nf.RECORD).read_bytes(), record)

    def test_lock_refuses_parallel_commands(self):
        with nf.locked(self.state):
            with self.assertRaisesRegex(ValueError, "another transaction"):
                self.prepare()

    def test_cli_prepare_apply_status_restore(self):
        script = Path(nf.__file__)

        def run(command, *extra):
            result = subprocess.run(
                [sys.executable, str(script), command, "--state",
                 str(self.state), *extra], capture_output=True, text=True,
                check=True,
            )
            return json.loads(result.stdout)

        arguments = []
        for key, value in self.options.items():
            if key != "state":
                arguments.extend(("--" + key.replace("_", "-"), str(value)))
        self.assertEqual(run("prepare", *arguments)["phase"], "prepared")
        self.assertEqual(run("apply", "--confirm-processes-stopped")["phase"],
                         "applied")
        self.assertEqual(run("status")["target_content"], "candidate")
        self.assertEqual(run("restore")["phase"], "restored")


if __name__ == "__main__":
    unittest.main()
