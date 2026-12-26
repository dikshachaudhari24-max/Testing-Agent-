"""Unit tests for InspectorFactory, WindowsUIAInspector, and LinuxATSPIInspector."""

from __future__ import annotations

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from application_analyzer.errors import (
    InspectionError,
    InspectorUnavailableError,
    UnsupportedPlatformError,
)
from application_analyzer.inspectors import (
    BaseInspector,
    InspectorFactory,
    LinuxATSPIInspector,
    WindowsUIAInspector,
)
from application_analyzer.platform_detector import OSType, PlatformInfo


def _make_platform(os_family: OSType, os_name: str, distribution: str | None = None) -> PlatformInfo:
    return PlatformInfo(
        os_family=os_family,
        os_name=os_name,
        os_version="1.0",
        distribution=distribution,
        distribution_version="24.04" if distribution else None,
        architecture="x86_64",
        python_version="3.13.0",
    )


class _FakeRect:
    def __init__(self, left: int, top: int, right: int, bottom: int) -> None:
        self.left = left
        self.top = top
        self.right = right
        self.bottom = bottom


class _FakeUIANode:
    """Mock pywinauto UIA wrapper supporting partial/failing property simulation."""

    def __init__(
        self,
        *,
        runtime_id: tuple[int, ...],
        control_type: str | None = "Button",
        name: str | None = "",
        window_text: str | None = None,
        value: str | None = None,
        automation_id: str | None = None,
        class_name: str | None = "QPushButton",
        enabled: bool | None = True,
        visible: bool | None = True,
        active: bool | None = None,
        rect: _FakeRect | None = None,
        patterns: tuple[str, ...] = (),
        children: list[_FakeUIANode] | None = None,
        fail_children: bool = False,
        fail_enabled: bool = False,
        framework_id: str | None = "Qt",
    ) -> None:
        self.element_info = SimpleNamespace(
            runtime_id=runtime_id,
            control_type=control_type,
            name=name,
            automation_id=automation_id,
            class_name=class_name,
            enabled=enabled,
            visible=visible,
            rectangle=rect,
            framework_id=framework_id,
        )
        self._window_text = window_text
        self._enabled = enabled
        self._visible = visible
        self._active = active
        self._children = children or []
        self._fail_children = fail_children
        self._fail_enabled = fail_enabled

        if value is not None:
            self.iface_value = SimpleNamespace(CurrentValue=value)
        for pattern_attr in patterns:
            if not hasattr(self, pattern_attr):
                setattr(self, pattern_attr, object())

    def window_text(self) -> str | None:
        return self._window_text

    def is_enabled(self) -> bool | None:
        if self._fail_enabled:
            raise RuntimeError("UIA COM timeout")
        return self._enabled

    def is_visible(self) -> bool | None:
        return self._visible

    def is_active(self) -> bool | None:
        return self._active

    def children(self) -> list[_FakeUIANode]:
        if self._fail_children:
            raise RuntimeError("Element disconnected")
        return list(self._children)


