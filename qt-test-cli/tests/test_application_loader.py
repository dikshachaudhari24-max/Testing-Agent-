"""Unit tests for safe application validation, launching, monitoring, and termination."""

from __future__ import annotations

from io import BytesIO
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from application_analyzer.application_loader import (
    ApplicationLoader,
    BinaryFormat,
    detect_binary_format,
)
from application_analyzer.errors import (
    ApplicationLaunchError,
    ApplicationTimeoutError,
    ApplicationValidationError,
    UnsupportedPlatformError,
)
from application_analyzer.platform_detector import OSType, PlatformDetector, PlatformInfo


def _make_pe_bytes() -> bytes:
    """Create minimal valid DOS MZ + PE header bytes for validation tests."""
    header = bytearray(68)
    header[0:2] = b"MZ"
    struct.pack_into("<I", header, 0x3C, 64)
    header[64:68] = b"PE\x00\x00"
    return bytes(header)


def _make_elf_bytes(*, appimage_type2: bool = False) -> bytes:
    """Create minimal ELF (or AppImage Type 2) header bytes for validation tests."""
    header = bytearray(64)
    header[0:4] = b"\x7fELF"
    if appimage_type2:
        header[8:11] = b"AI\x02"
    return bytes(header)


def _windows_platform() -> PlatformInfo:
    return PlatformInfo(
        os_family=OSType.WINDOWS,
        os_name="Windows",
        os_version="11",
        distribution=None,
        distribution_version=None,
        architecture="x86_64",
        python_version="3.13.0",
    )


def _ubuntu_platform() -> PlatformInfo:
    return PlatformInfo(
        os_family=OSType.LINUX,
        os_name="Ubuntu",
        os_version="6.8.0",
        distribution="Ubuntu",
        distribution_version="24.04",
        architecture="x86_64",
        python_version="3.13.0",
    )


class _FakePopen:
    """Controllable stand-in for subprocess.Popen in unit tests."""

    def __init__(
        self,
        *,
        pid: int = 4242,
        initial_returncode: int | None = None,
        stderr_data: bytes = b"",
        hang_on_terminate: bool = False,
        hang_on_kill: bool = False,
    ) -> None:
        self.pid = pid
        self.returncode = initial_returncode
        self.stdout = BytesIO(b"")
        self.stderr = BytesIO(stderr_data)
        self._hang_on_terminate = hang_on_terminate
        self._hang_on_kill = hang_on_kill
        self.terminate_called = False
        self.kill_called = False

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.terminate_called = True
        if not self._hang_on_terminate:
            self.returncode = 0

    def kill(self) -> None:
        self.kill_called = True
        if not self._hang_on_kill:
            self.returncode = -9

    def wait(self, timeout: float | None = None) -> int:
        if self.returncode is None:
            raise subprocess.TimeoutExpired(cmd=["fake"], timeout=timeout or 0.1)
        return self.returncode


