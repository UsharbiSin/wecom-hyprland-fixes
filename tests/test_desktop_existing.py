"""既有启动器的文件视图与队列就绪；不运行 Wine 或真实 Thunar。"""
import fcntl
import argparse
import json
import importlib.util
import os
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "modules/desktop"
sys.path.insert(0, str(ROOT / "tools"))
import manager
spec = importlib.util.spec_from_file_location(
    "desktop_existing", MODULE / "launch-existing.py")
existing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(existing)


def pe(bits, payload=b""):
    data = bytearray(90)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 60, 64)
    data[64:68] = b"PE\0\0"
    struct.pack_into("<H", data, 68, 0x14c if bits == 32 else 0x8664)
    struct.pack_into("<H", data, 88, 0x10b if bits == 32 else 0x20b)
    return data + payload


class ExistingDesktopTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="wecom-desktop-view-")
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.prefix = self.folder / "prefix"
        self.artifacts = self.folder / "artifacts"
        self.artifacts.mkdir()
        self.originals = {}
        for bits, relative in existing.TARGETS:
            target = self.prefix / "drive_c/windows" / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(pe(bits, b"old prefix explorer"))
            (self.artifacts / f"explorer-proxy-{bits}.exe").write_bytes(
                pe(bits, b"independent proxy"))
            original = self.folder / f"system-{bits}.exe"
            original.write_bytes(pe(bits, b"current system explorer"))
            self.originals[bits] = original
        (self.artifacts / "bin").mkdir()
        shutil.copy2(MODULE / "thunar-bridge.py", self.artifacts)
        shutil.copy2(MODULE / "launch-existing.py", self.artifacts)
        shutil.copy2(MODULE / "bin/xdg-open", self.artifacts / "bin")

    def test_bindings_use_current_originals_without_modifying_prefix(self):
        paths = list(self.prefix.rglob("*.exe"))
        before = {p: p.read_bytes() for p in paths}
        _, _, bindings = existing.check_files(
            self.prefix, self.artifacts, self.originals)
        self.assertEqual(bindings.count("--ro-bind"), 3)
        self.assertEqual({p: p.read_bytes() for p in paths}, before)
        for bits, path in self.originals.items():
            path.write_bytes(pe(bits, b"unrelated future Wine update"))
        existing.check_files(self.prefix, self.artifacts, self.originals)
        self.assertEqual({p: p.read_bytes() for p in paths}, before)

    def test_system_updates_refresh_alias_without_name_collision(self):
        state = existing.secure_state(self.folder / "originals")
        first = existing.snapshot_originals(state, self.originals)
        for bits, path in first.items():
            self.assertNotEqual(path.name.lower(), "explorer.exe")
            self.assertEqual(path.read_bytes(),
                             self.originals[bits].read_bytes())
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        same = existing.snapshot_originals(state, self.originals)
        self.assertEqual(first, same)
        self.originals[64].write_bytes(pe(64, b"new system build"))
        updated = existing.snapshot_originals(state, self.originals)
        self.assertNotEqual(first[64], updated[64])
        self.assertEqual(first[32], updated[32])
        self.assertTrue(first[64].exists())
        self.assertEqual(updated[64].read_bytes(),
                         self.originals[64].read_bytes())

    def test_corrupt_or_symlink_original_alias_is_rejected(self):
        state = existing.secure_state(self.folder / "originals")
        aliases = existing.snapshot_originals(state, self.originals)
        aliases[32].write_bytes(b"corrupt cached binary")
        with self.assertRaisesRegex(ValueError, "损坏"):
            existing.snapshot_originals(state, self.originals)
        aliases[32].unlink()
        aliases[32].symlink_to(self.originals[32])
        with self.assertRaises(OSError):
            existing.snapshot_originals(state, self.originals)

    def test_fifo_original_alias_is_rejected_without_blocking(self):
        state = existing.secure_state(self.folder / "originals")
        aliases = existing.snapshot_originals(state, self.originals)
        aliases[32].unlink()
        os.mkfifo(aliases[32], 0o600)
        script = """import importlib.util, json, pathlib, sys
spec = importlib.util.spec_from_file_location('check', sys.argv[1])
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
m.snapshot_originals(pathlib.Path(sys.argv[2]),
                     {int(k): pathlib.Path(v)
                      for k, v in json.loads(sys.argv[3]).items()})
"""
        result = subprocess.run([
            sys.executable, "-c", script, str(MODULE / "launch-existing.py"),
            str(state), json.dumps({k: str(v)
                                   for k, v in self.originals.items()}),
        ], capture_output=True, text=True, timeout=3)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("损坏", result.stderr)

    def test_system_upgrade_during_snapshot_is_rejected(self):
        state = existing.secure_state(self.folder / "originals")
        replace = existing.os.replace
        changed = False

        def update_after_copy(source, target):
            nonlocal changed
            replace(source, target)
            if not changed:
                changed = True
                self.originals[32].write_bytes(pe(32, b"racing update"))

        with mock.patch.object(existing.os, "replace", update_after_copy):
            with self.assertRaisesRegex(ValueError, "原件已变化"):
                existing.snapshot_originals(state, self.originals)

    def test_old_managed_desktop_is_rejected_before_launch(self):
        record = self.artifacts / "installed.json"
        manager.write_json(record, {
            "ready": True, "files": {}, "targets": {},
            "module": {"id": "desktop", "environment": {
                "WECOM_EXPLORER_ORIGINAL32": "/system/explorer.exe"}},
        })
        with self.assertRaisesRegex(ValueError, "旧安装需先 remove"):
            manager.verify_record(record)

    def test_manager_desktop_hook_does_not_allow_unknown_binding_bypass(self):
        module = json.loads((MODULE / "module.json").read_text())
        for changes in ({"id": "unknown"},
                        {"bindings": [{"target": "/unknown"}]},
                        {"desktop_launch": "other.py"}):
            with self.subTest(changes=changes):
                with self.assertRaisesRegex(ValueError, "钩子配置无效"):
                    manager.check_targets(module | changes,
                                          {"prefix": str(self.prefix)},
                                          self.artifacts)
        with mock.patch.object(manager, "desktop_runtime",
                               return_value=existing), \
                mock.patch.object(existing, "ORIGINALS", self.originals):
            seen = manager.check_targets(
                module, {"prefix": str(self.prefix)}, self.artifacts)
            self.assertEqual(len(seen), 5)
            for path, sha in seen.items():
                self.assertEqual(manager.digest(path), sha)
            self.originals[32].write_bytes(pe(64))
            with self.assertRaisesRegex(ValueError, "32 位"):
                manager.check_targets(module, {"prefix": str(self.prefix)},
                                      self.artifacts)

    def test_managed_launch_uses_wrapper_without_system_name_collision(self):
        module = json.loads((MODULE / "module.json").read_text())
        record = {"module": module, "app_version": "5.0.11.6018"}
        app = self.prefix / "drive_c/Program Files (x86)/WXWork/WXWork.exe"
        app.parent.mkdir(parents=True)
        app.touch()
        state = existing.secure_state(self.folder / "managed-state")
        args = argparse.Namespace(app_args=["preserved argument"])
        with mock.patch.object(manager, "installed", return_value=[
                self.artifacts / "installed.json"]), \
                mock.patch.object(manager, "verify_record",
                                  return_value=record), \
                mock.patch.object(manager, "state_path", return_value=state), \
                mock.patch.object(manager, "desktop_runtime",
                                  return_value=existing), \
                mock.patch.object(existing, "ORIGINALS", self.originals), \
                mock.patch.object(manager.shutil, "which", return_value="ok"), \
                mock.patch.object(manager.subprocess, "run",
                                  return_value=subprocess.CompletedProcess(
                                      [], 0)) as run, \
                mock.patch.dict(os.environ, {"PATH": "/usr/bin"}, clear=True):
            manager.launch_locked(args, self.prefix)
        command = run.call_args.args[0]
        self.assertEqual(command[1],
                         str(self.artifacts / "launch-existing.py"))
        self.assertEqual(command[command.index("--") + 1], "bwrap")
        self.assertIn(str(state / "desktop"), command)
        self.assertIn("--managed-session", command)
        env = run.call_args.kwargs["env"]
        self.assertNotIn("WECOM_EXPLORER_ORIGINAL32", env)
        self.assertNotIn("WECOM_EXPLORER_ORIGINAL64", env)
        launch = json.loads((state / "launch.json").read_text())
        self.assertEqual(launch["helpers"], [])
        self.assertEqual(launch["args"], ["preserved argument"])
        self.assertNotIn("registry", module)

    def test_managed_session_cleans_owned_bridge_on_success_and_failure(self):
        for status in (0, 5):
            with self.subTest(status=status):
                bridge = mock.Mock()
                bridge.poll.return_value = None
                with mock.patch.object(existing.subprocess, "run",
                                       return_value=subprocess.CompletedProcess(
                                           [], status)):
                    self.assertEqual(existing.run_managed(
                        ["session"], {}, bridge), status)
                bridge.terminate.assert_called_once_with()
                bridge.wait.assert_called_once_with(timeout=3)

    def test_early_wine_frontend_exit_keeps_bridge_until_prefix_finishes(self):
        bridge = mock.Mock()
        bridge.poll.return_value = None
        env = {"WINEPREFIX": str(self.prefix)}
        commands = []

        def run(command, **kwargs):
            commands.append(command)
            bridge.terminate.assert_not_called()
            self.assertEqual(kwargs["env"], env)
            return subprocess.CompletedProcess(command, 0)

        with mock.patch.object(existing.subprocess, "run", side_effect=run):
            existing.run_managed(["legacy-launcher"], env, bridge)
        self.assertEqual(commands, [["legacy-launcher"], ["wineserver", "-w"]])
        bridge.terminate.assert_called_once_with()

    def test_managed_session_start_error_still_cleans_owned_bridge(self):
        bridge = mock.Mock()
        bridge.poll.return_value = None
        with mock.patch.object(existing.subprocess, "run",
                               side_effect=OSError("cannot start")):
            with self.assertRaises(OSError):
                existing.run_managed(["session"], {}, bridge)
        bridge.terminate.assert_called_once_with()
        bridge.wait.assert_called_once_with(timeout=3)

    def test_managed_session_does_not_terminate_existing_bridge_owner(self):
        duplicate = mock.Mock()
        duplicate.poll.return_value = 0
        with mock.patch.object(existing.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 0)):
            existing.run_managed(["session"], {}, duplicate)
        duplicate.terminate.assert_not_called()
        duplicate.kill.assert_not_called()

    def test_wrong_architecture_and_target_escape_are_rejected(self):
        original = self.originals[32]
        original.write_bytes(pe(64))
        with self.assertRaisesRegex(ValueError, "32 位"):
            existing.check_files(self.prefix, self.artifacts, self.originals)
        original.write_bytes(pe(32))
        target = self.prefix / "drive_c/windows/explorer.exe"
        target.unlink()
        target.symlink_to(self.originals[64])
        with self.assertRaisesRegex(ValueError, "不能离开"):
            existing.check_files(self.prefix, self.artifacts, self.originals)

    def test_state_rejects_loose_permissions_and_symlink(self):
        state = existing.secure_state(self.folder / "private")
        self.assertEqual(stat.S_IMODE(state.stat().st_mode), 0o700)
        state.chmod(0o755)
        with self.assertRaises(PermissionError):
            existing.secure_state(state)
        state.chmod(0o700)
        link = self.folder / "alias"
        link.symlink_to(state)
        with self.assertRaises(PermissionError):
            existing.secure_state(link)

    def test_scoped_environment_preserves_existing_wine_overrides(self):
        env = existing.environment(self.prefix, self.artifacts,
                                   self.folder / "state", {
            "WINEDLLOVERRIDES": "winewayland.drv=d", "PATH": "/test/bin",
            "KEEP": "unchanged"}, self.originals)
        self.assertEqual(env["WINEDLLOVERRIDES"],
                         "winewayland.drv=d;explorer.exe=n")
        self.assertEqual(env["WECOM_EXPLORER_ORIGINAL32"],
                         str(self.originals[32]))
        self.assertEqual(env["PATH"], str(self.artifacts / "bin") +
                         os.pathsep + "/test/bin")
        self.assertEqual(env["KEEP"], "unchanged")

    def test_ready_bridge_is_singleton_and_receives_first_request(self):
        state = existing.secure_state(self.folder / "state")
        fake_bin = self.folder / "fake-bin"
        fake_bin.mkdir()
        output = self.folder / "received"
        thunar = fake_bin / "thunar"
        thunar.write_text("#!/bin/sh\nprintf '%s' \"$1\" > \"$CAPTURE\"\n")
        thunar.chmod(0o700)
        env = existing.environment(self.prefix, self.artifacts, state,
                                   os.environ, self.originals)
        env["PATH"] = str(fake_bin)
        env["CAPTURE"] = str(output)
        processes = []
        try:
            first = existing.start_bridge(self.artifacts, env)
            processes.append(first)
            queue = Path(env["WECOM_THUNAR_QUEUE"])
            self.assertEqual(stat.S_IMODE(queue.stat().st_mode), 0o600)
            with queue.open("rb") as stream:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            second = existing.start_bridge(self.artifacts, env)
            processes.append(second)
            self.assertEqual(second.wait(timeout=3), 0)
            self.assertIsNone(first.poll())
            value = os.fsencode(self.folder)
            with queue.open("ab", buffering=0) as stream:
                stream.write(struct.pack("<I", len(value)) + value)
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline and not output.exists():
                time.sleep(0.02)
            self.assertEqual(output.read_text(), str(self.folder))
        finally:
            for process in processes:
                if process.poll() is None:
                    process.terminate()
                process.wait(timeout=3)


if __name__ == "__main__":
    unittest.main()
