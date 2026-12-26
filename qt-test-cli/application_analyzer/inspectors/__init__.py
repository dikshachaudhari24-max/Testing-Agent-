"""Platform Inspector Factory implementing the Platform Adapter Pattern."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from application_analyzer.errors import (
    InspectorUnavailableError,
    UnsupportedPlatformError,
)
from application_analyzer.inspectors.base_inspector import BaseInspector
from application_analyzer.inspectors.linux_inspector import LinuxATSPIInspector
from application_analyzer.inspectors.windows_inspector import WindowsUIAInspector
from application_analyzer.platform_detector import (
    OSType,
    PlatformDetector,
    PlatformInfo,
)

InspectorConstructor = Callable[..., BaseInspector]


class InspectorFactory:
    """Selects and instantiates the appropriate platform UI inspector adapter.

    New adapters (such as a future Qt-native introspection adapter) can be
    registered dynamically via ``InspectorFactory.register_adapter()`` without
    modifying the core analyzer.
    """

    _registry: dict[str, InspectorConstructor] = {
        "windows_uia": WindowsUIAInspector,
        "linux_atspi": LinuxATSPIInspector,
    }

    @classmethod
    def register_adapter(
        cls,
        adapter_name: str,
        constructor: InspectorConstructor,
    ) -> None:
        """Register an inspector constructor (e.g. a future 'qt_native' adapter)."""
        if not adapter_name or not adapter_name.strip():
            raise ValueError("adapter_name cannot be empty.")
        cls._registry[adapter_name.strip()] = constructor

    @classmethod
    def registered_adapters(cls) -> tuple[str, ...]:
        """Return the names of all registered inspector adapters."""
        return tuple(cls._registry.keys())

    @classmethod
    def create(
        cls,
        platform_info: PlatformInfo | None = None,
        *,
        preferred_adapter: str | None = None,
        **adapter_kwargs: Any,
    ) -> BaseInspector:
        """Create the right BaseInspector for the host platform or explicit override."""
        info = platform_info or PlatformDetector().detect()

        if preferred_adapter is not None:
            constructor = cls._registry.get(preferred_adapter)
            if constructor is None:
                raise InspectorUnavailableError(
                    f"Requested inspector adapter '{preferred_adapter}' is not registered. "
                    f"Registered adapters: {', '.join(cls._registry)}"
                )
            return constructor(**adapter_kwargs)

        if info.os_family == OSType.WINDOWS:
            return cls._registry["windows_uia"](**adapter_kwargs)

        if info.os_family == OSType.LINUX:
            return cls._registry["linux_atspi"](**adapter_kwargs)

        raise UnsupportedPlatformError(
            f"No UI inspection adapter is available for unsupported platform '{info.os_name}'."
        )


__all__ = [
    "BaseInspector",
    "InspectorFactory",
    "LinuxATSPIInspector",
    "WindowsUIAInspector",
]
