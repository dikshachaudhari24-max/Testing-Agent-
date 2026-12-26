"""Standardized property normalization and capability inference for UI widgets."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from application_analyzer.models.application_schema import (
    ApplicationWindow,
    BoundingBox,
    Widget,
    WidgetProperties,
)

# Maps normalized Windows UIA control types and Linux AT-SPI role names to canonical widget types.
_CONTROL_TYPE_MAP: dict[str, str] = {
    # Buttons
    "button": "Button",
    "buttoncontrol": "Button",
    "push button": "Button",
    "toggle button": "Button",
    "splitbutton": "Button",
    "split button": "Button",
    # Labels / Static text
    "text": "Label",
    "textcontrol": "Label",
    "label": "Label",
    "static": "Label",
    # Text inputs
    "edit": "TextField",
    "editcontrol": "TextField",
    "entry": "TextField",
    "password text": "TextField",
    "text entry": "TextField",
    "document": "Document",
    "documentcontrol": "Document",
    # Selection controls
    "checkbox": "CheckBox",
    "check box": "CheckBox",
    "checkboxcontrol": "CheckBox",
    "radiobutton": "RadioButton",
    "radio button": "RadioButton",
    "radiobuttoncontrol": "RadioButton",
    "combobox": "ComboBox",
    "combo box": "ComboBox",
    "comboboxcontrol": "ComboBox",
    # Menus
    "menu": "Menu",
    "menucontrol": "Menu",
    "menubar": "MenuBar",
    "menu bar": "MenuBar",
    "menubarcontrol": "MenuBar",
    "menuitem": "MenuItem",
    "menu item": "MenuItem",
    "menuitemcontrol": "MenuItem",
    "check menu item": "MenuItem",
    "radio menu item": "MenuItem",
    # Lists, Trees, Tables
    "list": "List",
    "listcontrol": "List",
    "listitem": "ListItem",
    "list item": "ListItem",
    "listitemcontrol": "ListItem",
    "tree": "Tree",
    "treecontrol": "Tree",
    "treeitem": "TreeItem",
    "tree item": "TreeItem",
    "treeitemcontrol": "TreeItem",
    "table": "Table",
    "tablecontrol": "Table",
    "datagrid": "Table",
    "table cell": "TableCell",
    "dataitem": "TableCell",
    # Tabs
    "tab": "Tab",
    "tabcontrol": "Tab",
    "page tab list": "Tab",
    "tabitem": "TabItem",
    "tabitemcontrol": "TabItem",
    "page tab": "TabItem",
    # Value / Range controls
    "slider": "Slider",
    "slidercontrol": "Slider",
    "spinner": "SpinBox",
    "spin button": "SpinBox",
    "spinbutton": "SpinBox",
    "progressbar": "ProgressBar",
    "progress bar": "ProgressBar",
    "scrollbar": "ScrollBar",
    "scroll bar": "ScrollBar",
    # Bars & Containers
    "toolbar": "ToolBar",
    "tool bar": "ToolBar",
    "statusbar": "StatusBar",
    "status bar": "StatusBar",
    "window": "Window",
    "windowcontrol": "Window",
    "frame": "Window",
    "dialog": "Dialog",
    "alert": "Dialog",
    "pane": "Panel",
    "panecontrol": "Panel",
    "panel": "Panel",
    "filler": "Panel",
    "scroll pane": "Panel",
    "group": "Group",
    "groupcontrol": "Group",
    "grouping": "Group",
    # Media & Links
    "image": "Image",
    "imagecontrol": "Image",
    "icon": "Image",
    "hyperlink": "Link",
    "link": "Link",
    # Custom / Generic
    "custom": "Custom",
    "customcontrol": "Custom",
}

_DEFAULT_CAPABILITIES_BY_TYPE: dict[str, tuple[str, ...]] = {
    "Button": ("click",),
    "TextField": ("input_text", "read_text"),
    "Document": ("input_text", "read_text"),
    "Label": ("read_text",),
    "CheckBox": ("toggle", "click"),
    "RadioButton": ("select", "click"),
    "ComboBox": ("select", "expand"),
    "Menu": ("expand",),
    "MenuItem": ("click",),
    "ListItem": ("select", "click"),
    "TreeItem": ("select", "expand"),
    "TabItem": ("select", "click"),
    "Slider": ("set_value",),
    "SpinBox": ("set_value", "input_text"),
    "Link": ("click",),
}


def normalize_widget_type(
    raw_type: str | None,
    *,
    supported_patterns: list[str] | None = None,
    states: list[str] | None = None,
) -> str:
    """Normalize a platform-specific UIA control type or AT-SPI role name."""
    if not raw_type or not raw_type.strip():
        return "Unknown"

    key = raw_type.strip().lower()
    patterns_lower = {p.lower() for p in (supported_patterns or [])}
    states_lower = {s.lower() for s in (states or [])}

    # AT-SPI exposes editable inputs as role 'text' with EditableText/editable state,
    # whereas static labels also sometimes report 'text' without editable capability.
    if key == "text" and (
        "editabletext" in patterns_lower
        or "editable" in states_lower
        or "value" in patterns_lower
    ):
        return "TextField"

    return _CONTROL_TYPE_MAP.get(key, raw_type.strip())


def infer_capabilities(
    widget_type: str,
    *,
    supported_patterns: list[str] | None = None,
    states: list[str] | None = None,
) -> list[str]:
    """Derive standardized interaction capabilities from patterns, states, and widget type."""
    capabilities: list[str] = []

    def _add(capability: str) -> None:
        if capability not in capabilities:
            capabilities.append(capability)

    for pattern in supported_patterns or []:
        lower = pattern.strip().lower()
        if lower in {"invoke", "action:press", "action:click", "action:activate"}:
            _add("click")
        elif lower in {"toggle", "action:toggle", "action:check"}:
            _add("toggle")
        elif lower in {"editabletext"}:
            _add("input_text")
        elif lower == "value":
            if widget_type in {"TextField", "Document", "SpinBox"}:
                _add("input_text")
            elif widget_type in {"Slider", "ProgressBar"}:
                _add("set_value")
            else:
                _add("read_text")
        elif lower in {"selection", "selectionitem", "action:select"}:
            _add("select")
        elif lower in {"expandcollapse", "action:expand", "action:open"}:
            _add("expand")
        elif lower == "rangevalue":
            _add("set_value")
        elif lower == "scroll":
            _add("scroll")
        elif lower == "text":
            _add("read_text")

    states_lower = {s.strip().lower() for s in (states or [])}
    if "editable" in states_lower:
        _add("input_text")
    if "focusable" in states_lower:
        _add("focus")

    # Apply conservative defaults for standard interactive roles when patterns are sparse.
    for default_cap in _DEFAULT_CAPABILITIES_BY_TYPE.get(widget_type, ()):
        _add(default_cap)

    return capabilities


def _parse_bounding_box(raw_box: Any) -> BoundingBox | None:
    if isinstance(raw_box, BoundingBox):
        return raw_box
    if not isinstance(raw_box, Mapping):
        return None
    required = ("left", "top", "right", "bottom")
    if not all(key in raw_box for key in required):
        return None
    try:
        left = int(raw_box["left"])
        top = int(raw_box["top"])
        right = int(raw_box["right"])
        bottom = int(raw_box["bottom"])
    except (TypeError, ValueError):
        return None
    return BoundingBox.from_bounds(left=left, top=top, right=right, bottom=bottom)


class PropertyExtractor:
    """Converts raw platform inspector dicts into validated cross-platform schema models."""

    def extract_widget(
        self,
        *,
        widget_id: str,
        parent_id: str,
        raw_properties: Mapping[str, Any],
        tree_path: str | None = None,
    ) -> Widget:
        """Build a standardized Widget model while preserving empty vs. unavailable fields."""
        unavailable = list(
            dict.fromkeys(str(item) for item in raw_properties.get("unavailable_properties", []))
        )
        supported_patterns = [
            str(p) for p in raw_properties.get("supported_patterns", []) if p
        ]
        states = [str(s) for s in raw_properties.get("states", []) if s]

        native_type_raw = raw_properties.get("control_type")
        native_type = str(native_type_raw) if native_type_raw is not None else None
        if native_type is None and "control_type" not in unavailable:
            unavailable.append("control_type")

        widget_type = normalize_widget_type(
            native_type,
            supported_patterns=supported_patterns,
            states=states,
        )

        # Preserve empty string ("") distinct from unavailable (None).
        name_raw = raw_properties.get("name")
        name = str(name_raw) if name_raw is not None else None
        if name is None and "name" not in unavailable:
            unavailable.append("name")

        text_raw = raw_properties.get("text")
        text = str(text_raw) if text_raw is not None else None
        if text is None and "text" not in unavailable:
            unavailable.append("text")

        enabled_raw = raw_properties.get("enabled")
        enabled = bool(enabled_raw) if enabled_raw is not None else None
        if enabled is None and "enabled" not in unavailable:
            unavailable.append("enabled")

        visible_raw = raw_properties.get("visible")
        visible = bool(visible_raw) if visible_raw is not None else None
        if visible is None and "visible" not in unavailable:
            unavailable.append("visible")

        bounding_box = _parse_bounding_box(raw_properties.get("bounding_box"))
        if bounding_box is None and "bounding_box" not in unavailable:
            unavailable.append("bounding_box")

        automation_id_raw = raw_properties.get("automation_id")
        automation_id = str(automation_id_raw) if automation_id_raw is not None else None

        class_name_raw = raw_properties.get("class_name")
        class_name = str(class_name_raw) if class_name_raw is not None else None

        raw_metadata = raw_properties.get("accessibility_metadata")
        accessibility_metadata = (
            dict(raw_metadata) if isinstance(raw_metadata, Mapping) else {}
        )
        native_id = raw_properties.get("native_id")
        if native_id:
            accessibility_metadata.setdefault("native_id", str(native_id))

        capabilities = infer_capabilities(
            widget_type,
            supported_patterns=supported_patterns,
            states=states,
        )

        properties = WidgetProperties(
            native_type=native_type,
            automation_id=automation_id,
            class_name=class_name,
            tree_path=tree_path,
            supported_patterns=supported_patterns,
            states=states,
            accessibility_metadata=accessibility_metadata,
            unavailable_properties=unavailable,
        )

        return Widget(
            widget_id=widget_id,
            type=widget_type,
            name=name,
            text=text,
            enabled=enabled,
            visible=visible,
            parent_id=parent_id,
            bounding_box=bounding_box,
            capabilities=capabilities,
            properties=properties,
        )

    def extract_window(
        self,
        *,
        window_id: str,
        raw_properties: Mapping[str, Any],
        widgets: list[Widget] | None = None,
    ) -> ApplicationWindow:
        """Build a standardized ApplicationWindow model from raw window properties."""
        unavailable = list(
            dict.fromkeys(str(item) for item in raw_properties.get("unavailable_properties", []))
        )

        title_raw = raw_properties.get("title")
        title = str(title_raw) if title_raw is not None else None
        if title is None and "title" not in unavailable:
            unavailable.append("title")

        class_name_raw = raw_properties.get("class_name")
        class_name = str(class_name_raw) if class_name_raw is not None else None

        is_active_raw = raw_properties.get("is_active")
        is_active = bool(is_active_raw) if is_active_raw is not None else None

        enabled_raw = raw_properties.get("enabled")
        enabled = bool(enabled_raw) if enabled_raw is not None else None

        visible_raw = raw_properties.get("visible")
        visible = bool(visible_raw) if visible_raw is not None else None

        bounding_box = _parse_bounding_box(raw_properties.get("bounding_box"))
        if bounding_box is None and "bounding_box" not in unavailable:
            unavailable.append("bounding_box")

        return ApplicationWindow(
            window_id=window_id,
            title=title,
            class_name=class_name,
            is_active=is_active,
            enabled=enabled,
            visible=visible,
            bounding_box=bounding_box,
            widgets=list(widgets or []),
            unavailable_properties=unavailable,
        )
