#!/usr/bin/env python3
"""Short-lived metadata supervisor; no direct file swaps or Wine termination."""
import argparse
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import select
import signal
import stat
import subprocess
import sys
import time

UTC = timezone.utc
LINE = re.compile(
    r'(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z) '
    r'(READY|ARRIVED|EXPIRED) op=(\d{1,3}) pid=(\d{1,10}) id=(\d{1,10}) '
    r'nif_info=(-1|0|1) body_nonempty=(-1|0|1) title_nonempty=(-1|0|1)')

def emit(event, **fields):
    detail = ''.join(f' {key}={value}' for key, value in fields.items())
    # A stalled pipe must not keep the candidate in place indefinitely.
    # Each whitelisted metadata line is shorter than Linux PIPE_BUF.
    try:
        fd = sys.stdout.fileno()
    except (AttributeError, OSError):
        fd = None  # In-memory output, e.g. a test stream.
    if fd is not None and stat.S_ISFIFO(os.fstat(fd).st_mode):
        poller = select.poll()
        poller.register(fd, select.POLLOUT)
        events = poller.poll(100)
        if not events or not events[0][1] & select.POLLOUT:
            raise BlockingIOError('output_pipe_stalled')
    print(event + detail, flush=True)

def report_cleanup(event, **fields):
    """A closed output stream must never prevent a disk rollback."""
    try:
        emit(event, **fields)
    except (OSError, ValueError):
        pass


@dataclass(frozen=True)
class Metadata:
    timestamp: datetime
    kind: str
    op: int
    pid: int
    icon_id: int
    info: int
    body: int
    title: int

def parse_metadata(line):
    match = LINE.fullmatch(line)
    if not match:
        raise ValueError('invalid_metadata_format')
    timestamp, kind, *numbers = match.groups()
    record = Metadata(
        datetime.fromisoformat(timestamp), kind, *map(int, numbers),
    )
    ready_fields = (
        record.icon_id, record.info, record.body, record.title,
    )
    if kind == 'READY' and (
        record.op != 300 or record.pid == 0
        or ready_fields != (0, -1, -1, -1)
    ):
        raise ValueError('invalid_ready_metadata')
    expiry_fields = (record.op, record.pid, *ready_fields)
    if kind == 'EXPIRED' and expiry_fields != (0, 0, 0, -1, -1, -1):
        raise ValueError('invalid_expiry_metadata')
    payload_flags = (record.body, record.title)
    if kind == 'ARRIVED' and (
        record.op not in (0, 1, 2) or record.pid == 0
        or record.info not in (0, 1)
        or (record.info == 0 and payload_flags != (-1, -1))
        or (
            record.info == 1
            and any(value not in (0, 1) for value in payload_flags)
        )
    ):
        raise ValueError('invalid_arrival_metadata')
    return record

def utc_text(value):
    return value.isoformat(timespec='milliseconds').replace('+00:00', 'Z')

def open_private_empty_log(path):
    # Reject a FIFO even when no writer is present. The observation timer
    # starts only after this check.
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1
        ):
            raise ValueError('log_must_be_owned_regular_0600_single_link')
        if info.st_size:
            raise ValueError('log_must_be_empty_before_launch')
        return fd
    except BaseException:
        os.close(fd)
        raise

class StopRequested(Exception):
    pass

def stop(signum, _frame):
    raise StopRequested(signum)

