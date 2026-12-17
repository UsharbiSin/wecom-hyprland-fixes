"""摄像头自动重建入口的缓存、竞态与安全降级边界。"""
import contextlib
import fcntl
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "modules/camera/launch-existing.py"
spec = importlib.util.spec_from_file_location("camera_launch", SCRIPT)
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)


class CameraLauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.targets = {str(path): "1" * 64 for path in launcher.TARGETS}
        self.patch = mock.patch.object(
            launcher, "fingerprints", return_value=self.targets)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def artifact(self, folder, targets=None):
        folder.mkdir(parents=True, exist_ok=True)
        library = folder / "qcap.so"
        library.write_bytes(b"verified-qcap")
        (folder / "build-profile.json").write_text(json.dumps({
            "schema": 1, "profile": "wine-11.20",
            "targets": targets or self.targets,
            "files": {"qcap.so": launcher.digest(library)},
        }))
        return library

    def test_matching_installed_artifact_never_builds(self):
        library = self.artifact(self.root)
        with mock.patch.object(launcher, "run_build") as build:
            self.assertEqual(launcher.ensure_library(self.root), library)
            build.assert_not_called()
        self.assertFalse((self.root / "cache").exists())

    def test_upgrade_builds_once_then_reuses_exact_cache(self):
        previous = dict(self.targets)
        previous[str(launcher.TARGETS[0])] = "2" * 64
        self.artifact(self.root, previous)

        def build(_directory, output, timeout):
            self.assertGreater(timeout, 0)
            self.assertLessEqual(timeout, launcher.TIMEOUT)
            self.artifact(output)

        with mock.patch.object(launcher, "run_build", side_effect=build) as b:
            library = launcher.ensure_library(self.root)
            self.assertNotEqual(library.parent, self.root)
            self.assertEqual(launcher.ensure_library(self.root), library)
            self.assertEqual(b.call_count, 1)

    def test_failed_build_never_loads_previous_version(self):
        previous = dict(self.targets)
        previous[str(launcher.TARGETS[0])] = "2" * 64
        old = self.artifact(self.root, previous)
        with mock.patch.object(launcher, "run_build",
                               side_effect=ValueError("changed source")), \
                mock.patch.object(launcher.os, "access", return_value=True), \
                contextlib.redirect_stderr(io.StringIO()) as error:
            command, environment = launcher.command_for(self.root, ["app"])
        self.assertEqual(command, ["app"])
        self.assertEqual(environment["WECOM_CAMERA_VIEW"], "v2")
        self.assertIn("changed source", error.getvalue())
        self.assertEqual(old.read_bytes(), b"verified-qcap")
        self.assertFalse(list((self.root / "cache").glob(".camera-build-*")))

    def test_mismatched_build_targets_are_not_published(self):
        wrong = dict(self.targets)
        wrong[str(launcher.TARGETS[1])] = "3" * 64
        with mock.patch.object(launcher, "run_build", side_effect=lambda
                               _d, output, _t: self.artifact(output, wrong)):
            with self.assertRaisesRegex(ValueError, "不匹配"):
                launcher.ensure_library(self.root)
        self.assertEqual(list((self.root / "cache").iterdir()),
                         [self.root / "cache/.lock"])

    def test_system_change_during_build_is_rejected(self):
        new = dict(self.targets)
        new[str(launcher.TARGETS[1])] = "4" * 64
        with mock.patch.object(launcher, "fingerprints",
                               side_effect=[self.targets, self.targets, new]), \
                mock.patch.object(launcher, "run_build", side_effect=lambda
                                  _d, output, _t: self.artifact(output)):
            with self.assertRaisesRegex(ValueError, "Wine 发生变化"):
                launcher.ensure_library(self.root)

    def test_concurrent_lock_timeout_does_not_start_second_build(self):
        cache = self.root / "cache"
        cache.mkdir(mode=0o700)
        lock = cache / ".lock"
        lock.touch(mode=0o600)
        with lock.open("r+") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with mock.patch.object(launcher, "run_build") as build:
                started = time.monotonic()
                with self.assertRaises(TimeoutError):
                    launcher.ensure_library(self.root, timeout=0.02)
                self.assertLess(time.monotonic() - started, 0.5)
                build.assert_not_called()

    def test_cached_artifact_tampering_is_rejected(self):
        library = self.artifact(self.root)
        library.write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "不匹配"):
            launcher.verify_profile(self.root, self.targets)

    def test_recursive_entry_bypasses_refresh(self):
        with mock.patch.dict(launcher.os.environ,
                             {"WECOM_CAMERA_VIEW": "v2"}), \
                mock.patch.object(launcher, "ensure_library") as ensure:
            command, _environment = launcher.command_for(self.root, ["app"])
            self.assertEqual(command, ["app"])
            ensure.assert_not_called()

    def test_success_binds_qcap_and_preserves_arguments(self):
        library = self.artifact(self.root)
        original = ["launcher", "a path", "literal;argument"]
        with mock.patch.object(launcher.os, "access", return_value=True):
            command, environment = launcher.command_for(self.root, original)
        self.assertEqual(command[-3:], original)
        self.assertEqual(command[command.index("--ro-bind") + 1:
                                 command.index("--ro-bind") + 3],
                         [str(library), str(launcher.TARGETS[0])])
        self.assertEqual(environment["WECOM_CAMERA_VIEW"], "v2")

    def test_symlink_lock_is_rejected_before_build(self):
        cache = self.root / "cache"
        cache.mkdir(mode=0o700)
        (cache / ".lock").symlink_to(self.root / "other-file")
        with mock.patch.object(launcher, "run_build") as build:
            with self.assertRaises(OSError):
                launcher.ensure_library(self.root)
            build.assert_not_called()
        self.assertFalse((self.root / "other-file").exists())

    def test_failed_atomic_publish_restores_previous_directory(self):
        destination = self.root / "cache-key"
        previous = self.artifact(destination)
        staging = self.root / "staging"
        self.artifact(staging)
        real_replace = Path.replace

        def replace(path, target):
            if path == staging:
                raise OSError("simulated publish error")
            return real_replace(path, target)

        with mock.patch.object(Path, "replace", replace):
            with self.assertRaises(OSError):
                launcher.publish(staging, destination)
        self.assertEqual(previous.read_bytes(), b"verified-qcap")
        self.assertFalse((self.root / "cache-key.previous").exists())

    def test_timeout_kills_build_process_group(self):
        process = mock.Mock(pid=12345)
        process.wait.side_effect = [subprocess.TimeoutExpired("build", 1), 0]
        with mock.patch.object(launcher.subprocess, "Popen",
                               return_value=process), \
                mock.patch.object(launcher.os, "killpg") as kill:
            with self.assertRaises(TimeoutError):
                launcher.run_build(self.root, self.root, 1)
            kill.assert_called_once_with(12345, launcher.signal.SIGKILL)


if __name__ == "__main__":
    unittest.main()
