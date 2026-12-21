#!/usr/bin/env python3
"""Record local Arch Wine checks, then recheck the exact source at release."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
ARCH = "https://archlinux.org/packages/extra/x86_64/wine/json/"
# The official JSON has no checksum. Pin the signed pack used for review.
ARCHIVES = {
    "wine-11.23-1-x86_64.pkg.tar.zst":
        "b75cfc69e706f19c2b32dbf85cd72c1e1ac1035d591a050601e4833e31b713ee",
}
TAG = r"v(?:0|[1-9]\d*)(?:\.(?:0|[1-9]\d*)){2}"
ACCEPTANCE = (
    "launch-exit", "workbench-rime", "search", "picker-refocus",
    "clipboard-in-out", "camera-preview",
)
SMOKE = (
    "private desktop exited", "Thunar selected folder", "RichEdit",
    "Wine job i686", "Wine job x86_64", "GTK 20",
    "Wine visibility stock i686", "Wine visibility stock x86_64",
    "Wine visibility fixed i686", "Wine visibility fixed x86_64",
)


def require(valid, reason):
    if not valid:
        raise ValueError(reason)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def receipt(tag):
    require(re.fullmatch(TAG, tag, re.ASCII), "需要正式版本标签 vMAJOR.MINOR.PATCH")
    return f"validation/wine-{tag}.json"


def source_digest(tag):
    """Cover names, modes and object IDs. A merge commit may have a new ID."""
    excluded = receipt(tag).encode()
    entries = git("ls-tree", "-rz", "--full-tree", "HEAD").split(b"\0")
    return hashlib.sha256(b"\0".join(
        line for line in entries if line and line.split(b"\t", 1)[1]
        != excluded)).hexdigest()


def official(data):
    require(isinstance(data, dict) and data.get("pkgname") == "wine"
            and data.get("repo") == "extra" and data.get("arch") == "x86_64"
            and type(data.get("epoch")) is int and data["epoch"] == 0,
            "无法确认 Arch Extra x86_64 wine 包的来源或 epoch")
    version, release = data.get("pkgver"), data.get("pkgrel")
    require(isinstance(version, str) and isinstance(release, str)
            and re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", version)
            and re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", release),
            "上游版本格式已改变，请重新检查")
    filename = f"wine-{version}-{release}-x86_64.pkg.tar.zst"
    require(data.get("filename") == filename
            and type(data.get("compressed_size")) is int
            and data["compressed_size"] > 0
            and isinstance(data.get("build_date"), str)
            and data["build_date"].endswith("Z"), "上游包信息不完整")
    datetime.fromisoformat(data["build_date"])
    return {key: data[key] for key in (
        "pkgname", "repo", "arch", "epoch", "pkgver", "pkgrel",
        "filename", "compressed_size", "build_date")}


def latest():
    raw = subprocess.check_output([
        "curl", "-qfsS", "--proto", "=https", "--connect-timeout", "10",
        "--max-time", "30", "--retry", "3", ARCH,
    ], timeout=155)
    return official(json.loads(raw))


def archive_check(info, cache):
    """Compare all packaged runtime files and headers with the signed tar."""
    version = f"{info['pkgver']}-{info['pkgrel']}"
    path = cache / info["filename"]
    require(path.stat().st_size == info["compressed_size"],
            "缓存包大小与官方记录不一致")
    subprocess.run(["pacman-key", "--verify", str(path) + ".sig", path],
                   check=True, timeout=60)
    pkg = subprocess.check_output(["pacman", "-Q", "wine"], text=True)
    runtime = subprocess.check_output(["/usr/bin/wine", "--version"], text=True)
    require(pkg.strip() == "wine " + version
            and runtime.strip() == "wine-" + info["pkgver"],
            "本机 Wine 与 Arch 最新包不一致")
    counts = {"files": 0, "links": 0}
    metadata = set()
    checked = set()
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        require(ARCHIVES.get(path.name) == digest,
                "请先审核新版 Wine 的签名包和组件，更新归档哈希")
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r|zst") as package:
            for entry in package:
                name = entry.name
                if name == ".PKGINFO":
                    content = package.extractfile(entry).read()
                    metadata = set(content.decode().splitlines())
                if not name.startswith(("usr/bin/", "usr/lib/wine/",
                                        "usr/share/wine/",
                                        "usr/include/wine/")):
                    continue
                if entry.isdir():
                    continue
                target = Path("/") / name
                require(".." not in target.parts, "包路径无效")
                if entry.issym():
                    require(target.is_symlink() and
                            os.readlink(target) == entry.linkname,
                            f"系统链接已改变：{name}")
                    counts["links"] += 1
                else:
                    require(entry.isfile() and not target.is_symlink()
                            and target.is_file(), f"系统文件缺失：{name}")
                    with package.extractfile(entry) as src, target.open(
                            "rb") as dst:
                        require(hashlib.file_digest(src, "sha256").digest()
                                == hashlib.file_digest(dst, "sha256").digest(),
                                f"系统文件已改变：{name}")
                    counts["files"] += 1
                    checked.add(name)
    date = datetime.fromisoformat(info["build_date"])
    require({"pkgname = wine", "pkgver = " + version, "arch = x86_64",
             f"builddate = {int(date.timestamp())}"} <= metadata,
            "签名包的构建标识与官方最新包不一致")
    require({"usr/bin/wine", "usr/bin/wineserver",
             "usr/lib/wine/i386-windows/riched20.dll",
             "usr/lib/wine/x86_64-unix/ntdll.so"} <= checked,
            "安装包缺少关键组件")
    return dict(counts, sha256=digest)


def modules(root):
    return sorted(p.parent.name for p in (root / "modules").glob(
        "*/module.json") if p.parent.name != "copyq")


def suite_size(output):
    result = re.findall(r"^Ran ([0-9]+) tests? in .+$", output, re.M)
    require(len(result) == 1 and int(result[0]) > 0 and
            re.search(r"^OK$", output, re.M) and
            not re.search(r"^OK \(|^FAILED| \.\.\. skipped ", output, re.M),
            "完整测试未通过或存在跳过项")
    return int(result[0])


def inventory():
    loader = unittest.TestLoader()
    suite = loader.discover(str(ROOT / "tests"))
    require(not loader.errors, "测试发现失败")
    return suite.countTestCases()


def check_evidence(data, tag, info, digest, names, tests):
    require(isinstance(data, dict) and type(data.get("schema")) is int
            and data["schema"] == 1 and data.get("tag") == tag,
            "缺少当前版本的验证记录")
    require(data.get("source_sha256") == digest, "源码与验证记录不一致")
    require(data.get("arch") == info, "Arch Wine 最新包已变化，请重新验证")
    archive = data.get("package")
    require(isinstance(archive, dict)
            and type(archive.get("files")) is int and archive["files"] > 0
            and type(archive.get("links")) is int and archive["links"] >= 0
            and info["filename"] in ARCHIVES
            and archive.get("sha256") == ARCHIVES[info["filename"]],
            "缺少签名包核对记录")
    require(names and data.get("modules") == names,
            "缺少构建或安装预检")
    require(type(data.get("tests")) is int and data["tests"] == tests > 0
            and type(data.get("skipped")) is int and data["skipped"] == 0
            and data.get("xim_cases") == 19
            and data.get("smoke") == list(SMOKE),
            "缺少完整测试、XIM 或 Wine 隔离验收")
    require(data.get("desktop") == list(ACCEPTANCE), "实际桌面验收未完成")
    checked = datetime.fromisoformat(str(data.get("checked_at")))
    require(checked.tzinfo is not None and
            datetime.fromisoformat(info["build_date"]) <= checked
            <= datetime.now(timezone.utc), "验收时间无效")


def run(command, root, env, timeout=600):
    label = command[:3]
    if command[0] == "bwrap":
        label = [command[command.index("-B") + 1]]
    print("检查", " ".join(map(str, label)), flush=True)
    p = subprocess.run(command, cwd=root, env=env, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       timeout=timeout)
    if p.returncode:
        print(p.stdout[-5000:], file=sys.stderr)
        p.check_returncode()
    return p.stdout


def isolated(root, xvfb, script, args=()):
    env = {
        "HOME": "/tmp/home", "TMPDIR": "/tmp", "XDG_RUNTIME_DIR": "/tmp/run",
        "XDG_DATA_HOME": "/tmp/home/data", "XDG_CACHE_HOME": "/tmp/home/cache",
        "XDG_CONFIG_HOME": "/tmp/home/config", "PATH": "/usr/bin:/bin",
        "LANG": "C.UTF-8", "USER": os.environ["USER"], "WINEDEBUG": "-all",
        "WECOM_TEST_NATIVE": "1", "WECOM_TEST_RICHEDIT": "1",
        "WECOM_TEST_COPYQ": "1", "QT_QPA_PLATFORM": "offscreen",
        "PYTHONDONTWRITEBYTECODE": "1", "WECOM_WINE_BUILD_CACHE": "/mnt/cache",
    }
    return run([
        "bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid",
        "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
        "--tmpfs", "/mnt", "--bind", root, "/mnt/src",
        "--bind", root.parent / "cache", "/mnt/cache",
        "--ro-bind", xvfb, "/mnt/Xvfb", "--tmpfs", "/home",
        "--tmpfs", "/run", "--tmpfs", "/tmp", "--dir", "/tmp/.X11-unix",
        "--tmpfs", "/var/lib/xkb", "--dir", "/tmp/home", "--dir", "/tmp/run",
        "--chdir", "/mnt/src", "/bin/sh", "-ec",
        'chmod 700 /tmp/home /tmp/run && exec dbus-run-session -- "$@"',
        "test", "/usr/bin/python3", "-B", script, *args,
    ], root, env)


def test_snapshot(args, root):
    cache = root.parent / "cache"
    cache.mkdir(mode=0o700)
    prefix = str(args.prefix.resolve(strict=True))
    xvfb = args.xvfb.resolve(strict=True)
    env = dict(os.environ, PATH="/usr/bin:/bin", PYTHONDONTWRITEBYTECODE="1",
               XDG_DATA_HOME=str(root.parent / "state"),
               WECOM_WINE_BUILD_CACHE=str(cache))
    names = modules(root)
    for name in names:
        build = ["./wecom-fix", "build", name, "--prefix", prefix]
        if args.wine_source:
            build += ["--wine-source", args.wine_source.resolve(strict=True)]
        run(build, root, env, 2400)
        run(["./wecom-fix", "install", name, "--prefix", prefix, "--dry-run"],
            root, env)
    output = isolated(root, xvfb, "tools/check.py")
    count = suite_size(output)
    print(f"{count} 个测试全部通过，无跳过项", flush=True)
    rows = isolated(root, xvfb, "modules/xim-reconnect/run_tests.py", [
        "--xvfb", "/mnt/Xvfb", "--library",
        "build/xim-reconnect/libX11.so.6.4.0", "--output", "/tmp/xim.json",
    ])
    require(len(re.findall(r'^\{"library":', rows, re.M)) == 19,
            "XIM 对照测试不完整")
    output = run(["python3", "-B", "tools/wine_smoke.py", "--xvfb", xvfb],
                 root, env)
    for item in SMOKE:
        require(re.search(r"^PASS " + re.escape(item) + r"(?: |$)",
                          output, re.M), "隔离验收缺少 " + item)
    return {"modules": names, "tests": count, "skipped": 0, "xim_cases": 19,
            "smoke": list(SMOKE)}


def render(data):
    text = json.dumps(data, indent=2) + "\n"
    text = text.replace('"source_sha256": "', '"source_sha256":\n    "')
    require(all(len(line) <= 80 for line in text.splitlines()),
            "发版记录存在过长行")
    return text


def record(args):
    require(sorted(args.accept) == sorted(ACCEPTANCE),
            "仅在逐项完成实际验收后确认 " + " ".join(ACCEPTANCE))
    require(not git("status", "--porcelain", "--untracked-files=normal"),
            "请先提交待测源码，清理未跟踪的文件")
    path = ROOT / receipt(args.tag)
    source = source_digest(args.tag)
    info = latest()
    package = archive_check(info, args.package_cache)
    with tempfile.TemporaryDirectory(prefix="wecom-release-") as work:
        root = Path(work) / "src"
        snapshot = Path(work) / "source.tar"
        git("archive", "HEAD", "--output", str(snapshot))
        with tarfile.open(snapshot) as archive:
            archive.extractall(root, filter="data")
        results = test_snapshot(args, root)
    require(latest() == info and source_digest(args.tag) == source,
            "检查期间上游或当前提交发生了变化")
    require(package == archive_check(info, args.package_cache),
            "检查期间系统组件已变化")
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    data = dict(schema=1, tag=args.tag, source_sha256=source, arch=info,
                package=package, desktop=list(ACCEPTANCE), **results,
                checked_at=stamp)
    check_evidence(data, args.tag, info, source, modules(ROOT), inventory())
    path.parent.mkdir(exist_ok=True)
    require(not path.parent.is_symlink(), "验证目录不能是符号链接")
    text = render(data)
    require(not git("status", "--porcelain", "--untracked-files=normal"),
            "验证期间工作区有改动，请先检查再记录")
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        f.write(text)
    os.replace(f.name, path)
    print("已写入", path.relative_to(ROOT))


def verify(tag):
    name = receipt(tag)
    data = json.loads(git("show", f"HEAD:{name}"))
    check_evidence(data, tag, latest(), source_digest(tag), modules(ROOT),
                   inventory())
    print(tag, data["arch"]["filename"], data["tests"], "项测试与实机验收通过")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    capture = commands.add_parser("record", help="运行完整检查并记录桌面验收")
    capture.add_argument("--tag", required=True)
    capture.add_argument("--prefix", type=Path, required=True)
    capture.add_argument("--package-cache", type=Path,
                         default=Path("/var/cache/pacman/pkg"))
    capture.add_argument("--wine-source", type=Path)
    capture.add_argument("--xvfb", type=Path, default=shutil.which("Xvfb"))
    capture.add_argument("--accept", nargs="+", choices=ACCEPTANCE,
                         required=True, help="仅列出本版本确实通过的桌面验收项")
    commands.add_parser("verify", help="核对提交与 Arch 最新 Wine").add_argument(
        "--tag", required=True)
    args = parser.parse_args()
    try:
        if args.action == "record":
            require(args.xvfb, "需要 Xvfb，可通过 --xvfb 指定路径")
            record(args)
        else:
            verify(args.tag)
    except (ValueError, KeyError, OSError, subprocess.SubprocessError,
            tarfile.TarError) as error:
        parser.exit(1, f"Wine 验证未通过：{error}\n")


if __name__ == "__main__":
    main()
