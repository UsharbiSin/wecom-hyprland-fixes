"""Pure mock tests: no Wine application or external callback is started."""
from contextlib import redirect_stdout
from datetime import datetime, timedelta
import importlib.util
from io import StringIO
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'notification_supervisor', ROOT / 'tools/notification_supervisor.py',
)
module = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = module
SPEC.loader.exec_module(module)


class SupervisorTests(TestCase):
    def record(self, when, kind, op=0, pid=0, info=-1, body=-1, title=-1):
        return (
            f'{module.utc_text(when)} {kind} op={op} pid={pid} id=0 '
            f'nif_info={info} body_nonempty={body} title_nonempty={title}\n'
        )

    def test_parser_accepts_fixed_booleans_only(self):
        line = self.record(datetime.now(module.UTC), 'ARRIVED', 1, 42, 1, 1, 0)
        self.assertEqual(module.parse_metadata(line.strip()).body, 1)
        bad_lines = [
            line.strip() + ' message=private fixture',
            line.replace('body_nonempty=1', 'body_nonempty=9').strip(),
        ]
        for bad in bad_lines:
            with self.assertRaises(ValueError):
                module.parse_metadata(bad)

    def test_log_preflight(self):
        with TemporaryDirectory() as temp:
            log = Path(temp) / 'metadata.log'
            log.touch(mode=0o600)
            fd = module.open_private_empty_log(log)
            os.close(fd)
            log.chmod(0o644)
            with self.assertRaises(ValueError):
                module.open_private_empty_log(log)
            log.chmod(0o600)
            log.write_text('previous record')
            with self.assertRaises(ValueError):
                module.open_private_empty_log(log)
            link = Path(temp) / 'link'
            link.symlink_to(log)
            with self.assertRaises(OSError):
                module.open_private_empty_log(link)

    def fixture(self, temp, callback_rc=0, invalid=False, expire=True,
                clock=None, stop_early=False, apply_rc=None,
                launch_failure=False, apply_delay=0, no_ready=False,
                launcher_rc=None, preflight_failure=False):
        root = Path(temp)
        log = root / 'metadata.log'
        log.touch(mode=0o600)
        launcher = root / 'launcher'
        if not preflight_failure:
            launcher.touch()
        args = SimpleNamespace(
            prefix=root, launcher=launcher, log=log,
            windows_log='Z:\\fixture\\metadata.log',
            restore_command=['restore-fixture'],
            apply_command=['apply-fixture'] if apply_rc is not None else None,
        )
        sequence = []

        def fake_launch(*_args, **_kwargs):
            sequence.append('launch')
            if launch_failure:
                raise OSError('launch_fixture_failed')
            when = datetime.now(module.UTC)
            if no_ready:
                data = ''
            elif invalid:
                data = 'SENSITIVE_FIXTURE_MUST_NOT_PRINT\n'
            else:
                data = self.record(when, 'READY', 300, 42)
                if expire:
                    data += self.record(
                        when + timedelta(seconds=300), 'EXPIRED',
                    )
            log.write_text(data)
            return SimpleNamespace(
                pid=1234, returncode=launcher_rc, poll=lambda: launcher_rc,
            )

        def fake_run(command, **_kwargs):
            sequence.append(command[0])
            if command == ['apply-fixture']:
                if clock is not None:
                    clock[0] += apply_delay
                return SimpleNamespace(returncode=apply_rc)
            self.assertEqual(command, ['restore-fixture'])
            return SimpleNamespace(returncode=callback_rc)

        output = StringIO()

        def sleep(seconds):
            if stop_early:
                raise module.StopRequested()
            clock[0] += seconds

        monotonic = (
            (lambda: clock[0]) if clock is not None else module.time.monotonic
        )
        sleeper = (
            sleep if clock is not None or stop_early else module.time.sleep
        )
        with (
            patch.object(module.subprocess, 'Popen',
                         side_effect=fake_launch) as launch,
            patch.object(module.subprocess, 'run',
                         side_effect=fake_run) as callbacks,
            redirect_stdout(output),
            patch.object(module.time, 'monotonic', side_effect=monotonic),
            patch.object(module.time, 'sleep', side_effect=sleeper),
        ):
            result = module.supervise(args)
        return result, output.getvalue(), launch, callbacks, sequence

    def test_fifo_does_not_block_preflight(self):
        with TemporaryDirectory() as temp:
            fifo = Path(temp) / 'events'
            os.mkfifo(fifo, 0o600)
            real_open = os.open

            def check_flags(path, flags):
                # A regression should fail the test, not hang the whole suite.
                self.assertTrue(flags & os.O_NONBLOCK)
                return real_open(path, flags)

            with patch.object(module.os, 'open', side_effect=check_flags):
                with self.assertRaisesRegex(ValueError, 'regular'):
                    module.open_private_empty_log(fifo)

    def test_preflight_failure_before_managed_apply_runs_no_callback(self):
        with TemporaryDirectory() as temp:
            rc, _, launch, callbacks, _ = self.fixture(
                temp, apply_rc=0, preflight_failure=True,
            )
        self.assertEqual(rc, 1)
        launch.assert_not_called()
        callbacks.assert_not_called()

    def test_no_ready_before_deadline_is_incomplete(self):
        clock = [0.0]
        with TemporaryDirectory() as temp:
            rc, out, _, callbacks, _ = self.fixture(
                temp, no_ready=True, clock=clock, launcher_rc=0,
            )
        self.assertEqual(rc, 1)
        self.assertIn('ready_seen=0', out)
        self.assertEqual(callbacks.call_count, 1)
        self.assertLess(clock[0], 331)

    def test_failed_launch_without_ready_rolls_back_promptly(self):
        clock = [0.0]
        with TemporaryDirectory() as temp:
            rc, out, _, _, sequence = self.fixture(
                temp, no_ready=True, clock=clock, launcher_rc=1, apply_rc=0,
            )
        self.assertEqual(rc, 1)
        self.assertIn('LAUNCHER_EXIT returncode=1', out)
        self.assertLess(clock[0], 1)
        self.assertEqual(
            sequence, ['apply-fixture', 'launch', 'restore-fixture'],
        )

    def test_stalled_output_pipe_is_detected_before_printing(self):
        reader, writer = os.pipe()
        self.addCleanup(os.close, reader)
        with os.fdopen(writer, 'w') as stream:
            os.set_blocking(writer, False)
            with self.assertRaises(BlockingIOError):
                while True:
                    os.write(writer, b'x' * 4096)
            with redirect_stdout(stream), patch('builtins.print') as write:
                with self.assertRaisesRegex(BlockingIOError, 'stalled'):
                    module.emit('METADATA')
                write.assert_not_called()

    def test_broken_output_after_apply_still_restores(self):
        def broken(event, **_fields):
            if event != 'APPLY_DISK_BEGIN':
                raise BrokenPipeError()

        for restore_rc in (0, 1):
            with (
                self.subTest(restore_rc=restore_rc),
                TemporaryDirectory() as temp,
                patch.object(module, 'emit', side_effect=broken),
            ):
                rc, _, launch, _, sequence = self.fixture(
                    temp, apply_rc=0, callback_rc=restore_rc,
                )
                self.assertEqual(rc, 2 if restore_rc else 1)
                launch.assert_not_called()
                self.assertEqual(sequence, ['apply-fixture', 'restore-fixture'])

    def test_supervision_keeps_stdio_private_and_restores(self):
        with TemporaryDirectory() as temp:
            result, out, launch, callbacks, _ = self.fixture(temp)
        self.assertEqual(result, 0)
        self.assertIn('METADATA_READY', out)
        self.assertIn('owner_verified=0', out)
        self.assertIn('component_expiry_observed=1', out)
        self.assertEqual(callbacks.call_count, 1)
        kwargs = launch.call_args.kwargs
        self.assertEqual(kwargs['env']['WECOM_BALLOON_DIAG_MODE'], 'wecom')
        self.assertEqual(kwargs['stdout'], module.subprocess.DEVNULL)
        self.assertEqual(kwargs['stderr'], module.subprocess.DEVNULL)

    def test_restore_failure_never_returns_success(self):
        with TemporaryDirectory() as temp:
            result, out, _, callbacks, _ = self.fixture(temp, callback_rc=1)
        self.assertEqual(result, 2)
        self.assertIn('RESTORE_DISK_FAILED', out)
        self.assertEqual(callbacks.call_count, 2)  # Idempotent finally retry.

    def test_unexpected_log_data_is_not_reprinted(self):
        with TemporaryDirectory() as temp:
            result, out, _, callbacks, _ = self.fixture(temp, invalid=True)
        self.assertEqual(result, 1)
        self.assertNotIn('SENSITIVE_FIXTURE', out)
        self.assertEqual(callbacks.call_count, 1)

    def test_host_deadline_and_short_expiry_grace(self):
        clock = [0.0]
        with TemporaryDirectory() as temp:
            result, out, _, callbacks, _ = self.fixture(
                temp, expire=False, clock=clock,
            )
        self.assertEqual(result, 0)
        self.assertIn('reason=ready_plus_300_seconds', out)
        self.assertIn('component_expiry_observed=0', out)
        self.assertGreaterEqual(clock[0], 300)
        self.assertLess(clock[0], 303)
        self.assertEqual(callbacks.call_count, 1)

    def test_early_stop_does_not_claim_component_termination(self):
        with TemporaryDirectory() as temp:
            result, out, _, callbacks, _ = self.fixture(
                temp, expire=False, stop_early=True,
            )
        self.assertEqual(result, 0)
        self.assertIn(
            'component_stops_only_at_own_deadline_or_normal_exit=1', out,
        )
        self.assertEqual(callbacks.call_count, 1)

    def test_apply_runs_before_launch_inside_supervised_scope(self):
        with TemporaryDirectory() as temp:
            result, out, _, callbacks, sequence = self.fixture(temp, apply_rc=0)
        self.assertEqual(result, 0)
        self.assertIn('APPLY_DISK_RESULT returncode=0', out)
        self.assertEqual(
            sequence, ['apply-fixture', 'launch', 'restore-fixture'],
        )
        self.assertEqual(callbacks.call_args_list[0].kwargs['timeout'], 15)
        self.assertFalse(callbacks.call_args_list[0].kwargs.get('shell', False))

    def test_apply_failure_restores_without_starting_launcher(self):
        with TemporaryDirectory() as temp:
            result, out, launch, _, sequence = self.fixture(temp, apply_rc=1)
        self.assertEqual(result, 1)
        self.assertIn('APPLY_DISK_RESULT returncode=1', out)
        launch.assert_not_called()
        self.assertEqual(sequence, ['apply-fixture', 'restore-fixture'])

    def test_launcher_failure_after_apply_restores(self):
        with TemporaryDirectory() as temp:
            result, out, _, _, sequence = self.fixture(
                temp, apply_rc=0, launch_failure=True,
            )
        self.assertEqual(result, 1)
        self.assertIn('SUPERVISOR_ERROR error_type=OSError', out)
        self.assertEqual(
            sequence, ['apply-fixture', 'launch', 'restore-fixture'],
        )


if __name__ == '__main__':
    main()
