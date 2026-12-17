#!/usr/bin/env python3
"""Select verified libX11 sources and bind each artifact to its input."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MANIFEST = json.loads((ROOT / "module.json").read_text())
SYSTEMS = MANIFEST["bindings"][0]["sha256_by_profile"]
SOURCES = MANIFEST["sources"]
PATCH = ROOT / "xim-instantiate-per-display.patch"
SYSTEM = Path("/usr/lib/libX11.so.6.4.0")
LIBRARY = "libX11.so.6.4.0"
RECORD = "build-profile.json"


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def select_profile(sha):
    matches = [name for name, digest_ in SYSTEMS.items() if digest_ == sha]
    if len(matches) != 1 or matches[0] not in SOURCES:
        raise ValueError("未知系统 libX11 构建；需新增源码配置并完成回归")
    return matches[0], SOURCES[matches[0]]


def build_record(library, system=SYSTEM):
    system_sha = digest(system)
    name, source = select_profile(system_sha)
    return {
        "schema": 1,
        "profile": name,
        "targets": {str(SYSTEM): system_sha},
        "files": {LIBRARY: digest(library)},
        "source": dict(source),
        "patch_sha256": digest(PATCH),
    }


def verify_artifact(library, system=SYSTEM):
    library = Path(library)
    if library.is_symlink() or not library.is_file():
        raise ValueError("补丁库必须是常规文件")
    record_path = library.with_name(RECORD)
    if record_path.is_symlink() or not record_path.is_file():
        raise ValueError("缺少构建来源记录；请重新构建补丁")
    record = json.loads(record_path.read_text())
    expected = build_record(library, system)
    if record != expected:
        raise ValueError("补丁、系统库或构建来源不匹配；请重新构建")
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("select", "record", "verify"))
    parser.add_argument("--library", type=Path)
    parser.add_argument("--profile")
    parser.add_argument("--patch-sha")
    args = parser.parse_args()
    if args.action == "select":
        name, profile = select_profile(digest(SYSTEM))
        print(name, profile["version"], profile["sha256"],
              digest(PATCH), sep="\t")
        return
    if not args.library:
        parser.error("record/verify requires --library")
    if args.action == "verify":
        print(json.dumps(verify_artifact(args.library, SYSTEM)))
        return
    record = build_record(args.library, SYSTEM)
    if (args.profile != record["profile"] or
            args.patch_sha != record["patch_sha256"]):
        raise ValueError("构建期间系统库或补丁已变化，请重新构建")
    args.library.with_name(RECORD).write_text(
        json.dumps(record, indent=2) + "\n"
    )


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc)) from exc
