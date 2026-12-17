#!/usr/bin/env python3
"""以当前 Wine 的头文件和后端重建已验证的摄像头修复。"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import urllib.request

from prepare import SOURCES, prepare

ROOT = Path(__file__).resolve().parent
SYSTEM = Path("/usr/lib/wine/x86_64-unix")
TARGETS = (SYSTEM / "qcap.so", SYSTEM / "ntdll.so")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def wine_version():
    text = subprocess.check_output(["wine", "--version"], text=True).strip()
    match = re.fullmatch(r"wine-(\d+\.\d+(?:\.\d+)?)", text)
    if not match:
        raise ValueError("仅自动构建正式 Wine 版本；未知或 staging 需先验证")
    return match[1]


def source_tree(version, directory):
    """仅下载官方版本中的两个已固定校验值文件，不执行下载内容。"""
    base = ("https://raw.githubusercontent.com/wine-mirror/wine/"
            f"wine-{version}/dlls/qcap/")
    target = directory / "dlls/qcap"
    target.mkdir(parents=True)
    for name, expected in SOURCES.items():
        with urllib.request.urlopen(base + name, timeout=20) as response:
            data = response.read(512 * 1024 + 1)
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"Wine {version} 的 {name} 已变化，需重新验证")
        (target / name).write_bytes(data)
    (directory / "VERSION").write_text(f"Wine version {version}\n")
    return directory


def verify_input_manifest(paths, entries):
    result = {}
    for path in paths:
        key = "." + str(path)
        expected = entries.get(key, {}).get("sha256digest")
        if not expected or digest(path) != expected:
            raise ValueError(f"Wine 构建输入不匹配安装包：{path.name}")
        result[str(path)] = expected
    return result


def verify_packaged_inputs(version):
    """使用 Arch 已安装包的校验记录，拒绝混装后端或头文件。"""
    base = [Path("/usr/bin/wine"), *TARGETS]
    owners = subprocess.check_output(
        ["pacman", "-Qqo", *map(str, base)], text=True,
    ).splitlines()
    if owners != ["wine"] * len(base):
        raise ValueError("Wine 命令与后端不属于同一个官方 wine 包")
    package = subprocess.check_output(
        ["pacman", "-Q", "wine"], text=True,
    ).strip().split()
    if (len(package) != 2 or package[0] != "wine" or
            not re.fullmatch(re.escape(version) + r"-\d+", package[1])):
        raise ValueError("Wine 安装包版本与命令输出不一致")
    metadata = Path("/var/lib/pacman/local") / (
        "wine-" + package[1]) / "mtree"
    entries = {}
    for line in gzip.decompress(metadata.read_bytes()).decode().splitlines():
        if not line.startswith("./"):
            continue
        fields = line.split()
        entries[fields[0]] = dict(
            field.split("=", 1) for field in fields[1:] if "=" in field)
    headers = sorted(Path("/usr/include/wine").rglob("*.h"))
    if not headers:
        raise ValueError("缺少当前 Wine 安装包的开发头文件")
    checksums = verify_input_manifest(base + headers, entries)
    return {"name": "wine", "version": package[1], "files": checksums}


def build(output, source=None):
    version = wine_version()
    before = {str(path): digest(path) for path in TARGETS}
    output = output.resolve()
    if source is not None:
        source = source.resolve()
        if output == source or source in output.parents:
            raise ValueError("构建目录不能位于上游源码目录内")
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="camera-", dir=output) as name:
        temporary = Path(name)
        source = source or source_tree(version, temporary / "upstream")
        expected = f"Wine version {version}"
        if (source / "VERSION").read_text().strip() != expected:
            raise ValueError("源码版本与当前 Wine 不匹配，拒绝混用内部 ABI")
        prepared = temporary / "source"
        prepare(source, prepared)
        package = verify_packaged_inputs(version)
        flags = [
            "gcc", "-O2", "-Wall", "-Wextra", "-D__WINESRC__",
            "-DWINE_UNIX_LIB", "-D_WIN64", "-fshort-wchar",
            "-I/usr/include/wine/windows", "-I/usr/include",
            "-I" + str(prepared), "-L" + str(SYSTEM),
            "-Wl,-rpath," + str(SYSTEM),
        ]
        library = temporary / "qcap.so"
        exports = temporary / "exports.map"
        exports.write_text(
            "{ global: __wine_unix_call_funcs; "
            "__wine_unix_call_wow64_funcs; local: *; };\n")
        subprocess.run(flags + [
            "-shared", "-fPIC", "-Wl,--version-script=" + str(exports),
            str(prepared / "v4l.c"),
            "-o", str(library), "-l:ntdll.so", "-ldl",
        ], check=True)
        probe = temporary / "camera-media-type-test"
        subprocess.run(flags + [
            str(ROOT / "media-type-test.c"), "-o", str(probe),
            "-l:ntdll.so", "-ldl",
        ], check=True)
        subprocess.run([str(probe)], check=True)
        # 相同结构与编译环境下，原函数必须稳定暴露毒值未初始化。
        original = (source / "dlls/qcap/v4l.c").read_bytes()
        (prepared / "v4l.c").write_bytes(original)
        baseline = temporary / "camera-original-test"
        subprocess.run(flags + [
            str(ROOT / "media-type-test.c"), "-o", str(baseline),
            "-l:ntdll.so", "-ldl",
        ], check=True)
        if subprocess.run([str(baseline)], check=False).returncode != 1:
            raise ValueError("原版未复现预期缺陷，拒绝发布过期补丁")
        after = {str(path): digest(path) for path in TARGETS}
        if (before != after or wine_version() != version or
                verify_packaged_inputs(version) != package):
            raise ValueError("构建期间 Wine 发生变化，未发布产物")
        profile = {
            "schema": 1, "profile": f"wine-{version}",
            "targets": before, "files": {"qcap.so": digest(library)},
            "source": {
                "version": version, "files": SOURCES,
                "package": {"name": package["name"],
                            "version": package["version"]},
                "headers_sha256": hashlib.sha256(
                    json.dumps(package["files"], sort_keys=True).encode()
                ).hexdigest(),
                "abi": "qcap-private-header-sha256",
                "sha256": SOURCES["qcap_private.h"],
            },
        }
        library.replace(output / "qcap.so")
        policy = temporary / "build-profile.json"
        policy.write_text(json.dumps(profile, indent=2) + "\n")
        policy.replace(output / "build-profile.json")
    print(f"已针对 Wine {version} 构建，媒体类型回归检查通过。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source", type=Path)
    args = parser.parse_args()
    try:
        build(args.output, args.source)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"摄像头修复构建失败：{error}\n")


if __name__ == "__main__":
    main()
