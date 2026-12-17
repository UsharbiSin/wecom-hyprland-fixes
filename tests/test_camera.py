"""摄像头源码准备过程的输入校验和文件隔离测试。"""

import importlib.util
from pathlib import Path
import subprocess
import sys
from unittest import mock
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PREPARE = ROOT / "modules" / "camera" / "prepare.py"


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class CameraPreparationTests(unittest.TestCase):
    def test_unsupported_source_does_not_create_output(self):
        prepare = load(PREPARE, "camera_prepare")
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            source = folder / "wine"
            inputs = source / "dlls" / "qcap"
            inputs.mkdir(parents=True)
            for file in prepare.SOURCES:
                (inputs / file).write_text("不兼容源码\n")
            output = folder / "build"
            with self.assertRaises(ValueError):
                prepare.prepare(source, output)
            self.assertFalse(output.exists())
            for file in prepare.SOURCES:
                self.assertEqual(
                    (inputs / file).read_text(), "不兼容源码\n"
                )

    def test_output_inside_upstream_source_is_rejected(self):
        with tempfile.TemporaryDirectory() as name:
            source = Path(name) / "wine"
            source.mkdir()
            output = source / "generated"
            result = subprocess.run(
                [sys.executable, str(PREPARE), "--source", str(source),
                 "--output", str(output)], capture_output=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(output.exists())


class CameraBuildTests(unittest.TestCase):
    def builder(self):
        prepare = load(PREPARE, "prepare")
        with mock.patch.dict(sys.modules, {"prepare": prepare}):
            return load(PREPARE.with_name("build.py"), "camera_build")

    def test_modified_packaged_header_is_rejected(self):
        builder = self.builder()
        with tempfile.TemporaryDirectory() as name:
            header = Path(name) / "windef.h"
            header.write_text("original")
            entries = {"." + str(header): {
                "sha256digest": builder.digest(header)}}
            builder.verify_input_manifest([header], entries)
            header.write_text("incompatible")
            with self.assertRaisesRegex(ValueError, "安装包"):
                builder.verify_input_manifest([header], entries)

    def test_unowned_header_is_rejected(self):
        builder = self.builder()
        with tempfile.TemporaryDirectory() as name:
            header = Path(name) / "foreign.h"
            header.write_text("foreign")
            with self.assertRaisesRegex(ValueError, "安装包"):
                builder.verify_input_manifest([header], {})

    def test_version_mismatch_preserves_existing_artifact(self):
        builder = self.builder()
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            source = root / "wine"
            source.mkdir()
            (source / "VERSION").write_text("Wine version 11.19\n")
            output = root / "output"
            output.mkdir()
            artifact = output / "qcap.so"
            artifact.write_bytes(b"previous")
            with mock.patch.object(builder, "wine_version",
                                   return_value="11.20"), \
                    mock.patch.object(builder, "digest", return_value="abc"), \
                    mock.patch.object(builder.subprocess, "run") as run:
                with self.assertRaisesRegex(ValueError, "源码版本"):
                    builder.build(output, source)
                run.assert_not_called()
            self.assertEqual(artifact.read_bytes(), b"previous")
            self.assertFalse((output / "build-profile.json").exists())

    def test_unknown_or_staging_version_is_not_auto_built(self):
        builder = self.builder()
        for version in ("wine-11.20 (Staging)", "wine-devel", "wine-HEAD"):
            with mock.patch.object(builder.subprocess, "check_output",
                                   return_value=version):
                with self.assertRaises(ValueError):
                    builder.wine_version()

    def test_output_in_upstream_tree_is_rejected_before_writes(self):
        builder = self.builder()
        with tempfile.TemporaryDirectory() as name:
            source = Path(name)
            output = source / "build"
            with mock.patch.object(builder, "wine_version",
                                   return_value="11.20"), \
                    mock.patch.object(builder, "digest", return_value="abc"):
                with self.assertRaisesRegex(ValueError, "上游源码"):
                    builder.build(output, source)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
