"""Abstract base interface for platform-specific UI inspection adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod
import logging
from typing import Any

from application_analyzer.application_loader import LaunchedProcess, ProcessInfo
from application_analyzer.errors import InspectionError

logger = logging.getLogger(__name__)


def resolve_target_pid(target: int | ProcessInfo | LaunchedProcess) -> int:
    """Extract a validated positive process ID from an int, ProcessInfo, or LaunchedProcess."""
    if isinstance(target, bool):
        raise InspectionError("Target process ID must be a positive integer, not a bool.")
    if isinstance(target, int):
        pid = target
    elif isinstance(target, (ProcessInfo, LaunchedProcess)):
        pid = target.pid
    else:
        raise InspectionError(
            f"Unsupported inspection target type: {type(target).__name__}."
        )
    if pid <= 0:
        raise InspectionError(f"Invalid target process ID: {pid}.")
    return pid


class BaseInspector(ABC):
    """Common Platform Adapter contract for UI accessibility inspection.

    Concrete adapters include:
    - WindowsUIAInspector (Windows UI Automation via pywinauto)
    - LinuxATSPIInspector (Linux/Ubuntu AT-SPI via pyatspi)
    - Future Qt-native inspectors for deep QObject/QWidget introspection
    """

    def __init__(self) -> None:
        self._connected: bool = False
        self._target_pid: int | None = None
        self._limitations: list[str] = []

    @property
    @abstractmethod
    def adapter_name(self) -> str:
        """Unique identifier of this platform adapter (e.g. 'windows_uia', 'linux_atspi')."""

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def target_pid(self) -> int | None:
        return self._target_pid

    def record_limitation(self, message: str) -> None:
        """Record an honest inspection limitation without duplicating identical entries."""
        if message and message not in self._limitations:
            self._limitations.append(message)

    def get_limitations(self) -> list[str]:
        """Return all non-fatal inspection limitations gathered during this session."""
        return list(self._limitations)

    @abstractmethod
    def connect(
        self,
        target: int | ProcessInfo | LaunchedProcess,
        *,
        timeout_seconds: float = 10.0,
    ) -> None:
        """Attach to the running target application's accessibility tree."""

    @abstractmethod
    def get_windows(self) -> list[Any]:
        """Return accessible top-level window nodes belonging to the connected process."""

    @abstractmethod
    def get_children(self, node: Any) -> list[Any]:
        """Return direct accessible child nodes of a window or widget node."""

    def discover_widgets(self, window: Any) -> list[Any]:
        """Discover accessible child widgets for a window (default: direct children)."""
        return self.get_children(window)

    @abstractmethod
    def get_window_properties(self, window: Any) -> dict[str, Any]:
        """Extract standardized raw properties from a top-level window node.

        Expected keys (any unavailable field must be None and listed in
        ``unavailable_properties``):
            native_id, title, class_name, is_active, enabled, visible,
            bounding_box, unavailable_properties
        """

    @abstractmethod
    def get_widget_properties(self, widget: Any) -> dict[str, Any]:
        """Extract standardized raw properties from a widget node.

        Expected keys (empty ``""`` is preserved; unavailable fields must be
        ``None`` and listed in ``unavailable_properties``):
            native_id, control_type, name, text, automation_id, class_name,
            enabled, visible, bounding_box, supported_patterns, states,
            accessibility_metadata, unavailable_properties
        """

    def inspect_application(self) -> dict[str, Any]:
        """Return a raw high-level inspection snapshot for the connected application."""
        if not self._connected:
            raise InspectionError(
                f"Inspector '{self.adapter_name}' is not connected to any application."
            )

        windows = self.get_windows()
        if not windows:
            self.record_limitation(
                "No accessible top-level windows were exposed by the application."
            )

        return {
            "adapter": self.adapter_name,
            "pid": self._target_pid,
            "windows": windows,
            "limitations": self.get_limitations(),
        }

    @abstractmethod
    def disconnect(self) -> None:
        """Release any backend handles or IPC sessions held by this inspector."""

    def __enter__(self) -> BaseInspector:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        try:
            self.disconnect()
        except Exception as error:
            logger.warning(
                "Error disconnecting inspector '%s': %s", self.adapter_name, error
            )
