#!/usr/bin/env python3
"""Install the scoped XIM fix while preserving an existing launcher."""
import argparse
import json
from pathlib import Path
import shlex
import shutil
import stat
import subprocess
import tempfile
import time

from compatibility import LIBRARY, RECORD, SYSTEM, digest, verify_artifact

BEGIN = "# BEGIN WECOM XIM RECONNECT\n"
END = "# END WECOM XIM RECONNECT\n"


def install_files(library, directory, system):
    profile = verify_artifact(library, system)
    names = [LIBRARY, RECORD, "launch-existing.py", "installed.json"]
    directory.mkdir(parents=True, exist_ok=True)
    for name in names:
        target = directory / name
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise ValueError("安装目标必须是常规文件")
    # Truncating an existing library could break a running Wine process.
    # Stage and verify new inodes, then publish the launch policy last.
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        stage = Path(tmp)
        shutil.copy2(library, stage / LIBRARY)
        shutil.copy2(library.with_name(RECORD), stage / RECORD)
        if verify_artifact(stage / LIBRARY, system) != profile:
            raise ValueError("复制期间构建来源已变化，请重新构建")
        wrapper = "launch-existing.py"
        shutil.copy2(Path(__file__).with_name(wrapper), stage / wrapper)
        policy = {
            "system_library": str(system),
            "system_sha256": profile["targets"][str(SYSTEM)],
            "profile": profile["profile"],
            "patched_sha256": profile["files"][LIBRARY],
            "installed_at": time.time(),
        }
        (stage / "installed.json").write_text(
            json.dumps(policy, indent=2) + "\n"
        )
        for name in names:
            (stage / name).replace(directory / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launcher", type=Path, required=True)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--library", type=Path)
    parser.add_argument("--remove", action="store_true")
    args = parser.parse_args()
    launcher = args.launcher.resolve(strict=True)
    directory = args.directory.resolve()
    original = launcher.read_text()
    text = original
    start = None
    if BEGIN in text or END in text:
        if text.count(BEGIN) != 1 or text.count(END) != 1:
            raise SystemExit("修复标记异常，停止修改")
        start = text.index(BEGIN)
        stop = text.index(END, start) + len(END)
        text = text[:start] + text[stop:]
    if not args.remove:
        if not args.library:
            parser.error("安装需要 --library")
        system = Path("/usr/lib/libX11.so.6").resolve(strict=True)
        if system != SYSTEM:
            raise SystemExit("系统 libX11 路径变化，停止安装")
        if text.count("set -eu\n") != 1:
            raise SystemExit("启动器结构变化，停止修改")
        library = args.library.absolute()
        subprocess.run([
            "/usr/bin/bwrap", "--bind", "/", "/",
            "--dev-bind", "/dev", "/dev", "/usr/bin/true",
        ], check=True)
        install_files(library, directory, system)
        block = (BEGIN + 'if [ "${WECOM_XIM_RECONNECT_VIEW:-}" != v1 ]; then\n'
                 + "    exec /usr/bin/python3 "
                 + shlex.quote(str(directory / "launch-existing.py"))
                 + ' "$0" "$@"\nfi\n' + END)
        if start is None:
            start = text.index("set -eu\n") + len("set -eu\n")
        text = text[:start] + block + text[start:]
    if text == original:
        print("启动器无需修改")
        return
    directory.mkdir(parents=True, exist_ok=True)
    backup = directory / ("launcher-before-" + digest(launcher)[:16] + ".sh")
    if backup.is_symlink():
        raise SystemExit("备份路径是符号链接，停止修改")
    if not backup.exists():
        shutil.copy2(launcher, backup)
    with tempfile.NamedTemporaryFile(
        mode="w", prefix=launcher.name + ".xim-",
        dir=launcher.parent, delete=False,
    ) as stream:
        stream.write(text)
        temporary = Path(stream.name)
    temporary.chmod(stat.S_IMODE(launcher.stat().st_mode))
    temporary.replace(launcher)
    print(json.dumps({
        "launcher": str(launcher), "backup": str(backup),
        "removed": args.remove,
    }))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
