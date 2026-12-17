#!/usr/bin/env python3
"""Swap one private Wine Explorer file with a recoverable transaction.

The caller must stop the affected processes normally before apply. Restore
only changes the on-disk file; an already mapped candidate can remain until
normal process exit. This tool does not inspect or stop processes or app data.
Concurrent external changes to the target must be excluded by the caller.
"""
import argparse
import base64
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import sys
import tempfile


TARGET = "drive_c/windows/system32/wecom-explorer-original.exe"
RECORD = "transaction.json"
BACKUP = "original.exe"
SYSTEM_ROOTS = {
    "bin", "boot", "dev", "etc", "lib", "lib32", "lib64", "proc",
    "sbin", "sys", "usr",
}


def absolute(path):
    """Reject aliases instead of silently resolving a symlink or '..'."""
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("an absolute path without '..' is required")
    return path


def checked_path(path, directory=False):
    path = absolute(path)
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode):
            raise ValueError(f"symlink is not allowed: {part}")
        if part != path and not stat.S_ISDIR(info.st_mode):
            raise ValueError(f"parent is not a directory: {part}")
    wanted = stat.S_ISDIR if directory else stat.S_ISREG
    if not wanted(info.st_mode):
        raise ValueError(f"wrong file type: {path}")
    return info


def private(info, mode):
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != mode:
        raise ValueError(f"state must be owned by this user with mode {mode:o}")
    if stat.S_ISREG(info.st_mode) and info.st_nlink != 1:
        raise ValueError("state files must not have hard links")


def fingerprint(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            info.st_ctime_ns)


