"""Source builds stay separate from the earlier RichEdit byte layout."""
from pathlib import Path
import hashlib
import importlib.util
import json
import os
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "modules/clipboard/riched20"
SPEC = importlib.util.spec_from_file_location(
    "wine_source", FOLDER / "source_build.py")
SOURCE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SOURCE)


class WineSourceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        env = patch.dict(os.environ, WECOM_WINE_BUILD_CACHE=str(self.path))
        env.start()
        self.addCleanup(env.stop)

    def test_recipe_pins_archive_and_patch_bytes(self):
        self.assertEqual(SOURCE.REVISION,
                         "6a4bd25bb98dd0a840bef4a5ee8e8f4e07f3a987")
        self.assertRegex(SOURCE.ARCHIVE, "^[a-f0-9]{64}$")
        for name, digest in SOURCE.PATCHES.items():
            self.assertEqual(SOURCE.digest(FOLDER / name), digest)

    def test_exact_arch_targets_and_products(self):
        pairs = {
            "riched20.dll": ("clipboard",
                "eb749becde9c48176fb0eeff77e69c47"
                "b95af69af60414b41654b643565639b6"),
            "wineserver": ("wine-server",
                "1b389a994f03dd5e2779778842ddeb38"
                "d4ddbea3a02cd242ba0ddb0cfdf9e981"),
        }
        for name, (module, raw) in pairs.items():
            p = ROOT / "modules" / module / "module.json"
            for binding in json.loads(p.read_text())["bindings"]:
                self.assertEqual(binding["sha256_pairs"][raw],
                                 SOURCE.PRODUCTS[name])

    def test_corrupt_archive_never_reaches_build(self):
        archive = self.path / "source"
        archive.write_bytes(b"unverified")
        with patch.dict(os.environ, WECOM_WINE_ARCHIVE=str(archive)), \
                patch.object(SOURCE.subprocess, "run") as run:
            with self.assertRaisesRegex(ValueError, "哈希不匹配"):
                SOURCE.component("riched20.dll")
            run.assert_not_called()

    def test_cache_reuse_and_corruption(self):
        for name in SOURCE.PRODUCTS:
            path = self.path / name
            path.write_bytes(b"fixture")
            with patch.dict(SOURCE.PRODUCTS, {name: SOURCE.digest(path)}):
                self.assertEqual(SOURCE.component(name), path)
                path.write_bytes(b"changed")
                with self.assertRaises(ValueError):
                    SOURCE.component(name)

    def test_untrusted_symlinks_not_used(self):
        real = self.path / "fixture"
        real.write_bytes(b"fixture")
        fake = self.path / "riched20.dll"
        fake.symlink_to(real)
        with patch.dict(SOURCE.PRODUCTS, {fake.name: SOURCE.digest(real)}):
            with self.assertRaises(ValueError):
                SOURCE.component(fake.name)

    def test_untrusted_cache_permissions(self):
        self.path.chmod(0o777)
        with self.assertRaisesRegex(ValueError, "缓存"):
            SOURCE.component("riched20.dll")

    def test_compatibility_never_applies_legacy_stub_to_23(self):
        spec = importlib.util.spec_from_file_location(
            "builder", FOLDER / "build.py")
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        data = b"verified synthetic fixture"
        profile = {"wine_build": "11.23-1",
                   "source_sha256": hashlib.sha256(data).hexdigest()}
        with patch.object(builder, "PROFILES", [profile]):
            self.assertTrue(builder.source_profile(
                builder.validate_source(data)))
            with self.assertRaisesRegex(ValueError, "源码构建"):
                builder.apply_stub(data, bytes(111))


if __name__ == "__main__":
    unittest.main()
