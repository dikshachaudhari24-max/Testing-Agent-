"""Generic recursive accessibility tree scanner for Qt desktop applications."""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
from typing import Any

from application_analyzer.discovery.property_extractor import PropertyExtractor
from application_analyzer.inspectors.base_inspector import BaseInspector
from application_analyzer.models.application_schema import (
    ApplicationWindow,
    Widget,
)

logger = logging.getLogger(__name__)


@dataclass
class ScanResult:
    """Result of scanning all accessible windows and nested widgets of an application."""

    windows: list[ApplicationWindow] = field(default_factory=list)
    total_widgets: int = 0
    limitations: list[str] = field(default_factory=list)


class WidgetScanner:
    """Platform-agnostic recursive widget discovery over any BaseInspector."""

    def __init__(
        self,
        *,
        property_extractor: PropertyExtractor | None = None,
        max_depth: int = 25,
        max_widgets_per_window: int = 2000,
    ) -> None:
        if max_depth < 1:
            raise ValueError("max_depth must be at least 1.")
        if max_widgets_per_window < 1:
            raise ValueError("max_widgets_per_window must be at least 1.")

        self._property_extractor = property_extractor or PropertyExtractor()
        self._max_depth = max_depth
        self._max_widgets_per_window = max_widgets_per_window

    def scan_application(self, inspector: BaseInspector) -> ScanResult:
        """Discover all accessible windows and recursively scan every nested widget."""
        limitations: list[str] = list(inspector.get_limitations())

        try:
            raw_windows = inspector.get_windows()
        except Exception as error:
            limitations.append(f"Failed to retrieve top-level windows: {error}")
            return ScanResult(windows=[], total_widgets=0, limitations=limitations)

        if not raw_windows:
            limitations.append(
                "Accessibility tree contained no discoverable top-level windows."
            )
            return ScanResult(
                windows=[],
                total_widgets=0,
                limitations=self._dedupe_messages(limitations),
            )

        windows: list[ApplicationWindow] = []
        seen_window_keys: set[str] = set()
        widget_counter = 0

        for window_node in raw_windows:
            try:
                raw_win_props = inspector.get_window_properties(window_node)
            except Exception as error:
                limitations.append(f"Skipped unreadable top-level window: {error}")
                continue

            win_dedupe_key = self._node_identity_key(window_node, raw_win_props)
            if win_dedupe_key in seen_window_keys:
                continue
            seen_window_keys.add(win_dedupe_key)

            window_id = f"window_{len(windows) + 1}"
            widgets, widget_counter = self._scan_window_tree(
                inspector=inspector,
                window_node=window_node,
                window_id=window_id,
                window_identity_key=win_dedupe_key,
                widget_counter=widget_counter,
                limitations=limitations,
            )

            window_model = self._property_extractor.extract_window(
                window_id=window_id,
                raw_properties=raw_win_props,
                widgets=widgets,
            )
            windows.append(window_model)

        # Merge any new limitations recorded by the inspector during traversal.
        limitations.extend(inspector.get_limitations())
        total_widgets = sum(len(win.widgets) for win in windows)

        logger.info(
            "Widget scan finished via %s: windows=%d widgets=%d limitations=%d",
            inspector.adapter_name,
            len(windows),
            total_widgets,
            len(limitations),
        )

        return ScanResult(
            windows=windows,
            total_widgets=total_widgets,
            limitations=self._dedupe_messages(limitations),
        )

    def _scan_window_tree(
        self,
        *,
        inspector: BaseInspector,
        window_node: Any,
        window_id: str,
        window_identity_key: str,
        widget_counter: int,
        limitations: list[str],
    ) -> tuple[list[Widget], int]:
        """Recursively walk a single window's accessibility subtree."""
        discovered: list[Widget] = []
        widgets_by_id: dict[str, Widget] = {}
        seen_keys: set[str] = {window_identity_key}
        window_widget_count = 0
        limit_recorded = False

        def _visit_children(
            parent_node: Any,
            parent_id: str,
            parent_path: str,
            depth: int,
        ) -> None:
            nonlocal widget_counter, window_widget_count, limit_recorded

            if depth > self._max_depth:
                limitations.append(
                    f"Reached max widget traversal depth ({self._max_depth}) under '{parent_path}'."
                )
                return

            try:
                children = (
                    inspector.discover_widgets(parent_node)
                    if depth == 1
                    else inspector.get_children(parent_node)
                )
            except Exception as error:
                limitations.append(
                    f"Could not read child widgets under '{parent_path}': {error}"
                )
                return

            sibling_type_counts: dict[str, int] = {}

            for child_node in children:
                if child_node is None:
                    continue

                if window_widget_count >= self._max_widgets_per_window:
                    if not limit_recorded:
                        limitations.append(
                            f"Reached max widgets per window ({self._max_widgets_per_window}) "
                            f"in '{window_id}'; remaining widgets were truncated."
                        )
                        limit_recorded = True
                    return

                try:
                    raw_props = inspector.get_widget_properties(child_node)
                except Exception as error:
                    limitations.append(
                        f"Skipped inaccessible or unsupported widget under '{parent_path}': {error}"
                    )
                    continue

                identity_key = self._node_identity_key(child_node, raw_props)
                if identity_key in seen_keys:
                    continue
                seen_keys.add(identity_key)

                widget_counter += 1
                window_widget_count += 1
                widget_id = f"widget_{widget_counter}"

                provisional_type = str(raw_props.get("control_type") or "Widget")
                type_index = sibling_type_counts.get(provisional_type, 0)
                sibling_type_counts[provisional_type] = type_index + 1
                tree_path = f"{parent_path}/{provisional_type}[{type_index}]"

                widget = self._property_extractor.extract_widget(
                    widget_id=widget_id,
                    parent_id=parent_id,
                    raw_properties=raw_props,
                    tree_path=tree_path,
                )

                discovered.append(widget)
                widgets_by_id[widget_id] = widget
                if parent_id in widgets_by_id:
                    widgets_by_id[parent_id].children_ids.append(widget_id)

                _visit_children(
                    parent_node=child_node,
                    parent_id=widget_id,
                    parent_path=tree_path,
                    depth=depth + 1,
                )

        _visit_children(
            parent_node=window_node,
            parent_id=window_id,
            parent_path=window_id,
            depth=1,
        )
        return discovered, widget_counter

    @staticmethod
    def _node_identity_key(node: Any, raw_properties: dict[str, Any]) -> str:
        native_id = raw_properties.get("native_id")
        if native_id:
            return f"native:{native_id}"
        return f"obj:{id(node)}"

    @staticmethod
    def _dedupe_messages(messages: list[str]) -> list[str]:
        return list(dict.fromkeys(msg for msg in messages if msg))
