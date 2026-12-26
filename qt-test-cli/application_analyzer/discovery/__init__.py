"""Generic widget discovery and property extraction components."""

from application_analyzer.discovery.property_extractor import (
    PropertyExtractor,
    infer_capabilities,
    normalize_widget_type,
)
from application_analyzer.discovery.widget_scanner import ScanResult, WidgetScanner

__all__ = [
    "PropertyExtractor",
    "ScanResult",
    "WidgetScanner",
    "infer_capabilities",
    "normalize_widget_type",
]
