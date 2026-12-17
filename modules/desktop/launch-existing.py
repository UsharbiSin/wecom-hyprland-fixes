#!/usr/bin/env python3
"""为既有启动器建立私有 Explorer 视图，不替换前缀或系统原文件。"""
import argparse
import importlib.util
import hashlib
import os
from pathlib import Path
import select
import stat
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ORIGINALS = {
    32: Path("/usr/lib/wine/i386-windows/explorer.exe"),
    64: Path("/usr/lib/wine/x86_64-windows/explorer.exe"),
}
TARGETS = ((64, "explorer.exe"), (64, "system32/explorer.exe"),
           (32, "syswow64/explorer.exe"))


def check_pe(path, bits):
    with Path(path).open("rb") as stream:
        head = stream.read(64)
        if len(head) != 64 or head[:2] != b"MZ":
            raise ValueError(f"不是有效 PE 文件：{path}")
        offset, = struct.unpack_from("<I", head, 60)
        stream.seek(offset)
        header = stream.read(26)
    machine = 0x14c if bits == 32 else 0x8664
    magic = 0x10b if bits == 32 else 0x20b
    if (len(header) != 26 or header[:4] != b"PE\0\0" or
            struct.unpack_from("<H", header, 4)[0] != machine or
            struct.unpack_from("<H", header, 24)[0] != magic):
        raise ValueError(f"Explorer 必须为 {bits} 位 PE：{path}")


def check_files(prefix, artifacts, originals=None):
    prefix = Path(prefix).resolve(strict=True)
    artifacts = Path(artifacts).resolve(strict=True)
    if ":" in str(artifacts):
        raise ValueError("桌面产物路径含冒号，无法加入 PATH")
    originals = ORIGINALS if originals is None else originals
    bindings = []
    for bits, relative in TARGETS:
        target = prefix / "drive_c/windows" / relative
        if target.is_symlink() or not target.resolve().is_relative_to(prefix):
            raise ValueError(f"Explorer 入口不能离开专用前缀：{target}")
        proxy = artifacts / f"explorer-proxy-{bits}.exe"
        check_pe(target, bits)
        check_pe(proxy, bits)
        check_pe(originals[bits], bits)
        bindings.extend(["--ro-bind", str(proxy), str(target)])
    for relative in ("thunar-bridge.py", "bin/xdg-open"):
        if not (artifacts / relative).is_file():
            raise ValueError(f"缺少桌面桥文件：{relative}")
    return prefix, artifacts, bindings


def secure_state(path):
    path = Path(path)
    if not path.is_absolute():
        raise ValueError("状态目录必须是绝对路径")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or
            stat.S_IMODE(info.st_mode) != 0o700):
        raise PermissionError("状态目录必须是当前用户所有的 0700 独立目录")
    return path.resolve()


