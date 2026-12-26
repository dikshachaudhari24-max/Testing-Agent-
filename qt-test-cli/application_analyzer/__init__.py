"""Cross-platform Application Analyzer package for DNA (Developer's Nap Assistant)."""

from application_analyzer.application_loader import (
    ApplicationLoader,
    BinaryFormat,
    LaunchedProcess,
    ProcessInfo,
    ValidatedApplication,
)
from application_analyzer.errors import (
    ApplicationAnalyzerError,
    ApplicationLaunchError,
    ApplicationProcessError,
    ApplicationTimeoutError,
    ApplicationValidationError,
    UnsupportedPlatformError,
)
from application_analyzer.platform_detector import (
    InspectionCapability,
    OSType,
    PlatformDetector,
    PlatformInfo,
)

__all__ = [
    "ApplicationAnalyzerError",
    "ApplicationLaunchError",
    "ApplicationLoader",
    "ApplicationProcessError",
    "ApplicationTimeoutError",
    "ApplicationValidationError",
    "BinaryFormat",
    "InspectionCapability",
    "LaunchedProcess",
    "OSType",
    "PlatformDetector",
    "PlatformInfo",
    "UnsupportedPlatformError",
    "ValidatedApplication",
]