def read_file(path, state_file=False, include_xattrs=False):
    """Read a regular non-symlink file and reject concurrent replacement."""
    before = checked_path(path)
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(descriptor, "rb") as source:
        opened = os.fstat(source.fileno())
        if fingerprint(before) != fingerprint(opened):
            raise ValueError("file changed while opening")
        if state_file:
            private(opened, 0o600)
        data = source.read()
        if include_xattrs:
            attrs = {
                name: base64.b64encode(os.getxattr(descriptor, name)).decode()
                for name in os.listxattr(descriptor)
            }
        after = os.fstat(source.fileno())
    current = checked_path(path)
    if any(fingerprint(info) != fingerprint(before)
           for info in (after, current)):
        raise ValueError("file changed while reading")
    result = (data, stat.S_IMODE(before.st_mode))
    return (*result, attrs) if include_xattrs else result


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def expected_hash(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("expected SHA256 must be 64 lowercase hex digits")
    return value


def verified(path, expected, state_file=False, include_xattrs=False):
    result = read_file(path, state_file, include_xattrs)
    if sha256(result[0]) != expected_hash(expected):
        raise ValueError(f"SHA256 mismatch: {path}")
    return result


def target_path(prefix, relative):
    prefix = absolute(prefix)
    checked_path(prefix, directory=True)
    if prefix == Path("/") or prefix.parts[1] in SYSTEM_ROOTS:
        raise ValueError("system paths are not a private Wine prefix")
    if relative != TARGET:
        raise ValueError(f"only this relative target is allowed: {TARGET}")
    target = prefix / relative
    if not target.is_relative_to(prefix):
        raise ValueError("target must be inside the explicit prefix")
    checked_path(target)
    return target


def sync_directory(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def atomic_write(path, data, mode, before_replace=None, xattrs=None,
                 owner=None):
    """Never write through the existing target inode (including hard links)."""
    checked_path(path.parent, directory=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix=f".{path.name}.", dir=path.parent,
    )
    temporary = Path(temporary)
    try:
        with os.fdopen(descriptor, "wb") as output:
            output.write(data)
            output.flush()
            if owner is not None:
                os.fchown(output.fileno(), *owner)
            os.fchmod(output.fileno(), mode)
            if xattrs is not None:
                for name in os.listxattr(output.fileno()):
                    if name not in xattrs:
                        os.removexattr(output.fileno(), name)
                for name, value in xattrs.items():
                    os.setxattr(output.fileno(), name,
                                base64.b64decode(value, validate=True))
                if stat.S_IMODE(os.fstat(output.fileno()).st_mode) != mode:
                    raise ValueError("restored ACL does not match saved mode")
            os.fsync(output.fileno())
        if before_replace:
            before_replace()
        os.replace(temporary, path)
        sync_directory(path.parent)
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def locked(state):
    state = absolute(state)
    private(checked_path(state, directory=True), 0o700)
    path = state / ".lock"
    descriptor = os.open(
        path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600,
    )
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("lock must be a regular file")
        private(info, 0o600)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            message = "another transaction command is running"
            raise ValueError(message) from error
        yield state
    finally:
        os.close(descriptor)


def write_record(state, record):
    path = state / RECORD
    if os.path.lexists(path):
        private(checked_path(path), 0o600)
    content = (json.dumps(record, indent=2, sort_keys=True) + "\n").encode()
    atomic_write(path, content, 0o600)


def validate_xattrs(attrs):
    if not isinstance(attrs, dict):
        raise ValueError("invalid original xattrs")
    for name, value in attrs.items():
        if not isinstance(name, str) or not isinstance(value, str):
            raise ValueError("invalid xattr name or value")
        data = base64.b64decode(value, validate=True)
        if name not in {"system.posix_acl_access", "system.posix_acl_default"}:
            continue
        if (len(data) < 4 or (len(data) - 4) % 8
                or struct.unpack_from("<I", data)[0] != 2):
            raise ValueError("invalid POSIX ACL xattr")
        for tag, _, identity in struct.iter_unpack("<HHI", data[4:]):
            if tag in (2, 8) and identity == 0xffffffff:
                raise ValueError(
                    "unmapped named ACL identity; run prepare/apply/restore "
                    "in the same host user namespace"
                )


def load_record(state):
    data, _ = read_file(state / RECORD, state_file=True)
    record = json.loads(data)
    keys = {"version", "prefix", "target", "candidate", "original_sha256",
            "candidate_sha256", "original_mode", "original_xattrs",
            "original_uid", "original_gid", "phase"}
    if not isinstance(record, dict) or set(record) != keys:
        raise ValueError("invalid transaction record")
    if record["version"] != 1:
        raise ValueError("unsupported transaction version")
    target = target_path(record["prefix"], record["target"])
    absolute(record["candidate"])
    for key in ("original_sha256", "candidate_sha256"):
        expected_hash(record[key])
    mode = record["original_mode"]
    if type(mode) is not int or not 0 <= mode <= 0o7777:
        raise ValueError("invalid original mode")
    for key in ("original_uid", "original_gid"):
        if type(record[key]) is not int or record[key] < 0:
            raise ValueError("invalid original owner")
    validate_xattrs(record["original_xattrs"])
    if record["phase"] not in {"prepared", "applied", "restored"}:
        raise ValueError("invalid transaction phase")
    if record["original_sha256"] == record["candidate_sha256"]:
        raise ValueError("original and candidate hashes must differ")
    return record, target


def prepare(prefix, target, candidate, original_sha256, candidate_sha256,
            state):
    original_sha256 = expected_hash(original_sha256)
    candidate_sha256 = expected_hash(candidate_sha256)
    if original_sha256 == candidate_sha256:
        raise ValueError("original and candidate hashes must differ")
    actual = target_path(prefix, target)
    candidate = absolute(candidate)
    original, mode, attrs = verified(
        actual, original_sha256, include_xattrs=True,
    )
    validate_xattrs(attrs)
    info = checked_path(actual)
    verified(candidate, candidate_sha256)
    with locked(state) as state:
        if any(os.path.lexists(state / name) for name in (RECORD, BACKUP)):
            raise ValueError("state already contains a transaction or backup")
        record = {
            "version": 1, "prefix": str(absolute(prefix)), "target": target,
            "candidate": str(candidate), "original_sha256": original_sha256,
            "candidate_sha256": candidate_sha256, "original_mode": mode,
            "original_xattrs": attrs, "phase": "prepared",
            "original_uid": info.st_uid, "original_gid": info.st_gid,
        }
        # Backup data and directory are durable before publishing the record.
        atomic_write(state / BACKUP, original, 0o600)
        write_record(state, record)
    return {"phase": "prepared"}


def require_stopped(confirmed):
    if confirmed is not True:
        raise ValueError("caller must confirm affected processes stopped")


def apply(state, confirm_processes_stopped=False):
    require_stopped(confirm_processes_stopped)
    with locked(state) as state:
        record, target = load_record(state)
        verified(state / BACKUP, record["original_sha256"], True)
        candidate, _ = verified(
            record["candidate"], record["candidate_sha256"],
        )

        def unchanged():
            verified(target, record["original_sha256"])

        unchanged()
        atomic_write(target, candidate, record["original_mode"], unchanged,
                     xattrs=record["original_xattrs"],
                     owner=(record["original_uid"], record["original_gid"]))
        record["phase"] = "applied"
        write_record(state, record)
    return {"phase": "applied"}


def restore(state):
    """Restore the disk file; never claim an existing mapped image stopped."""
    with locked(state) as state:
        record, target = load_record(state)
        original, _ = verified(
            state / BACKUP, record["original_sha256"], True,
        )

        def known_target():
            current, mode, attrs = read_file(target, include_xattrs=True)
            digest = sha256(current)
            if digest not in (record["original_sha256"],
                              record["candidate_sha256"]):
                raise ValueError("target conflict: unknown SHA256")
            return digest, mode, attrs

        digest, mode, attrs = known_target()
        info = checked_path(target)
        owner = (record["original_uid"], record["original_gid"])
        if (digest != record["original_sha256"]
                or mode != record["original_mode"]
                or attrs != record["original_xattrs"]
                or (info.st_uid, info.st_gid) != owner):
            atomic_write(target, original, record["original_mode"],
                         known_target, xattrs=record["original_xattrs"],
                         owner=owner)
        record["phase"] = "restored"
        write_record(state, record)
    return {"phase": "restored", "scope": "on-disk file only"}


def status(state):
    with locked(state) as state:
        record, target = load_record(state)
        verified(state / BACKUP, record["original_sha256"], True)
        current, mode = read_file(target)
        digest = sha256(current)
        kind = {record["original_sha256"]: "original",
                record["candidate_sha256"]: "candidate"}.get(
                    digest, "conflict",
                )
        return {
            "phase": record["phase"], "target_content": kind,
            "target_mode": f"{mode:o}",
            "original_mode": f"{record['original_mode']:o}",
            "backup_verified": True,
        }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("prepare", "apply", "restore", "status"):
        sub = commands.add_parser(command)
        sub.add_argument("--state", required=True)
        if command == "prepare":
            for name in ("prefix", "target", "candidate", "original-sha256",
                         "candidate-sha256"):
                sub.add_argument(f"--{name}", required=True)
        elif command == "apply":
            sub.add_argument("--confirm-processes-stopped", action="store_true")
    args = vars(parser.parse_args(argv))
    command = args.pop("command")
    try:
        result = globals()[command](**args)
    except (ValueError, OSError, TypeError) as error:
        parser.exit(1, f"error: {error}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
