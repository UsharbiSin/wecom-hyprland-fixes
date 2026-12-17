"""Offline regression coverage for the Arch Wine release gate."""
import importlib.util
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "wine_release", ROOT / "tools/wine_release.py")
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)


class WineReleaseTests(unittest.TestCase):
    tag = "v0.6.0"
    names = ["camera", "docs-ime", "wine-server"]
    digest = "a" * 64

    def setUp(self):
        self.latest = dict(
            pkgname="wine", repo="extra", arch="x86_64", epoch=0,
            pkgver="11.23", pkgrel="1", compressed_size=81060631,
            filename="wine-11.23-1-x86_64.pkg.tar.zst",
            build_date="2025-01-02T12:00:00Z",
        )
        self.signed = dict(files=4139, links=14,
                           sha256=gate.ARCHIVES[self.latest["filename"]])
        self.data = dict(
            tag=self.tag, schema=1, source_sha256=self.digest,
            checked_at="2025-01-03T14:00:00+00:00", arch=self.latest,
            package=self.signed, modules=self.names, tests=81, skipped=0,
            xim_cases=19, desktop=list(gate.ACCEPTANCE), smoke=list(gate.SMOKE),
        )

    def check(self, **changes):
        gate.check_evidence(dict(self.data, **changes), self.tag, self.latest,
                            self.digest, self.names, 81)

    def test_generated_record_passes_repository_format(self):
        text = gate.render(self.data)
        self.assertEqual(json.loads(text), self.data)
        self.assertTrue(text.endswith("\n"))
        self.assertLessEqual(max(map(len, text.splitlines())), 80)

    def test_evidence_bound_to_current_snapshot(self):
        self.check()
        for key, value in (
            ("tag", "v0.5.0"), ("schema", True), ("source_sha256", "b" * 64),
            ("modules", self.names[:-1]), ("tests", 80), ("tests", True),
            ("skipped", 1), ("skipped", False), ("xim_cases", 18),
            ("smoke", list(gate.SMOKE[:-1])), ("desktop", []),
            ("package", {}), ("package", dict(self.signed, sha256="0" * 64)),
            ("checked_at", "2024-01-01T00:00:00Z"),
            ("checked_at", "9999-01-01T00:00:00Z"),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check(**{key: value})

    def test_new_package_release_or_rebuild_invalidates_result(self):
        for changes in (
            dict(pkgver="11.24"), dict(pkgrel="2"),
            dict(build_date="2025-01-02T12:00:01Z"),
            dict(compressed_size=99),
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.check(arch=dict(self.latest, **changes))

    def test_explicit_official_source(self):
        with patch.object(subprocess, "check_output",
                          return_value=json.dumps(self.latest)) as call:
            self.assertEqual(gate.latest(), self.latest)
            self.assertEqual(call.call_args.args[0][-1], gate.ARCH)
        for invalid in (
            {}, None, [], dict(repo="extra-testing"), dict(arch="aarch64"),
            dict(pkgname="wine-staging"), dict(pkgver="../12.0"),
            dict(epoch=1), dict(filename="wine-test"), dict(pkgver="12.0rc1"),
            dict(compressed_size=True), dict(pkgrel=""), dict(build_date="Z"),
        ):
            data = (dict(self.latest, **invalid) if invalid else invalid)
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                gate.official(data)

    def test_no_network_no_release(self):
        with patch.object(gate, "git", return_value=json.dumps(self.data)), \
             patch.object(gate, "latest", side_effect=OSError):
            with self.assertRaises(OSError):
                gate.verify(self.tag)

    def test_only_this_record_is_excluded_from_source_digest(self):
        def digest(data):
            with patch.object(gate, "git", return_value=data):
                return gate.source_digest(self.tag)
        base = b"100644 blob abc\ttools/example.py\0"
        record = b"100644 blob def\tvalidation/wine-v0.6.0.json\0"
        self.assertEqual(digest(base), digest(base + record))
        for item in (base.replace(b"abc", b"dec"),
                     base.replace(b"644", b"755"),
                     base + record.replace(b"v0.6", b"v0.5"),
                     base + b"100644 blob 123\tREADME.md\0"):
            self.assertNotEqual(digest(base), digest(item))

    def test_tags_and_complete_runs(self):
        self.assertEqual(gate.receipt(self.tag), "validation/wine-v0.6.0.json")
        for tag in ("v1", "0.6.0", "../../v0.6.0", "v0.6.00", "v0.6.0-rc"):
            with self.assertRaises(ValueError):
                gate.receipt(tag)
        log = "Ran 81 tests in 1.2s\n\nOK\n"
        self.assertEqual(gate.suite_size(log), 81)
        for output in ("", log * 2, log.replace("81", "0"),
                       log.replace("OK", "OK (skipped=1)"),
                       log.replace("OK", "FAILED (errors=1)")):
            with self.assertRaises(ValueError):
                gate.suite_size(output)

    def test_capture_requires_real_acceptance_before_build(self):
        with patch.object(gate, "latest") as latest:
            with self.assertRaises(ValueError):
                gate.record(gate.argparse.Namespace(
                    accept=list(gate.ACCEPTANCE[:-1])))
            latest.assert_not_called()

    def test_workflow_rechecks_before_publishing(self):
        text = (ROOT / ".github/workflows/release.yml").read_text()
        self.assertLess(text.index('wine_release.py verify --tag='),
                        text.index('gh release create'))
