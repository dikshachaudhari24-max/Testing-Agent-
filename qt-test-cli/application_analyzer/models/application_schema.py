"""Canonical cross-platform Pydantic schema for discovered Qt applications."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class InspectionStatus(str, Enum):
    """Outcome state of UI inspection."""

    COMPLETED = "completed"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"
    FAILED = "failed"


class BoundingBox(BaseModel):
    """Screen-coordinate bounding rectangle for a window or widget."""

    model_config = ConfigDict(extra="forbid")

    left: int
    top: int
    right: int
    bottom: int
    width: int = Field(ge=0)
    height: int = Field(ge=0)

    @classmethod
    def from_bounds(cls, left: int, top: int, right: int, bottom: int) -> BoundingBox:
        return cls(
            left=left,
            top=top,
            right=right,
            bottom=bottom,
            width=max(0, right - left),
            height=max(0, bottom - top),
        )


class WidgetProperties(BaseModel):
    """Detailed standardized accessibility properties for a discovered widget.

    Note on empty vs. unavailable values:
    - An empty string (``""``) indicates the property was read and is genuinely empty.
    - ``None`` together with the field name in ``unavailable_properties`` indicates
      the control did not expose that property or reading it failed.
    """

    model_config = ConfigDict(extra="forbid")

    native_type: str | None = None
    automation_id: str | None = None
    class_name: str | None = None
    tree_path: str | None = None
    supported_patterns: list[str] = Field(default_factory=list)
    states: list[str] = Field(default_factory=list)
    accessibility_metadata: dict[str, Any] = Field(default_factory=dict)
    unavailable_properties: list[str] = Field(default_factory=list)


class Widget(BaseModel):
    """Platform-independent representation of a discovered UI widget."""

    model_config = ConfigDict(extra="forbid")

    widget_id: str
    type: str
    name: str | None = None
    text: str | None = None
    enabled: bool | None = None
    visible: bool | None = None
    parent_id: str
    children_ids: list[str] = Field(default_factory=list)
    bounding_box: BoundingBox | None = None
    capabilities: list[str] = Field(default_factory=list)
    properties: WidgetProperties = Field(default_factory=WidgetProperties)


class ApplicationWindow(BaseModel):
    """Platform-independent representation of a top-level application window."""

    model_config = ConfigDict(extra="forbid")

    window_id: str
    title: str | None = None
    class_name: str | None = None
    is_active: bool | None = None
    enabled: bool | None = None
    visible: bool | None = None
    bounding_box: BoundingBox | None = None
    widgets: list[Widget] = Field(default_factory=list)
    unavailable_properties: list[str] = Field(default_factory=list)


class ApplicationMetadata(BaseModel):
    """Static and runtime metadata discovered for the target application."""

    model_config = ConfigDict(extra="forbid")

    name: str
    executable_path: str
    platform: str
    os_family: str = "unknown"
    os_version: str = "unknown"
    distribution: str | None = None
    architecture: str = "unknown"
    binary_format: str = "unknown"
    framework: str = "unknown"
    qt_version: str = "unknown"
    qt_evidence: list[str] = Field(default_factory=list)
    process_id: int | None = None
    dependencies: list[str] = Field(default_factory=list)
    binary_metadata: dict[str, Any] = Field(default_factory=dict)
    process_info: dict[str, Any] = Field(default_factory=dict)


class InspectionReport(BaseModel):
    """Diagnostics, coverage counts, and honest limitations for an inspection run."""

    model_config = ConfigDict(extra="forbid")

    status: InspectionStatus
    platform_adapter: str
    discovered_windows: int = Field(default=0, ge=0)
    discovered_widgets: int = Field(default=0, ge=0)
    limitations: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    duration_ms: int | None = Field(default=None, ge=0)


class ApplicationContext(BaseModel):
    """Top-level platform-independent JSON schema consumed by downstream DNA stages."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1.0"
    generated_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    application: ApplicationMetadata
    windows: list[ApplicationWindow] = Field(default_factory=list)
    inspection: InspectionReport