class ApplicationLoaderTests(unittest.TestCase):
    def test_detect_binary_format_classifies_headers(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            pe_file = root / "sample.exe"
            elf_file = root / "sample_app"
            appimage_magic = root / "sample_no_ext"
            appimage_ext = root / "sample.AppImage"
            plain_file = root / "notes.txt"

            pe_file.write_bytes(_make_pe_bytes())
            elf_file.write_bytes(_make_elf_bytes())
            appimage_magic.write_bytes(_make_elf_bytes(appimage_type2=True))
            appimage_ext.write_bytes(_make_elf_bytes())
            plain_file.write_text("not an executable", encoding="utf-8")

            self.assertEqual(detect_binary_format(pe_file), BinaryFormat.WINDOWS_PE)
            self.assertEqual(detect_binary_format(elf_file), BinaryFormat.LINUX_ELF)
            self.assertEqual(
                detect_binary_format(appimage_magic), BinaryFormat.LINUX_APPIMAGE
            )
            self.assertEqual(
                detect_binary_format(appimage_ext), BinaryFormat.LINUX_APPIMAGE
            )
            self.assertEqual(detect_binary_format(plain_file), BinaryFormat.UNKNOWN)

    def test_validate_windows_pe_executable_and_rejects_invalid_inputs(self) -> None:
        loader = ApplicationLoader(
            platform_info=_windows_platform(),
            access_fn=lambda _p, _m: True,
        )

        with TemporaryDirectory() as directory:
            root = Path(directory)
            exe_path = root / "TargetApp.exe"
            exe_path.write_bytes(_make_pe_bytes())

            validated = loader.validate_application(f'"{exe_path}"')
            self.assertEqual(validated.path, exe_path.resolve())
            self.assertEqual(validated.name, "TargetApp")
            self.assertEqual(validated.binary_format, BinaryFormat.WINDOWS_PE)

            # Reject PE DLL (not .exe)
            dll_path = root / "Qt6Core.dll"
            dll_path.write_bytes(_make_pe_bytes())
            with self.assertRaisesRegex(ApplicationValidationError, "Unsupported Windows"):
                loader.validate_application(dll_path)

            # Reject ELF binary on Windows
            elf_path = root / "linux_app.exe"
            elf_path.write_bytes(_make_elf_bytes())
            with self.assertRaisesRegex(ApplicationValidationError, "Unsupported Windows"):
                loader.validate_application(elf_path)

            # Reject directory, missing file, empty path, null bytes
            with self.assertRaisesRegex(ApplicationValidationError, "not a regular file"):
                loader.validate_application(root)
            with self.assertRaisesRegex(ApplicationValidationError, "does not exist"):
                loader.validate_application(root / "missing.exe")
            with self.assertRaisesRegex(ApplicationValidationError, "cannot be empty"):
                loader.validate_application("   ")
            with self.assertRaisesRegex(ApplicationValidationError, "null byte"):
                loader.validate_application("bad\x00path.exe")

    def test_validate_linux_elf_and_appimage_and_permissions(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            elf_path = root / "qt_app"
            appimage_path = root / "qt_app.AppImage"
            exe_path = root / "win_app.exe"

            elf_path.write_bytes(_make_elf_bytes())
            appimage_path.write_bytes(_make_elf_bytes(appimage_type2=True))
            exe_path.write_bytes(_make_pe_bytes())

            # Executable permission granted
            loader = ApplicationLoader(
                platform_info=_ubuntu_platform(),
                access_fn=lambda _p, _m: True,
            )
            self.assertEqual(
                loader.validate_application(elf_path).binary_format,
                BinaryFormat.LINUX_ELF,
            )
            self.assertEqual(
                loader.validate_application(appimage_path).binary_format,
                BinaryFormat.LINUX_APPIMAGE,
            )
            with self.assertRaisesRegex(ApplicationValidationError, "Unsupported Linux"):
                loader.validate_application(exe_path)

            # Missing execute permission on Linux
            non_exec_loader = ApplicationLoader(
                platform_info=_ubuntu_platform(),
                access_fn=lambda _p, mode: mode != os.X_OK,
            )
            with self.assertRaisesRegex(ApplicationValidationError, "chmod \\+x"):
                non_exec_loader.validate_application(elf_path)

    def test_validate_rejects_unsupported_platform(self) -> None:
        unknown_platform = PlatformInfo(
            os_family=OSType.UNKNOWN,
            os_name="Plan9",
            os_version="1.0",
            distribution=None,
            distribution_version=None,
            architecture="unknown",
            python_version="3.13.0",
        )
        loader = ApplicationLoader(platform_info=unknown_platform)
        with self.assertRaises(UnsupportedPlatformError):
            loader.validate_application("anything")

    def test_launch_uses_shell_false_and_sets_linux_accessibility_env(self) -> None:
        captured_calls: list[dict[str, object]] = []
        fake_popen = _FakePopen(pid=9876)

        def fake_factory(cmd: list[str], **kwargs: object) -> _FakePopen:
            captured_calls.append({"cmd": cmd, **kwargs})
            return fake_popen

        with TemporaryDirectory() as directory:
            app_path = Path(directory) / "my_qt_app"
            app_path.write_bytes(_make_elf_bytes())

            loader = ApplicationLoader(
                platform_info=_ubuntu_platform(),
                access_fn=lambda _p, _m: True,
                popen_factory=fake_factory,  # type: ignore[arg-type]
                env_provider=lambda: {"DISPLAY": ":0"},
            )
            launched = loader.launch(
                app_path,
                args=["--mode", "demo"],
                stability_window_seconds=0.0,
            )

            self.assertEqual(launched.pid, 9876)
            self.assertTrue(launched.is_running())
            self.assertEqual(len(captured_calls), 1)
            call = captured_calls[0]
            self.assertEqual(call["shell"], False)
            self.assertEqual(call["cmd"], [str(app_path.resolve()), "--mode", "demo"])
            env = call["env"]
            assert isinstance(env, dict)
            self.assertEqual(env["QT_LINUX_ACCESSIBILITY_ALWAYS_ON"], "1")
            self.assertEqual(env["ACCESSIBILITY_ENABLED"], "1")

            info = loader.terminate(launched)
            self.assertFalse(info.is_running)
            self.assertEqual(info.status, "terminated")
            self.assertTrue(fake_popen.terminate_called)
            self.assertFalse(fake_popen.kill_called)

    def test_launch_detects_immediate_crash_with_stderr(self) -> None:
        crashed_popen = _FakePopen(
            pid=5555,
            initial_returncode=1,
            stderr_data=b"Failed to load Qt platform plugin",
        )

        with TemporaryDirectory() as directory:
            app_path = Path(directory) / "BrokenApp.exe"
            app_path.write_bytes(_make_pe_bytes())

            loader = ApplicationLoader(
                platform_info=_windows_platform(),
                access_fn=lambda _p, _m: True,
                popen_factory=lambda _cmd, **_kw: crashed_popen,  # type: ignore[arg-type]
            )
            with self.assertRaisesRegex(
                ApplicationLaunchError,
                "exit code 1.*Failed to load Qt platform plugin",
            ):
                loader.launch(app_path, stability_window_seconds=0.05)

    def test_terminate_escalates_to_kill_and_raises_on_unresponsive_timeout(self) -> None:
        with TemporaryDirectory() as directory:
            app_path = Path(directory) / "StubbornApp.exe"
            app_path.write_bytes(_make_pe_bytes())

            # Escalation to kill succeeds
            stubborn = _FakePopen(pid=6001, hang_on_terminate=True, hang_on_kill=False)
            loader = ApplicationLoader(
                platform_info=_windows_platform(),
                access_fn=lambda _p, _m: True,
                popen_factory=lambda _cmd, **_kw: stubborn,  # type: ignore[arg-type]
            )
            launched = loader.launch(app_path, stability_window_seconds=0.0)
            info = launched.terminate(timeout_seconds=0.05)
            self.assertTrue(stubborn.terminate_called)
            self.assertTrue(stubborn.kill_called)
            self.assertFalse(info.is_running)

            # Even kill times out
            unkillable = _FakePopen(pid=6002, hang_on_terminate=True, hang_on_kill=True)
            loader2 = ApplicationLoader(
                platform_info=_windows_platform(),
                access_fn=lambda _p, _m: True,
                popen_factory=lambda _cmd, **_kw: unkillable,  # type: ignore[arg-type]
            )
            launched2 = loader2.launch(app_path, stability_window_seconds=0.0)
            with self.assertRaises(ApplicationTimeoutError):
                launched2.terminate(timeout_seconds=0.05)

    def test_real_process_launch_monitor_and_graceful_termination(self) -> None:
        """End-to-end process lifecycle test using the current Python executable."""
        platform_info = PlatformDetector().detect()
        if platform_info.os_family not in (OSType.WINDOWS, OSType.LINUX):
            self.skipTest("Host platform is neither Windows nor Linux")

        loader = ApplicationLoader(platform_info=platform_info, shutdown_timeout=5.0)
        with loader.launch(
            sys.executable,
            args=["-c", "import time; time.sleep(30)"],
            stability_window_seconds=0.1,
        ) as launched:
            self.assertGreater(launched.pid, 0)
            self.assertTrue(launched.is_running())
            running_info = launched.get_process_info()
            self.assertTrue(running_info.is_running)
            self.assertEqual(running_info.status, "running")
            self.assertEqual(running_info.pid, launched.pid)

        # Exiting context manager must have terminated the process cleanly
        self.assertFalse(launched.is_running())
        final_info = launched.get_process_info()
        self.assertEqual(final_info.status, "terminated")


if __name__ == "__main__":
    unittest.main()
