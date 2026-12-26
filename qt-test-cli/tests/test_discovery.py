"""Unit tests for generic PropertyExtractor, WidgetScanner, and Pydantic schema validation."""

from __future__ import annotations

import json
from typing import Any
import unittest

from application_analyzer.discovery import (
    PropertyExtractor,
    WidgetScanner,
    infer_capabilities,
    normalize_widget_type,
)
from application_analyzer.inspectors import BaseInspector
from application_analyzer.models import (
    ApplicationContext,
    ApplicationMetadata,
    InspectionReport,
    InspectionStatus,
)


class _MockNode:
    def __init__(
        self,
        *,
        props: dict[str, Any],
        children: list[_MockNode] | None = None,
        fail_on_props: bool = False,
    ) -> None:
        self.props = props
        self.children = children or []
        self.fail_on_props = fail_on_props


class _MockInspector(BaseInspector):
    def __init__(self, adapter: str, windows: list[_MockNode]) -> None:
        super().__init__()
        self._adapter = adapter
        self._windows = windows
        self._connected = True

    @property
    def adapter_name(self) -> str:
        return self._adapter

    def connect(self, target: Any, *, timeout_seconds: float = 10.0) -> None:
        self._connected = True

    def get_windows(self) -> list[Any]:
        return list(self._windows)

    def get_children(self, node: Any) -> list[Any]:
        return list(node.children)

    def get_window_properties(self, window: Any) -> dict[str, Any]:
        return dict(window.props)

    def get_widget_properties(self, widget: Any) -> dict[str, Any]:
        if widget.fail_on_props:
            raise RuntimeError("Widget control does not support accessibility query")
        return dict(widget.props)

    def disconnect(self) -> None:
        self._connected = False


class PropertyExtractorTests(unittest.TestCase):
    def test_normalizes_windows_uia_and_linux_atspi_types_identically(self) -> None:
        pairs = [
            ("Button", "push button", "Button"),
            ("Text", "label", "Label"),
            ("Edit", "entry", "TextField"),
            ("CheckBox", "check box", "CheckBox"),
            ("RadioButton", "radio button", "RadioButton"),
            ("ComboBox", "combo box", "ComboBox"),
            ("MenuBar", "menu bar", "MenuBar"),
            ("Menu", "menu", "Menu"),
            ("MenuItem", "menu item", "MenuItem"),
        ]
        for uia_type, atspi_role, expected in pairs:
            self.assertEqual(normalize_widget_type(uia_type), expected)
            self.assertEqual(normalize_widget_type(atspi_role), expected)

        # AT-SPI editable 'text' role vs non-editable 'text'
        self.assertEqual(
            normalize_widget_type("text", supported_patterns=["EditableText"]),
            "TextField",
        )
        self.assertEqual(normalize_widget_type("text"), "Label")
        self.assertEqual(normalize_widget_type(None), "Unknown")

    def test_distinguishes_empty_property_from_unavailable_property(self) -> None:
        extractor = PropertyExtractor()

        empty_text_widget = extractor.extract_widget(
            widget_id="widget_1",
            parent_id="window_1",
            raw_properties={
                "control_type": "Edit",
                "name": "Notes",
                "text": "",
                "enabled": True,
                "visible": True,
                "bounding_box": {"left": 0, "top": 0, "right": 100, "bottom": 25},
                "supported_patterns": ["Value"],
                "unavailable_properties": [],
            },
        )
        self.assertEqual(empty_text_widget.text, "")
        self.assertNotIn("text", empty_text_widget.properties.unavailable_properties)

        unavailable_text_widget = extractor.extract_widget(
            widget_id="widget_2",
            parent_id="window_1",
            raw_properties={
                "control_type": "Custom",
                "name": None,
                "text": None,
                "enabled": None,
                "visible": None,
                "bounding_box": None,
                "unavailable_properties": ["name", "text"],
            },
        )
        self.assertIsNone(unavailable_text_widget.name)
        self.assertIsNone(unavailable_text_widget.text)
        self.assertIn("name", unavailable_text_widget.properties.unavailable_properties)
        self.assertIn("text", unavailable_text_widget.properties.unavailable_properties)
        self.assertIn("enabled", unavailable_text_widget.properties.unavailable_properties)
        self.assertIn("bounding_box", unavailable_text_widget.properties.unavailable_properties)

    def test_infers_capabilities_across_patterns_and_roles(self) -> None:
        self.assertIn("click", infer_capabilities("Button", supported_patterns=["Invoke"]))
        self.assertIn("toggle", infer_capabilities("CheckBox", supported_patterns=["Toggle"]))
        self.assertIn("input_text", infer_capabilities("TextField", supported_patterns=["EditableText"]))
        self.assertIn("select", infer_capabilities("ComboBox", supported_patterns=["ExpandCollapse"]))
        self.assertIn("expand", infer_capabilities("ComboBox", supported_patterns=["ExpandCollapse"]))