class _FakeATSPINode:
    """Mock pyatspi Accessible object completely independent of Windows."""

    def __init__(
        self,
        *,
        path: str,
        role_name: str | None = "push button",
        name: str | None = "",
        text: str | None = None,
        value: float | None = None,
        states: tuple[str, ...] = ("STATE_ENABLED", "STATE_VISIBLE", "STATE_SHOWING"),
        extents: tuple[int, int, int, int] | None = (10, 20, 100, 30),
        actions: tuple[str, ...] = (),
        editable: bool = False,
        attributes: list[str] | None = None,
        children: list[_FakeATSPINode] | None = None,
        pid: int | None = None,
        fail_child_index: int | None = None,
    ) -> None:
        self.path = path
        self._role_name = role_name
        self.name = name
        self._text = text
        self._value = value
        self._states = states
        self._extents = extents
        self._actions = actions
        self._editable = editable
        self._attributes = attributes or []
        self._children = children or []
        self._pid = pid
        self._fail_child_index = fail_child_index

    @property
    def childCount(self) -> int:
        return len(self._children)

    def getChildAtIndex(self, index: int) -> _FakeATSPINode:
        if self._fail_child_index == index:
            raise RuntimeError("AT-SPI IPC error")
        return self._children[index]

    def get_process_id(self) -> int:
        if self._pid is None:
            raise RuntimeError("Not an application node")
        return self._pid

    def getRoleName(self) -> str | None:
        return self._role_name

    def getState(self) -> SimpleNamespace:
        return SimpleNamespace(getStates=lambda: list(self._states))

    def getAttributes(self) -> list[str]:
        return list(self._attributes)

    def queryText(self) -> SimpleNamespace | None:
        if self._text is None:
            return None
        text_val = self._text
        return SimpleNamespace(
            characterCount=len(text_val),
            getText=lambda start, end: text_val[start:end],
        )

    def queryEditableText(self) -> object | None:
        return object() if self._editable else None

    def queryValue(self) -> SimpleNamespace | None:
        if self._value is None:
            return None
        return SimpleNamespace(currentValue=self._value)

    def queryAction(self) -> SimpleNamespace | None:
        if not self._actions:
            return None
        actions = self._actions
        return SimpleNamespace(
            nActions=len(actions),
            getName=lambda i: actions[i],
        )

    def queryComponent(self) -> SimpleNamespace | None:
        if self._extents is None:
            return None
        x, y, w, h = self._extents
        return SimpleNamespace(
            getExtents=lambda _coord: SimpleNamespace(x=x, y=y, width=w, height=h)
        )


class InspectorFactoryTests(unittest.TestCase):
    def test_selects_windows_and_linux_adapters_by_platform(self) -> None:
        win_inspector = InspectorFactory.create(_make_platform(OSType.WINDOWS, "Windows"))
        self.assertIsInstance(win_inspector, WindowsUIAInspector)
        self.assertEqual(win_inspector.adapter_name, "windows_uia")

        ubuntu_inspector = InspectorFactory.create(
            _make_platform(OSType.LINUX, "Ubuntu", distribution="Ubuntu")
        )
        self.assertIsInstance(ubuntu_inspector, LinuxATSPIInspector)
        self.assertEqual(ubuntu_inspector.adapter_name, "linux_atspi")

    def test_rejects_unsupported_platform(self) -> None:
        with self.assertRaises(UnsupportedPlatformError):
            InspectorFactory.create(_make_platform(OSType.UNKNOWN, "UnknownOS"))

    def test_supports_registering_future_qt_native_adapter(self) -> None:
        class _DummyQtNativeInspector(BaseInspector):
            @property
            def adapter_name(self) -> str:
                return "qt_native"

            def connect(self, target, *, timeout_seconds: float = 10.0) -> None:
                self._connected = True

            def get_windows(self):
                return []

            def get_children(self, node):
                return []

            def get_window_properties(self, window):
                return {}

            def get_widget_properties(self, widget):
                return {}

            def disconnect(self) -> None:
                self._connected = False

        InspectorFactory.register_adapter("qt_native", _DummyQtNativeInspector)
        try:
            adapter = InspectorFactory.create(
                _make_platform(OSType.LINUX, "Ubuntu", distribution="Ubuntu"),
                preferred_adapter="qt_native",
            )
            self.assertIsInstance(adapter, _DummyQtNativeInspector)
            self.assertIn("qt_native", InspectorFactory.registered_adapters())
        finally:
            InspectorFactory._registry.pop("qt_native", None)