def load_bridge(artifacts):
    spec = importlib.util.spec_from_file_location(
        "wecom_existing_thunar", artifacts / "thunar-bridge.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module



def snapshot_originals(state, originals=None):
    """当前系统原件的私有别名避开 explorer.exe=n，不锁定 Wine 版本。"""
    originals = ORIGINALS if originals is None else originals
    result = {}
    sources = {bits: Path(path).read_bytes()
               for bits, path in originals.items()}
    for bits, content in sources.items():
        digest = hashlib.sha256(content).hexdigest()
        alias = state / f"wine-shell-{bits}-{digest}.exe"
        if alias.exists() or alias.is_symlink():
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
            fd = os.open(alias, flags)
            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(stream.fileno())
                valid = (stat.S_ISREG(info.st_mode) and
                         info.st_uid == os.getuid() and info.st_nlink == 1 and
                         stat.S_IMODE(info.st_mode) == 0o600)
                if not valid or stream.read() != content:
                    raise ValueError(f"当前 Explorer 私有副本损坏：{alias}")
        else:
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(
                        dir=state, prefix=".wine-shell-", delete=False) as out:
                    temporary = Path(out.name)
                    out.write(content)
                    out.flush()
                    os.fsync(out.fileno())
                check_pe(temporary, bits)
                os.replace(temporary, alias)
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
        check_pe(alias, bits)
        result[bits] = alias
    for bits, path in originals.items():
        if Path(path).read_bytes() != sources[bits]:
            raise ValueError("复制期间 Wine 原件已变化，请等待升级完成后重试")
    return result


def environment(prefix, artifacts, state, base=None, originals=None):
    originals = ORIGINALS if originals is None else originals
    env = dict(os.environ if base is None else base)
    env.update(WINEPREFIX=str(prefix), WECOM_DESKTOP_VIEW=str(prefix),
               WECOM_THUNAR_QUEUE=str(state / "thunar-queue"),
               WECOM_EXPLORER_ORIGINAL32=str(originals[32]),
               WECOM_EXPLORER_ORIGINAL64=str(originals[64]))
    overrides = env.get("WINEDLLOVERRIDES", "").rstrip(";")
    env["WINEDLLOVERRIDES"] = (
        (overrides + ";" if overrides else "") + "explorer.exe=n")
    env["PATH"] = str(artifacts / "bin") + os.pathsep + env.get("PATH", "")
    return env


def start_bridge(artifacts, env, timeout=5):
    bridge = load_bridge(artifacts)
    fd = bridge.secure_open(Path(env["WECOM_THUNAR_QUEUE"]))
    os.close(fd)
    read_fd, write_fd = os.pipe()
    process = None
    try:
        child_env = dict(env, WECOM_THUNAR_READY_FD=str(write_fd))
        process = subprocess.Popen(
            [sys.executable, str(artifacts / "thunar-bridge.py")],
            env=child_env, pass_fds=(write_fd,),
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True)
        os.close(write_fd)
        write_fd = -1
        readable, _, _ = select.select([read_fd], [], [], timeout)
        if not readable or os.read(read_fd, 32) != b"ready\n":
            raise RuntimeError("Thunar 桥接器未就绪，未启动企业微信")
    except BaseException:
        if process is not None and process.poll() is None:
            process.terminate()
            process.wait(timeout=3)
        raise
    finally:
        os.close(read_fd)
        if write_fd >= 0:
            os.close(write_fd)
    return process



def run_managed(command, env, bridge):
    """等待专用前缀结束，避免启动前端早退时提前回收自己的桥接器。"""
    try:
        result = subprocess.run(command, env=env, check=False)
        if result.returncode == 0:
            subprocess.run(["wineserver", "-w"], env=env, check=True)
        return result.returncode
    finally:
        if bridge.poll() is None:
            bridge.terminate()
        try:
            bridge.wait(timeout=3)
        except subprocess.TimeoutExpired:
            bridge.kill()
            bridge.wait(timeout=3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix", required=True, type=Path)
    parser.add_argument("--state-dir", required=True, type=Path)
    parser.add_argument("--artifacts", type=Path, default=HERE)
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--managed-session", action="store_true",
                        help="等待专用 Wine 会话结束后回收本次桥接进程")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    try:
        prefix, artifacts, bindings = check_files(args.prefix, args.artifacts)
        if not os.access("/usr/bin/bwrap", os.X_OK):
            raise ValueError("缺少 Bubblewrap")
        if args.check_only:
            print("3 个 Explorer 入口、转接器和当前系统原件架构检查通过。")
            return 0
        if not command:
            parser.error("在 -- 后提供现有启动器及其参数")
        if os.environ.get("WECOM_DESKTOP_VIEW") == str(prefix):
            raise ValueError("启动器未检查 WECOM_DESKTOP_VIEW，拒绝递归包装")
        state = secure_state(args.state_dir)
        originals = snapshot_originals(state)
        env = environment(prefix, artifacts, state, originals=originals)
        bridge = start_bridge(artifacts, env)
        command = ["/usr/bin/bwrap", "--bind", "/", "/",
                   "--dev-bind", "/dev", "/dev", *bindings, *command]
        if args.managed_session:
            return run_managed(command, env, bridge)
        os.execvpe(command[0], command, env)
    except (OSError, ValueError, RuntimeError,
            subprocess.CalledProcessError) as error:
        parser.exit(1, f"企业微信桌面桥未启动：{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
