"""Linux and Ubuntu AT-SPI accessibility inspector adapter using pyatspi."""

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

_WINDOW_ROLE_NAMES = frozenset(
    {
        "frame",
        "dialog",
        "alert",
        "window",
        "file chooser",
        "color chooser",
        "font chooser",
        "notification",
    }
)


def _import_pyatspi() -> Any:
    """Lazily import pyatspi so Windows environments never fail at module import."""
    try:
        import pyatspi  # type: ignore[import-not-found]
    except ImportError as error:
        raise InspectorUnavailableError(
            "Linux/Ubuntu UI inspection requires 'pyatspi' and AT-SPI2 services. "
            "On Ubuntu/Debian install: sudo apt install python3-pyatspi at-spi2-core"
        ) from error
    return pyatspi


class LinuxATSPIInspector(BaseInspector):
    """Inspects Linux/Ubuntu Qt applications through the AT-SPI accessibility bus."""

    def __init__(
        self,
        *,
        pyatspi_module: Any | None = None,
        poll_interval_seconds: float = 0.2,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__()
        self._pyatspi = pyatspi_module
        self._poll_interval_seconds = poll_interval_seconds
        self._sleep_fn = sleep_fn
        self._desktop: Any | None = None
        self._accessible_app: Any | None = None
        self._expected_app_name: str | None = None

    @property
    def adapter_name(self) -> str:
        return "linux_atspi"

    def _ensure_pyatspi(self) -> Any:
        if self._pyatspi is None:
            self._pyatspi = _import_pyatspi()
        return self._pyatspi

    def connect(
        self,
        target: int | ProcessInfo | LaunchedProcess,
        *,
        timeout_seconds: float = 10.0,
    ) -> None:
        """Locate the target process on the AT-SPI desktop accessibility registry."""
        pid = resolve_target_pid(target)
        if isinstance(target, LaunchedProcess):
            self._expected_app_name = target.application_name
        elif isinstance(target, ProcessInfo):
            self._expected_app_name = target.executable_path.stem
        else:
            self._expected_app_name = None

        pyatspi = self._ensure_pyatspi()
        try:
            desktop = pyatspi.Registry.getDesktop(0)
        except Exception as error:
            raise InspectorUnavailableError(
                "AT-SPI accessibility service is unavailable or not responding "
                f"(verify at-spi2-core is running and DISPLAY/WAYLAND_DISPLAY is active): {error}"
            ) from error

        if desktop is None:
            raise InspectorUnavailableError(
                "AT-SPI returned an empty desktop object; accessibility services may be disabled."
            )

        self._desktop = desktop
        self._target_pid = pid
        self._connected = True
        self._accessible_app = None

        deadline = time.monotonic() + max(0.0, timeout_seconds)
        while True:
            matched = self._find_application_by_pid(desktop, pid)
            if matched is not None:
                self._accessible_app = matched
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            self._sleep_fn(min(self._poll_interval_seconds, remaining))

        if self._accessible_app is None:
            self.record_limitation(
                f"Application (PID {pid}) did not register on the AT-SPI bus within "
                f"{timeout_seconds:.1f}s. Ensure QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1 and "
                "at-spi2-core are active."
            )

    def get_windows(self) -> list[Any]:
        """Return accessible top-level windows/frames for the connected AT-SPI app."""
        if not self._connected:
            raise InspectionError("LinuxATSPIInspector is not connected.")
        if self._accessible_app is None:
            return []

        children = self._iter_children_safe(self._accessible_app)
        if not children:
            return []

        windows = [
            child
            for child in children
            if (self._read_role_name(child) or "").lower() in _WINDOW_ROLE_NAMES
        ]
        # Fall back to all top-level app children if the toolkit uses custom window roles.
        return windows if windows else children

    def get_children(self, node: Any) -> list[Any]:
        """Return direct accessible children of an AT-SPI node safely."""
        if not self._connected:
            raise InspectionError("LinuxATSPIInspector is not connected.")
        return self._iter_children_safe(node)

    def get_window_properties(self, window: Any) -> dict[str, Any]:
        """Extract standardized raw properties from an AT-SPI top-level window."""
        unavailable: list[str] = []
        states = self._read_states(window)
        title = self._read_name(window, "title", unavailable)
        attrs = self._read_attributes(window)
        class_name = attrs.get("class") or attrs.get("toolkit")
        if class_name is None:
            unavailable.append("class_name")

        enabled = self._state_bool(states, {"enabled", "sensitive"}, "enabled", unavailable)
        visible = self._state_bool(states, {"visible", "showing"}, "visible", unavailable)
        is_active = self._state_bool(states, {"active"}, "is_active", unavailable)
        bounding_box = self._read_bounding_box(window, unavailable)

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
        """Extract standardized raw properties from an AT-SPI accessible node."""
        unavailable: list[str] = []
        role_name = self._read_role_name(widget)
        if role_name is None:
            unavailable.append("control_type")

        name = self._read_name(widget, "name", unavailable)
        text = self._read_text_or_value(widget, unavailable)
        attrs = self._read_attributes(widget)

        automation_id = (
            attrs.get("id")
            or attrs.get("accessible-id")
            or attrs.get("object-name")
            or attrs.get("name")
        )
        if automation_id is None:
            unavailable.append("automation_id")

        class_name = attrs.get("class") or attrs.get("widget-class")
        if class_name is None:
            unavailable.append("class_name")

        states = self._read_states(widget)
        enabled = self._state_bool(states, {"enabled", "sensitive"}, "enabled", unavailable)
        visible = self._state_bool(states, {"visible", "showing"}, "visible", unavailable)
        bounding_box = self._read_bounding_box(widget, unavailable)
        supported_patterns = self._detect_supported_patterns(widget)
        accessibility_metadata = self._collect_metadata(widget, role_name, attrs)

        return {
            "native_id": self._extract_native_id(widget),
            "control_type": role_name,
            "name": name,
            "text": text,
            "automation_id": automation_id,
            "class_name": class_name,
            "enabled": enabled,
            "visible": visible,
            "bounding_box": bounding_box,
            "supported_patterns": supported_patterns,
            "states": sorted(states),
            "accessibility_metadata": accessibility_metadata,
            "unavailable_properties": unavailable,
        }

    def disconnect(self) -> None:
        """Clear AT-SPI desktop and application object references."""
        self._desktop = None
        self._accessible_app = None
        self._connected = False
        self._target_pid = None
        self._expected_app_name = None

    def _find_application_by_pid(self, desktop: Any, pid: int) -> Any | None:
        for app in self._iter_children_safe(desktop):
            try:
                get_pid = getattr(app, "get_process_id", None)
                if callable(get_pid) and int(get_pid()) == pid:
                    return app
            except Exception:
                continue
        return None

    def _iter_children_safe(self, node: Any) -> list[Any]:
        children: list[Any] = []
        try:
            count = int(getattr(node, "childCount", 0))
            get_child = getattr(node, "getChildAtIndex", None)
            if callable(get_child):
                for index in range(count):
                    try:
                        child = get_child(index)
                        if child is not None:
                            children.append(child)
                    except Exception as error:
                        self.record_limitation(
                            f"Skipped inaccessible AT-SPI child at index {index}: {error}"
                        )
                return children
        except Exception as error:
            self.record_limitation(
                f"Failed to enumerate AT-SPI children for node '{self._safe_label(node)}': {error}"
            )
            return []

        try:
            return [child for child in node if child is not None]
        except Exception as error:
            self.record_limitation(
                f"Failed to iterate AT-SPI children for node '{self._safe_label(node)}': {error}"
            )
            return []

    def _extract_native_id(self, node: Any) -> str | None:
        for attr in ("path", "accessible_id"):
            try:
                value = getattr(node, attr, None)
                if value:
                    return f"atspi:{value}"
            except Exception:
                continue
        return None

    def _safe_label(self, node: Any) -> str:
        try:
            name = getattr(node, "name", None)
            if name:
                return str(name)
        except Exception:
            pass
        return self._read_role_name(node) or "unknown"

    def _read_role_name(self, node: Any) -> str | None:
        try:
            get_role_name = getattr(node, "getRoleName", None)
            if callable(get_role_name):
                role = get_role_name()
                return str(role) if role is not None else None
        except Exception:
            return None
        return None

    def _read_name(
        self,
        node: Any,
        field_name: str,
        unavailable: list[str],
    ) -> str | None:
        if not hasattr(node, "name"):
            unavailable.append(field_name)
            return None
        try:
            value = getattr(node, "name")
        except Exception:
            unavailable.append(field_name)
            return None
        if value is None:
            unavailable.append(field_name)
            return None
        return str(value)

    def _read_text_or_value(self, node: Any, unavailable: list[str]) -> str | None:
        # Try AT-SPI Text interface first.
        query_text = getattr(node, "queryText", None)
        if callable(query_text):
            try:
                text_iface = query_text()
                if text_iface is not None:
                    char_count = int(getattr(text_iface, "characterCount", 0))
                    value = text_iface.getText(0, char_count)
                    if value is not None:
                        return str(value)
            except Exception:
                pass

        # Fall back to AT-SPI Value interface (sliders, spinboxes, progress bars).
        query_value = getattr(node, "queryValue", None)
        if callable(query_value):
            try:
                val_iface = query_value()
                if val_iface is not None:
                    current = getattr(val_iface, "currentValue", None)
                    if current is not None:
                        return str(current)
            except Exception:
                pass

        unavailable.append("text")
        return None

    def _read_states(self, node: Any) -> set[str]:
        states: set[str] = set()
        get_state = getattr(node, "getState", None)
        if not callable(get_state):
            return states
        try:
            state_set = get_state()
            raw_states = state_set.getStates() if hasattr(state_set, "getStates") else state_set
            for item in raw_states:
                label = str(item).strip().lower()
                if label.startswith("state_"):
                    label = label[len("state_") :]
                states.add(label)
        except Exception:
            return set()
        return states

    def _state_bool(
        self,
        states: set[str],
        positive_names: set[str],
        field_name: str,
        unavailable: list[str],
    ) -> bool | None:
        if not states:
            unavailable.append(field_name)
            return None
        return any(name in states for name in positive_names)

    def _read_bounding_box(
        self,
        node: Any,
        unavailable: list[str],
    ) -> dict[str, int] | None:
        query_component = getattr(node, "queryComponent", None)
        if not callable(query_component):
            unavailable.append("bounding_box")
            return None
        try:
            component = query_component()
            if component is None:
                unavailable.append("bounding_box")
                return None
            coords_type = getattr(self._pyatspi, "DESKTOP_COORDS", 0)
            extents = component.getExtents(coords_type)
            left = int(extents.x)
            top = int(extents.y)
            width = max(0, int(extents.width))
            height = max(0, int(extents.height))
            return {
                "left": left,
                "top": top,
                "right": left + width,
                "bottom": top + height,
                "width": width,
                "height": height,
            }
        except Exception:
            unavailable.append("bounding_box")
            return None

    def _read_attributes(self, node: Any) -> dict[str, str]:
        get_attrs = getattr(node, "getAttributes", None)
        if not callable(get_attrs):
            return {}
        parsed: dict[str, str] = {}
        try:
            raw_attrs = get_attrs()
            if isinstance(raw_attrs, dict):
                return {str(k): str(v) for k, v in raw_attrs.items()}
            for entry in raw_attrs:
                text = str(entry)
                if ":" in text:
                    key, val = text.split(":", 1)
                    parsed[key.strip()] = val.strip()
        except Exception:
            return {}
        return parsed

    def _detect_supported_patterns(self, node: Any) -> list[str]:
        patterns: list[str] = []

        query_action = getattr(node, "queryAction", None)
        if callable(query_action):
            try:
                action_iface = query_action()
                if action_iface is not None:
                    count = int(getattr(action_iface, "nActions", 0))
                    for index in range(count):
                        action_name = action_iface.getName(index)
                        if action_name:
                            patterns.append(f"Action:{action_name}")
                    if count == 0:
                        patterns.append("Action")
            except Exception:
                pass

        for method_name, label in (
            ("queryEditableText", "EditableText"),
            ("queryText", "Text"),
            ("queryValue", "Value"),
            ("querySelection", "Selection"),
            ("queryTable", "Table"),
        ):
            fn = getattr(node, method_name, None)
            if not callable(fn):
                continue
            try:
                if fn() is not None:
                    patterns.append(label)
            except Exception:
                continue

        return patterns

    def _collect_metadata(
        self,
        node: Any,
        role_name: str | None,
        attrs: dict[str, str],
    ) -> dict[str, Any]:
        metadata: dict[str, Any] = {}
        if role_name:
            metadata["role_name"] = role_name
        try:
            description = getattr(node, "description", None)
            if description:
                metadata["description"] = str(description)
        except Exception:
            pass
        if attrs:
            metadata["attributes"] = attrs
        return metadata
