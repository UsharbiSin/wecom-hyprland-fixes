#!/usr/bin/env python3
"""Build the two verified Wine 11.23 components from a pinned source archive.

No user prefix, Wine session, registry or clipboard is touched here.
The build is host-local. Neither executable is shipped in the repository.
"""
import argparse
import fcntl
import hashlib
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
REVISION = "6a4bd25bb98dd0a840bef4a5ee8e8f4e07f3a987"
URL = "https://codeload.github.com/wine-mirror/wine/tar.gz/" + REVISION
ARCHIVE = "96445184defe20f58b88c69a00a5a20b4b811158c3fd2b78f46a1002aea37362"
PATCHES = {
    "editor-callback.patch":
        "70313d94560e44d706bb1bcd3278c70e6ebb3e6e19ca532e43be92c4ef71202a",
    "server-guard.patch":
        "2bdd50d42d536ab6e4415d5d214d21ce40df670eae0f5859000f6927c11148b7",
    "server-visibility.patch":
        "437a26f66495134bd06d1a3a77e7e40b2b9c64a62d8f65cd210aa84e29d7723f",
}
PRODUCTS = {
    "riched20.dll":
        "211261aeb75580e0239c5062a3ad91d34c6d7b9117e42737fe6833a39a9b89ac",
    "wineserver":
        "e4460ec3cbb2eef7dcc1e8687e9990fc0210a03ecde96cad1bea4e1d952b968b",
}
CONFIGURE = (
    "--enable-archs=i386,x86_64", "--without-wayland", "--without-x",
    "--disable-tests", "--without-alsa", "--without-pulse",
    "--without-cups", "--without-gstreamer", "--without-pcap",
    "--without-dbus",
)


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify(path, expected):
    if path.is_symlink() or not path.is_file() or digest(path) != expected:
        raise ValueError(f"Wine 11.23 文件校验失败：{path.name}")


def cache_path():
    default = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    override = os.environ.get("WECOM_WINE_BUILD_CACHE")
    root = Path(override) if override else default / "wecom-fixes" / "11.23"
    return private_dir(root)


def private_dir(root):
    if not root.is_absolute():
        raise ValueError("构建缓存必须为绝对路径")
    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    info = root.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o022):
        raise ValueError("构建缓存须为当前用户所有且不允许其他用户写入")
    return root


def product_path(root, name):
    # v0.6.0 caches the job-only service at root/wineserver. Leave it
    # available for rollback and share the unchanged DLL and archive.
    if name == "wineserver":
        root = private_dir(root / PRODUCTS[name])
    return root / name


def extract(root, tmp):
    """Check the archive on the same descriptor used for extraction."""
    supplied = os.environ.get("WECOM_WINE_ARCHIVE")
    archive = Path(supplied) if supplied else root / "wine-11.23.tar.gz"
    if not supplied and not archive.exists():
        download = tmp / "source.tar.gz"
        subprocess.run([
            "curl", "-q", "--fail", "--silent", "--show-error",
            "--location", "--retry", "2", "--max-time", "180",
            "--proto", "=https", "--proto-redir", "=https",
            "--max-filesize", "85000000", "-o", str(download), URL,
        ], check=True)
        verify(download, ARCHIVE)
        download.replace(archive)
    if archive.is_symlink() or not archive.is_file():
        raise ValueError("Wine 源码包必须是常规文件")
    with archive.open("rb") as inp:
        if hashlib.file_digest(inp, "sha256").hexdigest() != ARCHIVE:
            raise ValueError("Wine 11.23 源码包哈希不匹配")
        inp.seek(0)
        with tarfile.open(fileobj=inp, mode="r:gz") as bundle:
            for item in bundle:
                parts = Path(item.name).parts
                if (not parts or parts[0] != "wine-" + REVISION or
                        ".." in parts or not (item.isfile() or item.isdir())):
                    raise ValueError("Wine 源码包目录结构异常")
                bundle.extract(item, tmp, filter="data")
    source = tmp / "wine-1123-src"
    (tmp / ("wine-" + REVISION)).rename(source)
    return source


def compile_components(root, tmp):
    source = extract(root, tmp)
    build = tmp / "build"
    build.mkdir()
    env = dict(PATH="/usr/bin:/bin", HOME=str(tmp), LC_ALL="C",
               TZ="UTC", SOURCE_DATE_EPOCH="1795812350")
    for name, expected in PATCHES.items():
        patch = (HERE / name).read_bytes()
        if hashlib.sha256(patch).hexdigest() != expected:
            raise ValueError("Wine 兼容补丁不匹配")
        subprocess.run(
            ["patch", "-s", "-p1", "--batch", "--fuzz=0"], input=patch,
            cwd=source, check=True, env=env,
        )

    def run(*cmd):
        subprocess.run(cmd, env=env, cwd=build, check=True, timeout=1200,
                       stdout=subprocess.DEVNULL)

    dll = "dlls/riched20/i386-windows/riched20.dll"
    jobs = min(max(os.cpu_count() or 2, 1), 8)
    run("../wine-1123-src/configure", *CONFIGURE)
    run("make", "-j" + str(jobs), "CFLAGS=-O2 -g0", "i386_CFLAGS=-O2 -g0",
        "i386_LDFLAGS=-Wl,--disable-stdcall-fixup -Wl,--no-insert-timestamp",
        dll, "server/wineserver")
    run("i686-w64-mingw32-strip", "--strip-debug", "-o",
        "../riched20.dll", dll)
    run("strip", "--strip-debug", "-o", "../wineserver", "server/wineserver")
    for name, expected in PRODUCTS.items():
        verify(tmp / name, expected)
    for name in PRODUCTS:
        (tmp / name).replace(product_path(root, name))


def component(name):
    if name not in PRODUCTS:
        raise ValueError("未知 Wine 构建目标")
    root = cache_path()
    flags = os.O_CREAT | os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW
    with os.fdopen(os.open(root / ".build.lock", flags, 0o600), "r+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = product_path(root, name)
        if not os.path.lexists(path):
            with tempfile.TemporaryDirectory(dir=root) as tmp:
                compile_components(root, Path(tmp))
        verify(path, PRODUCTS[name])
        return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--component", choices=PRODUCTS, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    target = args.output.absolute()
    if os.path.lexists(target):
        parser.error("请指定尚不存在的私有输出路径")
    source = component(args.component)
    with source.open("rb") as inp, target.open("xb") as out:
        shutil.copyfileobj(inp, out)
    verify(target, PRODUCTS[args.component])
    target.chmod(0o700)
    print(PRODUCTS[args.component], target)


if __name__ == "__main__":
    main()
