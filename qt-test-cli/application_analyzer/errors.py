"""Domain exceptions for the cross-platform Application Analyzer."""

from __future__ import annotations


class ApplicationAnalyzerError(Exception):
    """Base exception for all Application Analyzer failures."""


class UnsupportedPlatformError(ApplicationAnalyzerError):
    """Raised when the host operating system is not supported for analysis."""


class ApplicationValidationError(ApplicationAnalyzerError):
    """Raised when a target application path, format, or permission check fails."""


class ApplicationLaunchError(ApplicationAnalyzerError):
    """Raised when launching or initializing the target application fails."""


class ApplicationTimeoutError(ApplicationAnalyzerError):
    """Raised when an application lifecycle operation exceeds its timeout."""


class ApplicationProcessError(ApplicationAnalyzerError):
    """Raised when monitoring or terminating a target application process fails."""