class WindowsUIAInspectorTests(unittest.TestCase):
    def test_connect_discovers_windows_and_reads_partial_widget_properties(self) -> None:
        empty_input = _FakeUIANode(
            runtime_id=(42, 1, 2),
            control_type="Edit",
            name="Search Query",
            value="",
            automation_id="searchLineEdit",
            class_name="QLineEdit",
            rect=_FakeRect(10, 20, 210, 48),
            patterns=("iface_value",),
        )
        partial_widget = _FakeUIANode(
            runtime_id=(42, 1, 3),
            control_type="Custom",
            name=None,
            window_text=None,
            value=None,
            automation_id=None,
            enabled=None,
            visible=True,
            rect=None,
            fail_enabled=True,
            fail_children=True,
        )
        main_window = _FakeUIANode(
            runtime_id=(42, 1),
            control_type="Window",
            name="Inventory Manager",
            window_text="Inventory Manager",
            class_name="QMainWindow",
            active=True,
            rect=_FakeRect(0, 0, 800, 600),
            children=[empty_input, partial_widget],
        )

        class _FakeApp:
            def __init__(self, backend: str) -> None:
                self.backend = backend

            def connect(self, process: int, timeout: float) -> _FakeApp:
                self.pid = process
                return self

            def windows(self) -> list[_FakeUIANode]:
                return [main_window]

        class _FakeDesktop:
            def __init__(self, backend: str) -> None:
                self.backend = backend

            def windows(self, process: int) -> list[_FakeUIANode]:
                return [main_window]  # Duplicate to verify deduplication

        inspector = WindowsUIAInspector(
            application_cls=_FakeApp,
            desktop_cls=_FakeDesktop,
            sleep_fn=lambda _s: None,
        )
        with inspector:
            inspector.connect(4321, timeout_seconds=0.1)
            windows = inspector.get_windows()
            self.assertEqual(len(windows), 1)

            win_props = inspector.get_window_properties(windows[0])
            self.assertEqual(win_props["title"], "Inventory Manager")
            self.assertEqual(win_props["bounding_box"]["width"], 800)

            children = inspector.get_children(windows[0])
            self.assertEqual(len(children), 2)

            # Empty text string must be preserved (not treated as unavailable)
            input_props = inspector.get_widget_properties(children[0])
            self.assertEqual(input_props["text"], "")
            self.assertNotIn("text", input_props["unavailable_properties"])
            self.assertEqual(input_props["automation_id"], "searchLineEdit")
            self.assertIn("Value", input_props["supported_patterns"])

            # Partially exposed control must record unavailable fields honestly
            partial_props = inspector.get_widget_properties(children[1])
            self.assertIsNone(partial_props["name"])
            self.assertIsNone(partial_props["text"])
            self.assertIsNone(partial_props["bounding_box"])
            self.assertIn("name", partial_props["unavailable_properties"])
            self.assertIn("text", partial_props["unavailable_properties"])
            self.assertIn("bounding_box", partial_props["unavailable_properties"])

            # Inaccessible subtree records limitation rather than crashing
            self.assertEqual(inspector.get_children(children[1]), [])
            self.assertTrue(
                any("inaccessible UIA subtree" in msg for msg in inspector.get_limitations())
            )

        self.assertFalse(inspector.is_connected)

    def test_missing_pywinauto_raises_inspector_unavailable_error(self) -> None:
        inspector = WindowsUIAInspector()
        with patch(
            "application_analyzer.inspectors.windows_inspector._import_pywinauto",
            side_effect=InspectorUnavailableError("pywinauto missing"),
        ):
            with self.assertRaises(InspectorUnavailableError):
                inspector.connect(1000)


