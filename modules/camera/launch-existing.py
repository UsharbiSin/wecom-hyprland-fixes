#!/usr/bin/env python3
"""按系统组件指纹复用或重建摄像头修复，再启动原企业微信入口。"""
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time

TARGETS = tuple(Path("/usr/lib/wine/x86_64-unix") / name
                for name in ("qcap.so", "ntdll.so"))
TIMEOUT = 60.0


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fingerprints():
    return {str(path): digest(path) for path in TARGETS}


def private_directory(path):
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) & 0o077):
        raise ValueError("摄像头缓存必须是当前用户所有的私有目录")


def verify_profile(directory, targets):
    if directory.is_symlink():
        raise ValueError("摄像头缓存目录不能是符号链接")
    profile = directory / "build-profile.json"
    library = directory / "qcap.so"
    if any(path.is_symlink() or not path.is_file()
           for path in (profile, library)):
        raise ValueError("缺少完整的摄像头构建记录或产物")
    data = json.loads(profile.read_text())
    if not isinstance(data, dict) or type(data.get("schema")) is not int:
        raise ValueError("摄像头构建记录格式无效")
    files = data.get("files")
    if (data["schema"] != 1 or data.get("targets") != targets or
            not re.fullmatch(r"wine-\d+\.\d+(?:\.\d+)?",
                             str(data.get("profile", ""))) or
            not isinstance(files, dict) or set(files) != {"qcap.so"} or
            files["qcap.so"] != digest(library)):
        raise ValueError("摄像头缓存与当前 Wine 或产物不匹配")
    return library


@contextlib.contextmanager
def locked(path, deadline):
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) & 0o077):
            raise ValueError("摄像头更新锁不是当前用户的私有文件")
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("等待摄像头更新锁超时")
                time.sleep(min(0.05, max(0, deadline - time.monotonic())))
        yield
    finally:
        os.close(fd)


def run_build(directory, output, timeout):
    """超时连同编译子进程退出，避免在后台留下半次更新。"""
    log = output / "build.log"
    with log.open("wb") as stream:
        process = subprocess.Popen(
            [sys.executable, str(directory / "build.py"),
             "--output", str(output)], stdout=stream,
            stderr=subprocess.STDOUT, start_new_session=True,
        )
        try:
            result = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired as error:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            raise TimeoutError("摄像头自动重建超时") from error
    if result:
        lines = log.read_text(errors="replace").splitlines()
        detail = lines[-1] if lines else f"退出状态 {result}"
        raise ValueError("摄像头自动重建未通过：" + detail)


def matching(directory, targets):
    try:
        return verify_profile(directory, targets)
    except (OSError, ValueError, TypeError):
        return None


def publish(staging, destination):
    """验证后再发布整套缓存，失败则恢复先前目录。"""
    backup = destination.with_name(destination.name + ".previous")
    if destination.is_symlink() or backup.exists() or backup.is_symlink():
        raise ValueError("摄像头缓存发布路径异常")
    if destination.exists():
        destination.replace(backup)
    try:
        staging.replace(destination)
    except OSError:
        if backup.exists():
            backup.replace(destination)
        raise
    if backup.exists():
        shutil.rmtree(backup)


def ensure_library(directory, timeout=TIMEOUT):
    deadline = time.monotonic() + timeout
    targets = fingerprints()
    library = matching(directory, targets)
    if library:
        return library
    cache = directory / "cache"
    private_directory(cache)
    with locked(cache / ".lock", deadline):
        # 等待别的启动进程时可能完成升级或重建，必须重新取系统指纹。
        targets = fingerprints()
        key = hashlib.sha256(
            json.dumps(targets, sort_keys=True).encode()).hexdigest()
        destination = cache / key
        library = matching(destination, targets)
        if library:
            return library
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("摄像头自动更新等待超时")
        with tempfile.TemporaryDirectory(
                prefix=".camera-build-", dir=cache) as temporary:
            staging = Path(temporary) / "result"
            staging.mkdir(mode=0o700)
            run_build(directory, staging, remaining)
            verify_profile(staging, targets)
            if fingerprints() != targets:
                raise ValueError("重建期间 Wine 发生变化，未加载摄像头补丁")
            publish(staging, destination)
        return verify_profile(destination, fingerprints())


def command_for(directory, command, timeout=TIMEOUT):
    environment = dict(os.environ, WECOM_CAMERA_VIEW="v2")
    if os.environ.get("WECOM_CAMERA_VIEW") == "v2":
        return command, environment
    try:
        if not os.access("/usr/bin/bwrap", os.X_OK):
            raise ValueError("缺少可执行的 bubblewrap")
        library = ensure_library(directory, timeout)
        # 查缓存与 exec 之间再次核对原件；绝不以旧库覆盖已升级后端。
        verify_profile(library.parent, fingerprints())
        command = [
            "/usr/bin/bwrap", "--bind", "/", "/", "--dev-bind",
            "/dev", "/dev", "--ro-bind", str(library),
            str(TARGETS[0]), *command,
        ]
    except (OSError, ValueError, TypeError, subprocess.SubprocessError) as e:
        print("企业微信摄像头修复已跳过：" + str(e), file=sys.stderr)
    return command, environment


def main():
    if len(sys.argv) < 2:
        raise SystemExit("usage: launch-existing.py EXISTING_LAUNCHER [ARGS]")
    original = sys.argv[1:]
    directory = Path(__file__).resolve().parent
    command, environment = command_for(directory, original)
    try:
        os.execvpe(command[0], command, environment)
    except OSError as error:
        if command == original:
            raise
        print("企业微信摄像头修复启动失败：" + str(error), file=sys.stderr)
        os.execvpe(original[0], original, environment)


if __name__ == "__main__":
    main()
