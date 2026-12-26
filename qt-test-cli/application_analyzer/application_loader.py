"""Safe application validation, launching, monitoring, and graceful termination."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
import logging
import os
from pathlib import Path
import struct
import subprocess
import time
from typing import Any

from application_analyzer.errors import (
    ApplicationLaunchError,
    ApplicationProcessError,
    ApplicationTimeoutError,
    ApplicationValidationError,
    UnsupportedPlatformError,
)
from application_analyzer.platform_detector import (
    OSType,
    PlatformDetector,
    PlatformInfo,
)

try:
    import psutil
except ImportError:  # pragma: no cover - optional runtime enhancement
    psutil = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

_ELF_MAGIC = b"\x7fELF"
_MZ_MAGIC = b"MZ"
_PE_SIGNATURE = b"PE\x00\x00"
_APPIMAGE_TYPE1_MAGIC = b"AI\x01"
_APPIMAGE_TYPE2_MAGIC = b"AI\x02"
_MAX_STDERR_PREVIEW_BYTES = 1024


class BinaryFormat(str, Enum):
    """Detected executable binary formats."""

    WINDOWS_PE = "windows_pe"
    LINUX_ELF = "linux_elf"
    LINUX_APPIMAGE = "linux_appimage"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class ValidatedApplication:
    """Metadata produced after validating a target executable path."""

    path: Path
    name: str
    binary_format: BinaryFormat
    file_size_bytes: int
    is_executable: bool


@dataclass(frozen=True)
class ProcessInfo:
    """Point-in-time snapshot of a launched application process."""

    pid: int
    executable_path: Path
    command: tuple[str, ...]
    working_directory: Path
    started_at: float
    is_running: bool
    exit_code: int | None
    status: str
    memory_rss_bytes: int | None = None
    child_pids: tuple[int, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "pid": self.pid,
            "executable_path": str(self.executable_path),
            "command": list(self.command),
            "working_directory": str(self.working_directory),
            "started_at": self.started_at,
            "is_running": self.is_running,
            "exit_code": self.exit_code,
            "status": self.status,
            "memory_rss_bytes": self.memory_rss_bytes,
            "child_pids": list(self.child_pids),
        }


def clean_application_path(raw_path: str | Path) -> str:
    """Strip surrounding whitespace and matching quotes from a user-supplied path."""
    text = str(raw_path).strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in {"'", '"'}:
        text = text[1:-1].strip()
    return text


def detect_binary_format(path: Path) -> BinaryFormat:
    """Inspect binary magic bytes to classify Windows PE, Linux ELF, or AppImage files."""
    try:
        with path.open("rb") as stream:
            header = stream.read(64)
            if len(header) < 4:
                return BinaryFormat.UNKNOWN

            if header.startswith(_ELF_MAGIC):
                if len(header) >= 11 and header[8:11] in (
                    _APPIMAGE_TYPE1_MAGIC,
                    _APPIMAGE_TYPE2_MAGIC,
                ):
                    return BinaryFormat.LINUX_APPIMAGE
                if path.suffix.lower() == ".appimage":
                    return BinaryFormat.LINUX_APPIMAGE
                return BinaryFormat.LINUX_ELF

            if header.startswith(_MZ_MAGIC):
                if len(header) >= 64:
                    (pe_offset,) = struct.unpack_from("<I", header, 0x3C)
                    if pe_offset <= 16 * 1024 * 1024:
                        stream.seek(pe_offset)
                        if stream.read(4) == _PE_SIGNATURE:
                            return BinaryFormat.WINDOWS_PE
                return BinaryFormat.UNKNOWN
    except OSError as error:
        raise ApplicationValidationError(
            f"Could not read executable header for {path}: {error}"
        ) from error

    return BinaryFormat.UNKNOWN


class LaunchedProcess:
    """Lifecycle wrapper around a launched desktop application process."""

    def __init__(
        self,
        *,
        popen: subprocess.Popen[bytes],
        validated: ValidatedApplication,
        command: Sequence[str],
        working_directory: Path,
        started_at: float,
        default_shutdown_timeout: float = 5.0,
    ) -> None:
        self._popen = popen
        self._validated = validated
        self._command = tuple(command)
        self._working_directory = working_directory
        self._started_at = started_at
        self._default_shutdown_timeout = default_shutdown_timeout
        self._terminated_by_loader = False

    @property
    def pid(self) -> int:
        return self._popen.pid

    @property
    def executable_path(self) -> Path:
        return self._validated.path

    @property
    def application_name(self) -> str:
        return self._validated.name

    @property
    def binary_format(self) -> BinaryFormat:
        return self._validated.binary_format

    def poll_exit_code(self) -> int | None:
        """Return the process exit code if exited, or None if still running."""
        return self._popen.poll()

    def is_running(self) -> bool:
        """Return True while the launched process is still alive."""
        return self._popen.poll() is None

    def read_stderr_preview(self, max_bytes: int = _MAX_STDERR_PREVIEW_BYTES) -> str:
        """Read a bounded stderr snippet after the process has exited."""
        if self.is_running() or self._popen.stderr is None:
            return ""
        try:
            raw = self._popen.stderr.read(max_bytes)
        except (OSError, ValueError):
            return ""
        if not raw:
            return ""
        return raw.decode("utf-8", errors="replace").strip()

    def get_process_info(self) -> ProcessInfo:
        """Capture current PID, liveness, memory usage, and child PIDs."""
        exit_code = self._popen.poll()
        running = exit_code is None
        memory_rss_bytes: int | None = None
        child_pids: tuple[int, ...] = ()

        if running and psutil is not None:
            try:
                proc = psutil.Process(self._popen.pid)
                memory_rss_bytes = int(proc.memory_info().rss)
                child_pids = tuple(child.pid for child in proc.children(recursive=True))
            except Exception:  # psutil.Error or OS-specific race if process just exited
                exit_code = self._popen.poll()
                running = exit_code is None

        if running:
            status = "running"
        elif self._terminated_by_loader:
            status = "terminated"
        elif exit_code == 0:
            status = "exited"
        else:
            status = "crashed"

        return ProcessInfo(
            pid=self._popen.pid,
            executable_path=self._validated.path,
            command=self._command,
            working_directory=self._working_directory,
            started_at=self._started_at,
            is_running=running,
            exit_code=exit_code,
            status=status,
            memory_rss_bytes=memory_rss_bytes,
            child_pids=child_pids,
        )

    def verify_started(
        self,
        *,
        stability_window_seconds: float = 0.25,
        poll_interval_seconds: float = 0.05,
    ) -> ProcessInfo:
        """Monitor the newly launched process briefly to detect immediate startup failures."""
        if stability_window_seconds < 0:
            raise ValueError("stability_window_seconds must be non-negative.")

        deadline = time.monotonic() + stability_window_seconds
        while True:
            exit_code = self._popen.poll()
            if exit_code is not None:
                stderr_preview = self.read_stderr_preview()
                self._close_pipes()
                detail = f" Stderr: {stderr_preview}" if stderr_preview else ""
                raise ApplicationLaunchError(
                    f"Application '{self._validated.name}' exited immediately after launch "
                    f"with exit code {exit_code}.{detail}"
                )
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(poll_interval_seconds, remaining))

        return self.get_process_info()

    def terminate(self, timeout_seconds: float | None = None) -> ProcessInfo:
        """Gracefully terminate the process (and children), escalating to kill on timeout."""
        timeout = (
            self._default_shutdown_timeout
            if timeout_seconds is None
            else timeout_seconds
        )
        if timeout <= 0:
            raise ValueError("timeout_seconds must be positive.")

        if self.is_running():
            self._terminated_by_loader = True
            logger.info(
                "Terminating application '%s' (PID %s)", self._validated.name, self.pid
            )
            self._terminate_children_gracefully()
            try:
                self._popen.terminate()
            except OSError as error:
                if self.is_running():
                    raise ApplicationProcessError(
                        f"Failed to send terminate signal to PID {self.pid}: {error}"
                    ) from error

            try:
                self._popen.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                logger.warning(
                    "Application '%s' (PID %s) did not exit within %.1fs; forcing kill.",
                    self._validated.name,
                    self.pid,
                    timeout,
                )
                self._kill_children()
                try:
                    self._popen.kill()
                except OSError as error:
                    if self.is_running():
                        raise ApplicationProcessError(
                            f"Failed to force-kill PID {self.pid}: {error}"
                        ) from error
                try:
                    self._popen.wait(timeout=timeout)
                except subprocess.TimeoutExpired as error:
                    raise ApplicationTimeoutError(
                        f"Application '{self._validated.name}' (PID {self.pid}) could not be "
                        f"terminated within {timeout:.1f}s even after kill."
                    ) from error

        self._close_pipes()
        return self.get_process_info()

    def _terminate_children_gracefully(self) -> None:
        if psutil is None:
            return
        try:
            proc = psutil.Process(self._popen.pid)
            for child in proc.children(recursive=True):
                try:
                    child.terminate()
                except Exception:
                    continue
        except Exception:
            return

    def _kill_children(self) -> None:
        if psutil is None:
            return
        try:
            proc = psutil.Process(self._popen.pid)
            for child in proc.children(recursive=True):
                try:
                    child.kill()
                except Exception:
                    continue
        except Exception:
            return

    def _close_pipes(self) -> None:
        for pipe in (self._popen.stdout, self._popen.stderr):
            if pipe is not None:
                try:
                    pipe.close()
                except OSError:
                    pass

    def __enter__(self) -> LaunchedProcess:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        try:
            self.terminate()
        except ApplicationAnalyzerError as error:
            logger.warning("Cleanup termination warning for PID %s: %s", self.pid, error)


class ApplicationLoader:
    """Validates, launches, monitors, and terminates target desktop applications safely."""

    def __init__(
        self,
        *,
        platform_info: PlatformInfo | None = None,
        startup_timeout: float = 10.0,
        shutdown_timeout: float = 5.0,
        access_fn: Callable[[Path, int], bool] = os.access,
        popen_factory: Callable[..., subprocess.Popen[bytes]] = subprocess.Popen,
        env_provider: Callable[[], Mapping[str, str]] | None = None,
    ) -> None:
        if startup_timeout <= 0:
            raise ValueError("startup_timeout must be positive.")
        if shutdown_timeout <= 0:
            raise ValueError("shutdown_timeout must be positive.")

        self._platform_info = platform_info or PlatformDetector().detect()
        self._startup_timeout = startup_timeout
        self._shutdown_timeout = shutdown_timeout
        self._access_fn = access_fn
        self._popen_factory = popen_factory
        self._env_provider = env_provider or (lambda: dict(os.environ))

    @property
    def platform_info(self) -> PlatformInfo:
        return self._platform_info

    def validate_application(
        self, application_path: str | Path
    ) -> ValidatedApplication:
        """Validate path existence, permissions, and OS-compatible executable format."""
        if self._platform_info.os_family == OSType.UNKNOWN:
            raise UnsupportedPlatformError(
                f"Unsupported host platform: {self._platform_info.os_name}. "
                "Supported platforms are Windows, Linux, and Ubuntu."
            )

        cleaned = clean_application_path(application_path)
        if not cleaned:
            raise ApplicationValidationError("Application path cannot be empty.")
        if "\x00" in cleaned:
            raise ApplicationValidationError(
                "Application path contains invalid null byte characters."
            )

        path = Path(cleaned).expanduser()
        if not path.exists():
            raise ApplicationValidationError(f"Application file does not exist: {path}")
        if not path.is_file():
            raise ApplicationValidationError(
                f"Application path is not a regular file: {path}"
            )

        resolved = path.resolve()
        if not self._access_fn(resolved, os.R_OK):
            raise ApplicationValidationError(
                f"Permission denied: cannot read application file {resolved}"
            )

        binary_format = detect_binary_format(resolved)
        is_executable = bool(self._access_fn(resolved, os.X_OK))

        if self._platform_info.is_windows:
            if resolved.suffix.lower() != ".exe" or binary_format != BinaryFormat.WINDOWS_PE:
                raise ApplicationValidationError(
                    f"Unsupported Windows executable format for '{resolved.name}' "
                    f"(detected={binary_format.value}). Expected a valid Windows PE .exe file."
                )
        elif self._platform_info.is_linux:
            if binary_format not in (
                BinaryFormat.LINUX_ELF,
                BinaryFormat.LINUX_APPIMAGE,
            ):
                raise ApplicationValidationError(
                    f"Unsupported Linux executable format for '{resolved.name}' "
                    f"(detected={binary_format.value}). Expected an ELF binary or AppImage."
                )
            if not is_executable:
                raise ApplicationValidationError(
                    f"Permission denied: Linux application is not executable ({resolved}). "
                    f"Grant execute permission with: chmod +x \"{resolved}\""
                )

        try:
            file_size = resolved.stat().st_size
        except OSError as error:
            raise ApplicationValidationError(
                f"Could not inspect file metadata for {resolved}: {error}"
            ) from error

        return ValidatedApplication(
            path=resolved,
            name=resolved.stem,
            binary_format=binary_format,
            file_size_bytes=file_size,
            is_executable=is_executable,
        )

    def build_launch_command(
        self,
        validated: ValidatedApplication,
        args: Sequence[str] | None = None,
    ) -> list[str]:
        """Build a safe argv list without shell interpolation."""
        command = [str(validated.path)]
        if args:
            for arg in args:
                if not isinstance(arg, str):
                    raise ApplicationValidationError(
                        f"Application argument must be a string, got {type(arg).__name__}."
                    )
                if "\x00" in arg:
                    raise ApplicationValidationError(
                        "Application argument contains invalid null byte characters."
                    )
                command.append(arg)
        return command

    def build_launch_environment(
        self,
        extra_env: Mapping[str, str] | None = None,
    ) -> dict[str, str]:
        """Construct the child process environment with accessibility enabled on Linux."""
        env = dict(self._env_provider())
        if self._platform_info.is_linux:
            env.setdefault("QT_LINUX_ACCESSIBILITY_ALWAYS_ON", "1")
            env.setdefault("ACCESSIBILITY_ENABLED", "1")
        if extra_env:
            for key, value in extra_env.items():
                env[str(key)] = str(value)
        return env

    def launch(
        self,
        application_path: str | Path,
        *,
        args: Sequence[str] | None = None,
        working_dir: Path | None = None,
        extra_env: Mapping[str, str] | None = None,
        stability_window_seconds: float = 0.25,
    ) -> LaunchedProcess:
        """Validate and safely launch the target application with shell=False."""
        validated = self.validate_application(application_path)
        command = self.build_launch_command(validated, args=args)
        cwd = working_dir.resolve() if working_dir is not None else validated.path.parent
        if not cwd.is_dir():
            raise ApplicationValidationError(
                f"Working directory does not exist or is not a directory: {cwd}"
            )

        env = self.build_launch_environment(extra_env=extra_env)
        logger.info(
            "Launching application '%s' from %s (format=%s)",
            validated.name,
            validated.path,
            validated.binary_format.value,
        )

        started_at = time.time()
        try:
            popen = self._popen_factory(
                command,
                shell=False,
                cwd=str(cwd),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
        except PermissionError as error:
            raise ApplicationValidationError(
                f"Permission denied while launching {validated.path}: {error}"
            ) from error
        except FileNotFoundError as error:
            raise ApplicationLaunchError(
                f"Executable or required loader not found for {validated.path}: {error}"
            ) from error
        except OSError as error:
            raise ApplicationLaunchError(
                f"Failed to launch application '{validated.name}' ({validated.path}): {error}"
            ) from error

        launched = LaunchedProcess(
            popen=popen,
            validated=validated,
            command=command,
            working_directory=cwd,
            started_at=started_at,
            default_shutdown_timeout=self._shutdown_timeout,
        )

        launched.verify_started(stability_window_seconds=stability_window_seconds)
        logger.info(
            "Application '%s' started successfully with PID %s",
            validated.name,
            launched.pid,
        )
        return launched

    def terminate(
        self,
        launched: LaunchedProcess,
        timeout_seconds: float | None = None,
    ) -> ProcessInfo:
        """Gracefully terminate a launched process."""
        return launched.terminate(timeout_seconds=timeout_seconds)
