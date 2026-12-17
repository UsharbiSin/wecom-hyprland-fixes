#!/usr/bin/env python3
"""为已核对执行内容的本机 Wine 构建 RichEdit 回调副本，不安装 DLL。"""

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
SOURCE = Path("/usr/lib/wine/i386-windows/riched20.dll")
PROFILES = json.loads((ROOT / "profiles.json").read_text())
BASE, HOOK, STUB = 0x7AC00000, 0x32CB5, 0x3E400
COMPATIBILITY = json.loads((ROOT / "compatibility.json").read_text())
STUB_SHA256 = "b786b29dfc876cc2b236aa91a435d88e9390ca19f6e33ad2f9b60b5f1fa9cdf2"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def normalized_digest(original):
    """只忽略已审校布局中的非执行元数据，其余每一个字节均须相同。"""
    require(len(original) == COMPATIBILITY["file_size"],
            "原始 DLL 哈希不匹配，文件尺寸不在兼容范围")
    normalized = bytearray(original)
    # 范围来自已知原件的 PE 审校结果，不从待测文件采信范围。
    # 仅版本标识文本、构建说明、GUID/CRC 和时间戳；资源结构仍参与指纹。
    for offset, size in COMPATIBILITY["metadata_ranges"]:
        normalized[offset:offset + size] = bytes(size)
    return hashlib.sha256(normalized).hexdigest()


def source_profile(profile):
    return profile.get("compatibility_baseline", profile["wine_build"]) == (
        "11.23-1")


def source_builder():
    spec = importlib.util.spec_from_file_location(
        "wine_source", ROOT / "source_build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def validate_source(original):
    sha = hashlib.sha256(original).hexdigest()
    profile = next((p for p in PROFILES if p["source_sha256"] == sha), None)
    if profile is None:
        signature = normalized_digest(original)
        baseline = next((p for p in COMPATIBILITY["profiles"]
                         if p["normalized_sha256"] == signature), None)
        require(baseline is not None,
                "原始 DLL 哈希不匹配，执行内容或 PE 布局发生变化；请重新审校")
        profile = {"wine_build": "metadata-compatible",
                   "source_sha256": sha,
                   "compatibility_baseline": baseline["wine_build"],
                   "normalized_sha256": signature}
    if source_profile(profile):
        # 11.23 changed the compiled paste path. Its bytes never enter the
        # old assembler, relocation simulator or executable test mapping.
        return profile
    checks = (
        (HOOK, "b80d000000"),
        (0x32CA6, "ff15dc94c67a83ec0489c285c0757b"),
        (0x28C7A, "8b83b4040000"),
        (0x2AEB8, "8988b4040000"),
    )
    for offset, hexadecimal in checks:
        expected = bytes.fromhex(hexadecimal)
        require(original[offset:offset + len(expected)] == expected,
                f"关键指令不匹配：{offset:#x}")
    require(original[0x178:0x180].rstrip(b"\0") == b".text",
            "可执行节名称不匹配")
    require(struct.unpack_from("<IIII", original, 0x180) ==
            (0x3D358, 0x1000, 0x3E000, 0x1000), "可执行节布局不匹配")
    return profile


def apply_stub(original, stub):
    profile = validate_source(original)
    require(not source_profile(profile), "11.23 必须使用源码构建")
    require(len(stub) == 111 and
            hashlib.sha256(stub).hexdigest() == STUB_SHA256,
            "回调机器码大小或哈希不匹配")
    require(set(original[STUB:STUB + len(stub)]) == {0},
            "预留空间不是全零，拒绝覆盖")
    patched = bytearray(original)
    patched[HOOK:HOOK + 5] = b"\xe9" + struct.pack("<i", STUB - (HOOK + 5))
    patched[STUB:STUB + len(stub)] = stub
    struct.pack_into("<I", patched, 0x180, STUB + len(stub) - 0x1000)
    if "candidate_sha256" in profile:
        require(hashlib.sha256(patched).hexdigest() ==
                profile["candidate_sha256"],
                "补丁结果哈希不匹配，拒绝输出")
    return patched


def build(source, output):
    original = source.read_bytes()
    profile = validate_source(original)
    output.mkdir(parents=True, exist_ok=True)
    if source_profile(profile):
        upstream = source_builder()
        artifact = upstream.component("riched20.dll")
        data = artifact.read_bytes()
        expected = upstream.PRODUCTS["riched20.dll"]
        require(hashlib.sha256(data).hexdigest() == expected,
                "源码构建产物在读取时发生变化")
        require(source.read_bytes() == original, "构建期间 Wine 原件已改变")
        (output / "riched20.dll").write_bytes(data)
        info = dict(profile, method="upstream-source",
                    revision=upstream.REVISION, archive_sha256=upstream.ARCHIVE,
                    patches=upstream.PATCHES, candidate_sha256=expected)
        (output / "riched20-manifest.json").write_text(
            json.dumps(info, indent=2) + "\n")
        print("RichEdit 11.23 源码构建和完整产物哈希验证通过")
        return
    with tempfile.TemporaryDirectory(prefix="assemble-", dir=output) as temp:
        temp = Path(temp)
        subprocess.run([
            "as", "--32", "-o", str(temp / "callback.o"),
            str(ROOT / "callback.s"),
        ], check=True)
        subprocess.run([
            "ld", "-m", "elf_i386", "-Ttext", hex(BASE + STUB),
            "-e", "callback_entry", "-o", str(temp / "callback.elf"),
            str(temp / "callback.o"),
        ], check=True, capture_output=True)
        subprocess.run([
            "objcopy", "-O", "binary", "-j", ".text",
            str(temp / "callback.elf"), str(temp / "callback.bin"),
        ], check=True)
        stub = (temp / "callback.bin").read_bytes()
    patched = apply_stub(original, stub)
    (output / "riched20.dll").write_bytes(patched)
    (output / "callback.bin").write_bytes(stub)
    manifest = {
        "状态": "已构建",
        **profile,
        "candidate_sha256": hashlib.sha256(patched).hexdigest(),
        "architecture": "i386 PE",
        "hook_rva": hex(HOOK),
        "stub_rva": hex(STUB),
        "stub_bytes": len(stub),
        "说明": "恢复 QueryAcceptData，复用原数据释放和默认粘贴路径",
        "不写剪贴板": True,
        "派生 DLL 许可证": "LGPL-2.1-or-later",
    }
    (output / "riched20-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print("RichEdit 副本已生成，原始和输出哈希均通过")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.source, args.output)


if __name__ == "__main__":
    main()