def supervise(args):
    """The external restore command is idempotent and restores files only."""
    fd = None
    restored = False
    # An external caller may already have applied the diagnostic when no
    # apply command was supplied. Managed apply owns rollback from its start.
    rollback_needed = bool(args.restore_command) and not args.apply_command
    ready = None
    old_handlers = {}
    status = 0

    def restore(reason):
        nonlocal restored
        if not rollback_needed or restored:
            return
        report_cleanup('RESTORE_DISK_BEGIN', reason=reason,
                       runtime_shutdown_pending=1)
        result = subprocess.run(
            args.restore_command, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=15, check=False,
        )
        restored = result.returncode == 0
        report_cleanup('RESTORE_DISK_RESULT', returncode=result.returncode,
                       runtime_shutdown_pending=1)
        if not restored:
            raise RuntimeError('restore_callback_failed')

    try:
        if not args.restore_command:
            raise ValueError('restore_command_required')
        if not args.prefix.is_dir() or not args.launcher.is_file():
            raise ValueError('prefix_or_launcher_missing')
        fd = open_private_empty_log(args.log)
        for sig in (signal.SIGTERM, signal.SIGINT):
            old_handlers[sig] = signal.signal(sig, stop)
        env = os.environ.copy()
        for name in tuple(env):
            if name.startswith('WECOM_BALLOON_DIAG_'):
                del env[name]
        env.update(
            WINEPREFIX=str(args.prefix), WINEDEBUG='-all',
            WECOM_BALLOON_DIAG_MODE='wecom',
            WECOM_BALLOON_DIAG_LOG=args.windows_log,
        )
        start_utc = datetime.now(UTC)
        hard_stop = time.monotonic() + 330
        if args.apply_command:
            emit('APPLY_DISK_BEGIN', runtime_shutdown_pending=1)
            # A failed or interrupted apply may have replaced the file.
            rollback_needed = True
            applied = subprocess.run(
                args.apply_command, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=15, check=False,
            )
            emit('APPLY_DISK_RESULT', returncode=applied.returncode)
            if applied.returncode:
                raise RuntimeError('apply_callback_failed')
        launcher = subprocess.Popen(
            [str(args.launcher)], env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        emit('LAUNCH_REQUESTED', launcher_pid=launcher.pid, app_verified=0,
             observation_limit_utc=utc_text(start_utc + timedelta(seconds=330)))
        deadline_mono = hard_stop
        expired = False
        buffer = b''
        count = 0
        launcher_exit_reported = False
        while time.monotonic() < min(hard_stop, deadline_mono + 2):
            if (
                ready is not None and time.monotonic() >= deadline_mono
                and not restored
            ):
                restore('ready_plus_300_seconds')
            if os.fstat(fd).st_size > 129 * 1024:
                raise ValueError('metadata_log_exceeded_limit')
            chunk = os.read(fd, 4096)
            if chunk:
                buffer += chunk
                while b'\n' in buffer:
                    line, buffer = buffer.split(b'\n', 1)
                    if len(line) > 512 or count >= 1024:
                        raise ValueError('metadata_record_limit')
                    record = parse_metadata(line.decode('ascii'))
                    count += 1
                    if record.kind == 'READY':
                        earliest = start_utc - timedelta(seconds=2)
                        latest = datetime.now(UTC) + timedelta(seconds=2)
                        if (
                            ready is not None
                            or not earliest <= record.timestamp <= latest
                        ):
                            raise ValueError('duplicate_or_stale_ready')
                        ready = record
                        deadline = ready.timestamp + timedelta(seconds=300)
                        remaining = (
                            deadline - datetime.now(UTC)
                        ).total_seconds()
                        duration = min(300, max(0, remaining))
                        deadline_mono = time.monotonic() + duration
                        emit(
                            'METADATA_READY',
                            start_utc=utc_text(ready.timestamp),
                            deadline_utc=utc_text(deadline),
                            windows_receiver_pid=ready.pid, owner_verified=0,
                        )
                    elif ready is None:
                        raise ValueError('event_before_ready')
                    emit(
                        'METADATA', utc=utc_text(record.timestamp),
                        kind=record.kind, op=record.op, pid=record.pid,
                        id=record.icon_id, nif_info=record.info,
                        body_nonempty=record.body, title_nonempty=record.title,
                    )
                    if record.kind == 'EXPIRED':
                        expired = True
                        break
                if len(buffer) > 512:
                    raise ValueError('unterminated_record_limit')
            if expired:
                break
            if not launcher_exit_reported and launcher.poll() is not None:
                emit('LAUNCHER_EXIT', returncode=launcher.returncode,
                     app_state_unknown=1)
                launcher_exit_reported = True
                if launcher.returncode and ready is None:
                    break
            time.sleep(.1)
        if ready is None:
            status = 1
        emit(
            'HOST_OBSERVATION_ENDED', ready_seen=int(ready is not None),
            component_expiry_observed=int(expired), runtime_shutdown_pending=1,
        )
        if ready is None and launcher_exit_reported and launcher.returncode:
            restore('launcher_failure')
        else:
            restore('component_expired' if expired else 'host_deadline')
    except StopRequested as stop_request:
        if stop_request.args:
            report_cleanup('STOP_REQUESTED', signal=stop_request.args[0])
        report_cleanup(
            'HOST_OBSERVATION_STOPPED', runtime_shutdown_pending=1,
            component_stops_only_at_own_deadline_or_normal_exit=1,
        )
        if ready is None:
            status = 1
    except Exception as error:
        report_cleanup('SUPERVISOR_ERROR', error_type=type(error).__name__,
                       runtime_shutdown_pending=1)
        status = 1
    finally:
        # Do not let another normal stop signal interrupt the bounded rollback.
        for sig in old_handlers:
            signal.signal(sig, signal.SIG_IGN)
        try:
            restore('finally')
        except Exception as error:
            report_cleanup('RESTORE_DISK_FAILED',
                           error_type=type(error).__name__,
                           runtime_shutdown_pending=1)
            status = 2
        if fd is not None:
            os.close(fd)
        for sig, handler in old_handlers.items():
            signal.signal(sig, handler)
    return status

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', required=True, type=Path)
    parser.add_argument('--launcher', required=True, type=Path)
    parser.add_argument('--log', required=True, type=Path)
    parser.add_argument('--windows-log', '--log-windows', required=True)
    parser.add_argument('--apply-command-json')
    parser.add_argument('--restore-command', nargs=argparse.REMAINDER,
                        required=True)
    args = parser.parse_args()
    args.apply_command = None
    if args.apply_command_json is not None:
        try:
            command = json.loads(args.apply_command_json)
        except ValueError:
            parser.error('--apply-command-json must be a JSON argv array')
        if (
            not isinstance(command, list) or not command
            or any(not isinstance(item, str) or '\0' in item
                   for item in command)
            or not command[0]
        ):
            parser.error('--apply-command-json must be a nonempty argv array')
        args.apply_command = command
    args.prefix = args.prefix.expanduser().resolve()
    args.launcher = args.launcher.expanduser().resolve()
    args.log = args.log.expanduser().absolute()
    if args.restore_command[:1] == ['--']:
        args.restore_command = args.restore_command[1:]
    if not args.restore_command or not args.restore_command[0]:
        parser.error('--restore-command requires an executable')
    raise SystemExit(supervise(args))

if __name__ == '__main__':
    main()
