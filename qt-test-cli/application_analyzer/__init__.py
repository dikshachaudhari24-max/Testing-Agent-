"""Cross-platform Application Analyzer package for DNA (Developer's Nap Assistant)."""

from application_analyzer.application_loader import (
    ApplicationLoader,
    BinaryFormat,
    LaunchedProcess,
    ProcessInfo,
    ValidatedApplication,
)
from application_analyzer.discovery import (
    PropertyExtractor,
    ScanResult,
    WidgetScanner,
)
from application_analyzer.errors import (
    ApplicationAnalyzerError,
    ApplicationLaunchError,
    ApplicationProcessError,
    ApplicationTimeoutError,
    ApplicationValidationError,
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
from application_analyzer.models import (
    ApplicationContext,
    ApplicationMetadata,
    ApplicationWindow,
    BoundingBox,
    InspectionReport,
    InspectionStatus,
    Widget,
    WidgetProperties,
)
from application_analyzer.platform_detector import (
    InspectionCapability,
    OSType,
    PlatformDetector,
    PlatformInfo,
)

__all__ = [
    "ApplicationAnalyzerError",
    "ApplicationContext",
    "ApplicationLaunchError",
    "ApplicationLoader",
    "ApplicationMetadata",
    "ApplicationProcessError",
    "ApplicationTimeoutError",
    "ApplicationValidationError",
    "ApplicationWindow",
    "BaseInspector",
    "BinaryFormat",
    "BoundingBox",
    "InspectionCapability",
    "InspectionError",
    "InspectionReport",
    "InspectionStatus",
    "InspectorFactory",
    "InspectorUnavailableError",
    "LaunchedProcess",
    "LinuxATSPIInspector",
    "OSType",
    "PlatformDetector",
    "PlatformInfo",
    "ProcessInfo",
    "PropertyExtractor",
    "ScanResult",
    "UnsupportedPlatformError",
    "ValidatedApplication",
    "Widget",
    "WidgetProperties",
    "WidgetScanner",
    "WindowsUIAInspector",
]