class WidgetScannerTests(unittest.TestCase):
    def test_discovers_nested_widgets_preserves_hierarchy_and_deduplicates_cycles(self) -> None:
        menu_item_open = _MockNode(
            props={
                "native_id": "n-menu-open",
                "control_type": "MenuItem",
                "name": "Open Project",
                "text": "Open Project",
                "enabled": True,
                "visible": True,
            }
        )
        file_menu = _MockNode(
            props={
                "native_id": "n-menu-file",
                "control_type": "Menu",
                "name": "File",
                "enabled": True,
                "visible": True,
            },
            children=[menu_item_open],
        )
        menu_bar = _MockNode(
            props={
                "native_id": "n-menubar",
                "control_type": "MenuBar",
                "name": "Application Menu",
                "enabled": True,
                "visible": True,
            },
            children=[file_menu],
        )
        broken_custom_widget = _MockNode(props={}, fail_on_props=True)
        checkbox = _MockNode(
            props={
                "native_id": "n-chk-auto",
                "control_type": "check box",
                "name": "Auto Refresh",
                "enabled": True,
                "visible": True,
                "supported_patterns": ["Toggle"],
            }
        )
        duplicate_checkbox = _MockNode(
            props={
                "native_id": "n-chk-auto",  # Duplicate native_id should be ignored
                "control_type": "check box",
                "name": "Auto Refresh",
            }
        )
        form_panel = _MockNode(
            props={
                "native_id": "n-panel",
                "control_type": "Panel",
                "name": "Configuration",
                "enabled": True,
                "visible": True,
            },
            children=[checkbox, duplicate_checkbox, broken_custom_widget],
        )
        # Introduce a cycle back to form_panel
        checkbox.children.append(form_panel)

        main_window = _MockNode(
            props={
                "native_id": "n-win-1",
                "title": "Telemetry Workbench",
                "class_name": "QMainWindow",
                "is_active": True,
                "enabled": True,
                "visible": True,
                "bounding_box": {"left": 0, "top": 0, "right": 1024, "bottom": 768},
            },
            children=[menu_bar, form_panel],
        )

        inspector = _MockInspector("linux_atspi", [main_window])
        scanner = WidgetScanner()
        scan = scanner.scan_application(inspector)

        self.assertEqual(len(scan.windows), 1)
        win = scan.windows[0]
        self.assertEqual(win.window_id, "window_1")
        self.assertEqual(win.title, "Telemetry Workbench")
        # 5 unique readable widgets: MenuBar, Menu, MenuItem, Panel, CheckBox
        self.assertEqual(scan.total_widgets, 5)
        self.assertEqual(len(win.widgets), 5)

        by_type = {w.type: w for w in win.widgets}
        self.assertEqual(by_type["MenuBar"].parent_id, "window_1")
        self.assertEqual(by_type["Menu"].parent_id, by_type["MenuBar"].widget_id)
        self.assertEqual(by_type["MenuItem"].parent_id, by_type["Menu"].widget_id)
        self.assertIn(by_type["MenuItem"].widget_id, by_type["Menu"].children_ids)
        self.assertEqual(by_type["CheckBox"].parent_id, by_type["Panel"].widget_id)
        self.assertIn("toggle", by_type["CheckBox"].capabilities)

        # Broken control should be reported in limitations without aborting the scan
        self.assertTrue(
            any("Skipped inaccessible or unsupported widget" in msg for msg in scan.limitations)
        )

        # Verify strict Pydantic ApplicationContext validation and JSON serialization
        context = ApplicationContext(
            application=ApplicationMetadata(
                name="Telemetry Workbench",
                executable_path="/opt/telemetry/workbench",
                platform="Ubuntu",
                os_family="linux",
                framework="Qt",
                process_id=1234,
            ),
            windows=scan.windows,
            inspection=InspectionReport(
                status=InspectionStatus.PARTIAL,
                platform_adapter=inspector.adapter_name,
                discovered_windows=len(scan.windows),
                discovered_widgets=scan.total_widgets,
                limitations=scan.limitations,
            ),
        )
        serialized = json.loads(context.model_dump_json())
        self.assertEqual(serialized["application"]["framework"], "Qt")
        self.assertEqual(serialized["inspection"]["discovered_widgets"], 5)

    def test_enforces_depth_and_widget_limits_and_handles_empty_tree(self) -> None:
        # Empty tree
        empty_inspector = _MockInspector("windows_uia", [])
        empty_scan = WidgetScanner().scan_application(empty_inspector)
        self.assertEqual(empty_scan.windows, [])
        self.assertEqual(empty_scan.total_widgets, 0)
        self.assertTrue(
            any("no discoverable top-level windows" in msg for msg in empty_scan.limitations)
        )

        # Deep nesting hits max_depth
        leaf = _MockNode(props={"native_id": "d3", "control_type": "Button", "name": "Deep"})
        mid = _MockNode(props={"native_id": "d2", "control_type": "Panel"}, children=[leaf])
        top = _MockNode(props={"native_id": "d1", "control_type": "Panel"}, children=[mid])
        win = _MockNode(props={"native_id": "w1", "title": "Deep Window"}, children=[top])

        limited_scan = WidgetScanner(max_depth=2).scan_application(
            _MockInspector("windows_uia", [win])
        )
        self.assertEqual(limited_scan.total_widgets, 2)
        self.assertTrue(
            any("Reached max widget traversal depth" in msg for msg in limited_scan.limitations)
        )


if __name__ == "__main__":
    unittest.main()
