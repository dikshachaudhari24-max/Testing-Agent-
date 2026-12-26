"""Windows UI Automation (UIA) inspector adapter using pywinauto."""

from __future__ import annotations

from collections.abc import Callable
import logging
import time
from typing import Any

from application_analyzer.application_loader import LaunchedProcess, ProcessInfo
from application_analyzer.errors import InspectionError, InspectorUnavailableError
from application_analyzer.inspectors.base_inspector import (
    BaseInspector,
    resolve_target_pid,
)

logger = logging.getLogger(__name__)

_UIA_PATTERN_ATTRIBUTES: tuple[tuple[str, str], ...] = (
    ("iface_invoke", "Invoke"),
    ("iface_value", "Value"),
    ("iface_toggle", "Toggle"),
    ("iface_selection_item", "SelectionItem"),
    ("iface_selection", "Selection"),
    ("iface_expand_collapse", "ExpandCollapse"),
    ("iface_range_value", "RangeValue"),
    ("iface_scroll", "Scroll"),
    ("iface_text", "Text"),
    ("iface_window", "Window"),
)


def _import_pywinauto() -> tuple[Any, Any]:
    """Lazily import pywinauto classes so non-Windows environments never fail at import."""
    try:
        from pywinauto import Application, Desktop  # type: ignore[import-not-found]
    except ImportError as error:
        raise InspectorUnavailableError(
            "Windows UI Automation inspection requires 'pywinauto'. "
            "Install it on Windows with: pip install pywinauto"
        ) from error
    return Application, Desktop


