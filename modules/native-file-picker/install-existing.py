#!/usr/bin/env python3
"""Install only the verified native picker into an existing WeCom launcher."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import tempfile

from bridge import COMMON_DIALOG_SETS


BEGIN = "# BEGIN WECOM NATIVE FILE PICKER"
END = "# END WECOM NATIVE FILE PICKER"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def atomic_write(path, text, mode):
    temporary = path.with_name(path.name + ".new")
    with temporary.open("x", encoding="utf-8") as stream:
        stream.write(text)
    temporary.chmod(mode)
    os.replace(temporary, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launcher", type=Path, required=True)
    parser.add_argument("--prefix", type=Path, required=True)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--update", action="store_true",
                        help="保留旧目录，在原标记位置切换至新目录")
    args = parser.parse_args()
    os.umask(0o077)
    launcher = args.launcher.resolve()
    text = launcher.read_text()
    if args.update:
        if text.count(BEGIN) != 1 or text.count(END) != 1:
            raise ValueError("未找到唯一的文件选择桥接标记")
        start = text.index(BEGIN)
        stop = text.index(END, start) + len(END)
        lines = text.splitlines()
        if (BEGIN not in lines or END not in lines or
                lines.index(END) - lines.index(BEGIN) != 5 or
                "bridge.py" not in text[start:stop] or
                "--prefix " + shlex.quote(str(args.prefix.resolve())) not in
                text[start:stop]):
            raise ValueError("标记块或前缀已变化，拒绝覆盖")
    elif BEGIN in text or END in text:
        raise ValueError("现有启动器已包含文件选择桥接，请先核对安装记录")
    anchor = 'app_dir="$WINEPREFIX/drive_c/Program Files (x86)/WXWork"'
    if text.count(anchor) != 1:
        raise ValueError("企业微信启动器结构已变化")
    if not (args.prefix / "user.reg").is_file():
        raise ValueError("企业微信前缀不存在")
    destination = args.destination.absolute()
    if destination.is_symlink() or destination.exists():
        raise ValueError("需使用全新的安装目录")
    if digest(args.build / "bridge.py") != digest(Path(__file__).with_name(
            "bridge.py")):
        raise ValueError("桥接程序与当前源码不同，请重新构建")
    for name in ("guard.exe", "bridge.py"):
        source = args.build / name
        if not source.is_file() or source.is_symlink():
            raise ValueError("缺少经过验证的构建产物")
    with tempfile.NamedTemporaryFile(
            dir=launcher.parent, prefix=launcher.name + ".backup-picker-",
            delete=False) as saved:
        backup = Path(saved.name)
        saved.write(text.encode())
    backup.chmod(launcher.stat().st_mode & 0o777)
    block = "\n".join([
        BEGIN,
        "# GTK chooser; original WeCom dialog retains its validation hooks.",
        "(umask 077; /usr/bin/python3 " +
        shlex.quote(str(destination / "bridge.py")) + " \\",
        "    --prefix " + shlex.quote(str(args.prefix.resolve())) + " \\",
        "    >>" + shlex.quote(str(destination / "session.log")) +
        " 2>&1) &",
        END, "", "",
    ])
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp) / "files"
        stage.mkdir(mode=0o700)
        for name in ("guard.exe", "bridge.py"):
            shutil.copy2(args.build / name, stage / name)
            (stage / name).chmod(0o600)
        if digest(stage / "bridge.py") != digest(
                Path(__file__).with_name("bridge.py")):
            raise ValueError("构建文件在安装期间改变")
        record = {
            "schema": 1,
            "common_dialog_sets": COMMON_DIALOG_SETS,
            "files": {name: digest(stage / name)
                      for name in ("guard.exe", "bridge.py")},
            "launcher": str(launcher),
            "backup": str(backup),
            "previous_launcher_sha256": digest(backup),
        }
        atomic_write(stage / "installed.json",
                     json.dumps(record, ensure_ascii=False, indent=2) + "\n",
                     0o600)
        if launcher.read_text() != text:
            raise ValueError("启动器在安装期间改变")
        stage.rename(destination)
    if args.update:
        text = text[:start] + block.rstrip("\n") + text[stop:]
    else:
        text = text.replace(anchor, block + anchor)
    atomic_write(launcher, text,
                 launcher.stat().st_mode & 0o777)
    print(json.dumps({"destination": str(destination),
                      "backup": str(backup)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