class LinuxATSPIInspectorTests(unittest.TestCase):
    def test_connect_discovers_windows_and_extracts_atspi_properties(self) -> None:
        submit_btn = _FakeATSPINode(
            path="/org/a11y/atspi/accessible/10",
            role_name="push button",
            name="Save Profile",
            actions=("press",),
            attributes=["id:saveProfileBtn", "class:QPushButton"],
            extents=(50, 200, 120, 32),
        )
        name_field = _FakeATSPINode(
            path="/org/a11y/atspi/accessible/11",
            role_name="text",
            name="Display Name",
            text="",
            editable=True,
            states=("STATE_ENABLED", "STATE_VISIBLE", "STATE_SHOWING", "STATE_EDITABLE"),
            attributes=["object-name:displayNameEdit"],
        )
        frame = _FakeATSPINode(
            path="/org/a11y/atspi/accessible/2",
            role_name="frame",
            name="Profile Settings",
            states=("STATE_ENABLED", "STATE_VISIBLE", "STATE_SHOWING", "STATE_ACTIVE"),
            extents=(0, 0, 640, 480),
            children=[submit_btn, name_field],
        )
        app_node = _FakeATSPINode(
            path="/org/a11y/atspi/accessible/1",
            role_name="application",
            name="profile_editor",
            pid=7777,
            children=[frame],
        )
        desktop = _FakeATSPINode(
            path="/org/a11y/atspi/accessible/0",
            role_name="desktop frame",
            name="main",
            children=[app_node],
        )
        fake_pyatspi = SimpleNamespace(
            DESKTOP_COORDS=0,
            Registry=SimpleNamespace(getDesktop=lambda _idx: desktop),
        )

        inspector = LinuxATSPIInspector(
            pyatspi_module=fake_pyatspi,
            sleep_fn=lambda _s: None,
        )
        with inspector:
            inspector.connect(7777, timeout_seconds=0.1)
            windows = inspector.get_windows()
            self.assertEqual(len(windows), 1)
            win_props = inspector.get_window_properties(windows[0])
            self.assertEqual(win_props["title"], "Profile Settings")
            self.assertTrue(win_props["is_active"])

            children = inspector.get_children(windows[0])
            self.assertEqual(len(children), 2)

            btn_props = inspector.get_widget_properties(children[0])
            self.assertEqual(btn_props["control_type"], "push button")
            self.assertEqual(btn_props["automation_id"], "saveProfileBtn")
            self.assertIn("Action:press", btn_props["supported_patterns"])
            self.assertIsNone(btn_props["text"])
            self.assertIn("text", btn_props["unavailable_properties"])

            field_props = inspector.get_widget_properties(children[1])
            self.assertEqual(field_props["text"], "")
            self.assertNotIn("text", field_props["unavailable_properties"])
            self.assertIn("EditableText", field_props["supported_patterns"])

    def test_handles_unavailable_atspi_service_and_unregistered_process(self) -> None:
        # AT-SPI daemon failure
        broken_pyatspi = SimpleNamespace(
            Registry=SimpleNamespace(
                getDesktop=lambda _idx: (_ for _ in ()).throw(RuntimeError("D-Bus down"))
            )
        )
        broken_inspector = LinuxATSPIInspector(pyatspi_module=broken_pyatspi)
        with self.assertRaisesRegex(InspectorUnavailableError, "AT-SPI accessibility service"):
            broken_inspector.connect(1234)

        # Process never registers on AT-SPI bus
        empty_desktop = _FakeATSPINode(path="/desktop", role_name="desktop", children=[])
        quiet_pyatspi = SimpleNamespace(
            DESKTOP_COORDS=0,
            Registry=SimpleNamespace(getDesktop=lambda _idx: empty_desktop),
        )
        quiet_inspector = LinuxATSPIInspector(
            pyatspi_module=quiet_pyatspi,
            poll_interval_seconds=0.01,
            sleep_fn=lambda _s: None,
        )
        quiet_inspector.connect(9999, timeout_seconds=0.0)
        self.assertEqual(quiet_inspector.get_windows(), [])
        self.assertTrue(
            any("did not register on the AT-SPI bus" in msg for msg in quiet_inspector.get_limitations())
        )

    def test_get_windows_requires_connection(self) -> None:
        inspector = LinuxATSPIInspector()
        with self.assertRaises(InspectionError):
            inspector.get_windows()


if __name__ == "__main__":
    unittest.main()