class WindowsUIAInspector(BaseInspector):
    """Inspects Windows Qt applications through the Windows UI Automation (UIA) API."""

    def __init__(
        self,
        *,
        application_cls: Any | None = None,
        desktop_cls: Any | None = None,
        poll_interval_seconds: float = 0.2,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__()
        self._application_cls = application_cls
        self._desktop_cls = desktop_cls
        self._poll_interval_seconds = poll_interval_seconds
        self._sleep_fn = sleep_fn
        self._app: Any | None = None
        self._desktop: Any | None = None

    @property
    def adapter_name(self) -> str:
        return "windows_uia"

    def _ensure_backend_classes(self) -> tuple[Any, Any]:
        if self._application_cls is not None and self._desktop_cls is not None:
            return self._application_cls, self._desktop_cls
        app_cls, desktop_cls = _import_pywinauto()
        return (
            self._application_cls or app_cls,
            self._desktop_cls or desktop_cls,
        )

    def connect(
        self,
        target: int | ProcessInfo | LaunchedProcess,
        *,
        timeout_seconds: float = 10.0,
    ) -> None:
        """Connect to the target Windows process via pywinauto's UIA backend."""
        pid = resolve_target_pid(target)
        app_cls, desktop_cls = self._ensure_backend_classes()

        try:
            app = app_cls(backend="uia").connect(process=pid, timeout=timeout_seconds)
        except Exception as error:
            raise InspectionError(
                f"Could not connect Windows UIA inspector to PID {pid}: {error}"
            ) from error

        self._app = app
        try:
            self._desktop = desktop_cls(backend="uia")
        except Exception as error:
            logger.debug("Optional UIA Desktop handle unavailable: %s", error)
            self._desktop = None

        self._target_pid = pid
        self._connected = True

        # Wait briefly for at least one top-level window to register in UIA.
        deadline = time.monotonic() + max(0.0, timeout_seconds)
        while time.monotonic() < deadline:
            if self.get_windows():
                break
            self._sleep_fn(min(self._poll_interval_seconds, max(0.0, deadline - time.monotonic())))

        if not self.get_windows():
            self.record_limitation(
                f"Connected to PID {pid} via Windows UIA, but no top-level accessible windows "
                "appeared before the timeout."
            )

    def get_windows(self) -> list[Any]:
        """Return top-level UIA windows for the connected process."""
        if not self._connected or self._app is None:
            raise InspectionError("WindowsUIAInspector is not connected.")

        discovered: list[Any] = []
        seen_ids: set[str] = set()

        def _append_unique(items: list[Any]) -> None:
            for item in items:
                key = self._extract_native_id(item) or f"obj:{id(item)}"
                if key not in seen_ids:
                    seen_ids.add(key)
                    discovered.append(item)

        try:
            app_windows = list(self._app.windows())
            _append_unique(app_windows)
        except Exception as error:
            self.record_limitation(
                f"Failed to enumerate primary UIA windows for PID {self._target_pid}: {error}"
            )

        if self._desktop is not None and self._target_pid is not None:
            try:
                desktop_windows = list(self._desktop.windows(process=self._target_pid))
                _append_unique(desktop_windows)
            except Exception as error:
                logger.debug("Desktop UIA window enumeration skipped: %s", error)

        return discovered

    def get_children(self, node: Any) -> list[Any]:
        """Return direct UIA child elements of a window or control safely."""
        if not self._connected:
            raise InspectionError("WindowsUIAInspector is not connected.")
        try:
            return list(node.children())
        except Exception as error:
            self.record_limitation(
                f"Skipped inaccessible UIA subtree under node '{self._safe_label(node)}': {error}"
            )
            return []

    def get_window_properties(self, window: Any) -> dict[str, Any]:
        """Extract standardized raw properties for a Windows UIA top-level window."""
        unavailable: list[str] = []
        element_info = getattr(window, "element_info", None)

        title = self._read_string_property(
            field_name="title",
            unavailable=unavailable,
            getters=(
                lambda: window.window_text(),
                lambda: getattr(element_info, "name", None) if element_info is not None else None,
            ),
        )
        class_name = self._read_optional_attr(
            element_info, "class_name", "class_name", unavailable
        )
        enabled = self._read_bool_property(
            field_name="enabled",
            unavailable=unavailable,
            getters=(
                lambda: window.is_enabled(),
                lambda: getattr(element_info, "enabled", None) if element_info is not None else None,
            ),
        )
        visible = self._read_bool_property(
            field_name="visible",
            unavailable=unavailable,
            getters=(
                lambda: window.is_visible(),
                lambda: getattr(element_info, "visible", None) if element_info is not None else None,
            ),
        )
        is_active = self._read_bool_property(
            field_name="is_active",
            unavailable=unavailable,
            getters=(lambda: window.is_active(),),
        )
        bounding_box = self._read_bounding_box(window, element_info, unavailable)

        return {
            "native_id": self._extract_native_id(window),
            "title": title,
            "class_name": class_name,
            "is_active": is_active,
            "enabled": enabled,
            "visible": visible,
            "bounding_box": bounding_box,
            "unavailable_properties": unavailable,
        }

    def get_widget_properties(self, widget: Any) -> dict[str, Any]:
        """Extract standardized raw properties from a single Windows UIA control."""
        unavailable: list[str] = []
        element_info = getattr(widget, "element_info", None)

        control_type = self._read_optional_attr(
            element_info, "control_type", "control_type", unavailable
        )
        name = self._read_string_property(
            field_name="name",
            unavailable=unavailable,
            getters=(
                lambda: getattr(element_info, "name", None) if element_info is not None else None,
            ),
        )
        text = self._read_widget_text(widget, unavailable)
        automation_id = self._read_optional_attr(
            element_info, "automation_id", "automation_id", unavailable
        )
        class_name = self._read_optional_attr(
            element_info, "class_name", "class_name", unavailable
        )
        enabled = self._read_bool_property(
            field_name="enabled",
            unavailable=unavailable,
            getters=(
                lambda: widget.is_enabled(),
                lambda: getattr(element_info, "enabled", None) if element_info is not None else None,
            ),
        )
        visible = self._read_bool_property(
            field_name="visible",
            unavailable=unavailable,
            getters=(
                lambda: widget.is_visible(),
                lambda: getattr(element_info, "visible", None) if element_info is not None else None,
            ),
        )
        bounding_box = self._read_bounding_box(widget, element_info, unavailable)
        supported_patterns = self._detect_supported_patterns(widget)
        states = self._detect_states(widget, enabled=enabled, visible=visible)
        accessibility_metadata = self._collect_accessibility_metadata(element_info)

        return {
            "native_id": self._extract_native_id(widget),
            "control_type": control_type,
            "name": name,
            "text": text,
            "automation_id": automation_id,
            "class_name": class_name,
            "enabled": enabled,
            "visible": visible,
            "bounding_box": bounding_box,
            "supported_patterns": supported_patterns,
            "states": states,
            "accessibility_metadata": accessibility_metadata,
            "unavailable_properties": unavailable,
        }

    def disconnect(self) -> None:
        """Release references to pywinauto handles."""
        self._app = None
        self._desktop = None
        self._connected = False
        self._target_pid = None

    def _extract_native_id(self, node: Any) -> str | None:
        element_info = getattr(node, "element_info", None)
        if element_info is not None:
            try:
                runtime_id = getattr(element_info, "runtime_id", None)
                if runtime_id:
                    parts = ".".join(str(part) for part in runtime_id)
                    return f"uia:{parts}"
            except Exception:
                pass
            try:
                handle = getattr(element_info, "handle", None)
                if handle:
                    return f"hwnd:{handle}"
            except Exception:
                pass
        return None

    def _safe_label(self, node: Any) -> str:
        element_info = getattr(node, "element_info", None)
        for getter in (
            lambda: getattr(element_info, "name", None),
            lambda: getattr(element_info, "control_type", None),
        ):
            try:
                value = getter()
                if value:
                    return str(value)
            except Exception:
                continue
        return "unknown"

    def _read_optional_attr(
        self,
        obj: Any,
        attr: str,
        field_name: str,
        unavailable: list[str],
    ) -> str | None:
        if obj is None or not hasattr(obj, attr):
            unavailable.append(field_name)
            return None
        try:
            value = getattr(obj, attr)
        except Exception:
            unavailable.append(field_name)
            return None
        if value is None:
            unavailable.append(field_name)
            return None
        return str(value)

    def _read_string_property(
        self,
        *,
        field_name: str,
        unavailable: list[str],
        getters: tuple[Callable[[], Any], ...],
    ) -> str | None:
        for getter in getters:
            try:
                value = getter()
            except Exception:
                continue
            if value is not None:
                return str(value)
        unavailable.append(field_name)
        return None

    def _read_widget_text(self, widget: Any, unavailable: list[str]) -> str | None:
        # Prefer explicit UIA ValuePattern, then LegacyIAccessible value, then window_text.
        try:
            iface_value = getattr(widget, "iface_value", None)
            if iface_value is not None:
                val = getattr(iface_value, "CurrentValue", None)
                if val is not None:
                    return str(val)
        except Exception:
            pass

        try:
            legacy = getattr(widget, "legacy_properties", None)
            if callable(legacy):
                props = legacy()
                if isinstance(props, dict) and props.get("Value") is not None:
                    return str(props["Value"])
        except Exception:
            pass

        try:
            window_text_fn = getattr(widget, "window_text", None)
            if callable(window_text_fn):
                value = window_text_fn()
                if value is not None:
                    return str(value)
        except Exception:
            pass

        unavailable.append("text")
        return None

    def _read_bool_property(
        self,
        *,
        field_name: str,
        unavailable: list[str],
        getters: tuple[Callable[[], Any], ...],
    ) -> bool | None:
        for getter in getters:
            try:
                value = getter()
            except Exception:
                continue
            if value is not None:
                return bool(value)
        unavailable.append(field_name)
        return None

    def _read_bounding_box(
        self,
        node: Any,
        element_info: Any,
        unavailable: list[str],
    ) -> dict[str, int] | None:
        rect = None
        for getter in (
            lambda: getattr(element_info, "rectangle", None) if element_info is not None else None,
            lambda: node.rectangle(),
        ):
            try:
                candidate = getter()
                if candidate is not None:
                    rect = candidate
                    break
            except Exception:
                continue

        if rect is None:
            unavailable.append("bounding_box")
            return None

        try:
            left = int(rect.left)
            top = int(rect.top)
            right = int(rect.right)
            bottom = int(rect.bottom)
            return {
                "left": left,
                "top": top,
                "right": right,
                "bottom": bottom,
                "width": max(0, right - left),
                "height": max(0, bottom - top),
            }
        except Exception:
            unavailable.append("bounding_box")
            return None

    def _detect_supported_patterns(self, widget: Any) -> list[str]:
        patterns: list[str] = []
        for attr_name, pattern_label in _UIA_PATTERN_ATTRIBUTES:
            try:
                if getattr(widget, attr_name, None) is not None:
                    patterns.append(pattern_label)
            except Exception:
                continue
        return patterns

    def _detect_states(
        self,
        widget: Any,
        *,
        enabled: bool | None,
        visible: bool | None,
    ) -> list[str]:
        states: list[str] = []
        if enabled is True:
            states.append("enabled")
        elif enabled is False:
            states.append("disabled")
        if visible is True:
            states.append("visible")
        elif visible is False:
            states.append("hidden")

        for method_name, state_name in (
            ("has_keyboard_focus", "focused"),
            ("is_selected", "selected"),
            ("get_toggle_state", "checked"),
        ):
            fn = getattr(widget, method_name, None)
            if not callable(fn):
                continue
            try:
                result = fn()
                if method_name == "get_toggle_state":
                    if result == 1:
                        states.append("checked")
                    elif result == 2:
                        states.append("indeterminate")
                elif result:
                    states.append(state_name)
            except Exception:
                continue
        return states

    def _collect_accessibility_metadata(self, element_info: Any) -> dict[str, Any]:
        if element_info is None:
            return {}
        metadata: dict[str, Any] = {}
        for attr in ("framework_id", "control_id", "process_id", "rich_text"):
            try:
                value = getattr(element_info, attr, None)
                if value is not None and value != "":
                    metadata[attr] = value
            except Exception:
                continue
        return metadata
