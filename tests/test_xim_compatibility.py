"""Verify build provenance cannot cross libX11 versions or changed outputs."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "xim_compatibility", ROOT / "modules/xim-reconnect/compatibility.py",
)
COMPAT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(COMPAT)
INSTALL = importlib.util.spec_from_file_location(
    "xim_install", ROOT / "modules/xim-reconnect/install-existing.py",
)
INSTALLER = importlib.util.module_from_spec(INSTALL)
with patch.dict(sys.modules, {"compatibility": COMPAT}):
    INSTALL.loader.exec_module(INSTALLER)


class CompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.system = self.root / "system.so"
        self.system.write_bytes(b"system A")
        self.library = self.root / COMPAT.LIBRARY
        self.library.write_bytes(b"patched A")
        self.systems = {
            "a": COMPAT.digest(self.system),
            "b": hashlib.sha256(b"system B").hexdigest(),
        }
        self.sources = {
            "a": {"version": "1.8.13", "sha256": "1" * 64},
            "b": {"version": "1.8.14", "sha256": "2" * 64},
        }
        for obj, values in ((COMPAT.SYSTEMS, self.systems),
                            (COMPAT.SOURCES, self.sources)):
            mock = patch.dict(obj, values, clear=True)
            mock.start()
            self.addCleanup(mock.stop)
        self.record_path = self.root / COMPAT.RECORD
        self.record = COMPAT.build_record(self.library, self.system)
        self.save()

    def save(self):
        self.record_path.write_text(json.dumps(self.record))

    def test_known_profile_and_unchanged_artifact(self):
        self.assertEqual(
            COMPAT.verify_artifact(self.library, self.system), self.record,
        )

    def test_changed_system_requires_matching_rebuild(self):
        self.system.write_bytes(b"system B")
        with self.assertRaisesRegex(ValueError, "不匹配"):
            COMPAT.verify_artifact(self.library, self.system)
        self.record = COMPAT.build_record(self.library, self.system)
        self.save()
        self.assertEqual(
            COMPAT.verify_artifact(self.library, self.system)["profile"], "b",
        )

    def test_ambiguous_system_is_rejected(self):
        COMPAT.SYSTEMS["b"] = COMPAT.SYSTEMS["a"]
        with self.assertRaisesRegex(ValueError, "未知"):
            COMPAT.verify_artifact(self.library, self.system)

    def test_missing_source_is_rejected(self):
        COMPAT.SOURCES.pop("a")
        with self.assertRaisesRegex(ValueError, "未知"):
            COMPAT.verify_artifact(self.library, self.system)

    def test_obsolete_patch_is_rejected(self):
        self.record.pop("patch_sha256")
        self.save()
        with self.assertRaisesRegex(ValueError, "不匹配"):
            COMPAT.verify_artifact(self.library, self.system)

    def test_unknown_system_is_rejected(self):
        self.system.write_bytes(b"unknown")
        with self.assertRaisesRegex(ValueError, "未知"):
            COMPAT.verify_artifact(self.library, self.system)

    def test_changed_output_is_rejected(self):
        self.library.write_bytes(b"changed output")
        with self.assertRaisesRegex(ValueError, "不匹配"):
            COMPAT.verify_artifact(self.library, self.system)

    def test_wrong_source_is_rejected(self):
        self.record["source"] = {"version": "1.8.14", "sha256": "0" * 64}
        self.save()
        with self.assertRaisesRegex(ValueError, "不匹配"):
            COMPAT.verify_artifact(self.library, self.system)

    def test_missing_or_extra_record_fields_are_rejected(self):
        self.record["files"]["unexpected.so"] = "0" * 64
        self.save()
        with self.assertRaisesRegex(ValueError, "不匹配"):
            COMPAT.verify_artifact(self.library, self.system)
        self.record_path.unlink()
        with self.assertRaisesRegex(ValueError, "缺少"):
            COMPAT.verify_artifact(self.library, self.system)

    def test_upgrade_preserves_mapped_file(self):
        destination = self.root / "installed"
        destination.mkdir()
        library = destination / COMPAT.LIBRARY
        library.write_bytes(b"previous")
        with library.open("rb") as running:
            INSTALLER.install_files(self.library, destination, self.system)
            self.assertEqual(running.read(), b"previous")
        record = COMPAT.verify_artifact(library, self.system)
        self.assertEqual(record, self.record)
        policy = json.loads((destination / "installed.json").read_text())
        self.assertEqual(policy["patched_sha256"], COMPAT.digest(library))
        self.assertEqual(policy["system_sha256"], COMPAT.digest(self.system))

    def test_failed_copy_check_preserves_previous_library(self):
        destination = self.root / "installed"
        destination.mkdir()
        library = destination / COMPAT.LIBRARY
        library.write_bytes(b"previous")
        with patch.object(INSTALLER, "verify_artifact",
                          side_effect=[self.record, {}]):
            with self.assertRaisesRegex(ValueError, "复制期间"):
                INSTALLER.install_files(self.library, destination, self.system)
        self.assertEqual(library.read_bytes(), b"previous")

    def test_installer_rejects_symlink_target(self):
        destination = self.root / "installed"
        destination.mkdir()
        (destination / COMPAT.LIBRARY).symlink_to(self.system)
        with self.assertRaisesRegex(ValueError, "常规文件"):
            INSTALLER.install_files(self.library, destination, self.system)
        self.assertEqual(self.system.read_bytes(), b"system A")

    def test_symlink_artifact_is_rejected(self):
        target = self.root / "actual.so"
        self.library.rename(target)
        self.library.symlink_to(target)
        with self.assertRaisesRegex(ValueError, "常规文件"):
            COMPAT.verify_artifact(self.library, self.system)

    def test_symlink_record_is_rejected(self):
        target = self.root / "actual.json"
        self.record_path.rename(target)
        self.record_path.symlink_to(target)
        with self.assertRaisesRegex(ValueError, "缺少"):
            COMPAT.verify_artifact(self.library, self.system)


if __name__ == "__main__":
    unittest.main()
