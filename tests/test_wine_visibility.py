"""Offline checks for the isolated 32/64-bit window painting regression."""
import contextlib
import io
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import wine_release
import wine_smoke


class VisibilityTests(unittest.TestCase):
    def test_control_cannot_share_the_fixed_mount_or_prefix(self):
        argv = ["wine_smoke.py", "--visibility-only", "--xvfb", "/fake/Xvfb"]
        bindings = ["--ro-bind", "/fixed", "/usr/bin/wineserver"]
        with patch.object(sys, "argv", argv), \
                patch.object(wine_smoke.resource, "setrlimit"), \
                patch.object(wine_smoke, "paired_bindings",
                             return_value=bindings), \
                patch.object(subprocess, "run") as run:
            run.return_value.returncode = 0
            self.assertEqual(wine_smoke.main(), 0)
        control, fixed = run.call_args_list
        for call in (control, fixed):
            cmd = call.args[0]
            self.assertEqual(cmd[0], "bwrap")
            self.assertIn("--unshare-net", cmd)
            self.assertIn(("--tmpfs", "/tmp"), list(zip(cmd, cmd[1:])))
            self.assertEqual(call.kwargs["env"]["WINEPREFIX"],
                             str(wine_smoke.LAB / "prefix"))
        self.assertNotIn("/fixed", control.args[0])
        self.assertIn("/fixed", fixed.args[0])
        self.assertTrue(control.kwargs["check"])
        self.assertEqual(control.kwargs["env"]["WECOM_LAB_VISIBILITY"],
                         "control")
        self.assertEqual(fixed.kwargs["env"]["WECOM_LAB_VISIBILITY"], "only")

    def run_probe(self, control, code, result):
        def run(args, **kwargs):
            self.assertEqual(args[-1], "--synthetic-xvfb")
            return subprocess.CompletedProcess(args, code, result, "")

        with patch.object(wine_smoke, "build", return_value="probe"), \
                patch.object(subprocess, "run", side_effect=run), \
                contextlib.redirect_stdout(io.StringIO()) as log:
            wine_smoke.visibility(control)
        return log.getvalue().splitlines()

    def test_release_records_both_sides_on_both_architectures(self):
        stock = self.run_probe(True, 1, "cycles=10 clips=40 overwrites=20")
        fixed = self.run_probe(False, 0, "cycles=10 clips=0 overwrites=0")
        for side, lines in (("stock", stock), ("fixed", fixed)):
            self.assertEqual(len(lines), 2)
            for arch, line in zip(("i686", "x86_64"), lines):
                name = f"Wine visibility {side} {arch}"
                self.assertTrue(line.startswith(f"PASS {name} "))
                self.assertIn(name, wine_release.SMOKE)

    def test_abnormal_exit_or_partial_reproduction_fails(self):
        for control, code, result in (
            (True, 2, "cycles=10 clips=40 overwrites=20"),
            (True, 1, "cycles=10 clips=40 overwrites=0"),
            (True, 1, "cycles=10 clips=0 overwrites=0"),
            (False, 1, "cycles=10 clips=0 overwrites=0"),
            (False, 0, "cycles=10 clips=0 overwrites=1"),
            (False, 0, "cycles=10 clips=1 overwrites=0"),
            (False, 0, "cycles=0 clips=0 overwrites=0"),
        ):
            with self.subTest(result=result, code=code), \
                    self.assertRaises(RuntimeError):
                self.run_probe(control, code, result)
