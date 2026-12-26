"""Automatic host operating system, architecture, and capability detection."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import Enum
import importlib.util
import logging
import os
from pathlib import Path
import platform
import sys
from typing import Any

logger = logging.getLogger(__name__)


class OSType(str, Enum):
    """Normalized operating system families supported by the analyzer."""

    WINDOWS = "windows"
    LINUX = "linux"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class InspectionCapability:
    """Describes whether a UI inspection backend is available on this host."""

    name: str
    available: bool
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "available": self.available,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class PlatformInfo:
    """Standardized host platform and inspection capability metadata."""

    os_family: OSType
    os_name: str
    os_version: str
    distribution: str | None
    distribution_version: str | None
    architecture: str
    python_version: str
    capabilities: tuple[InspectionCapability, ...] = field(default_factory=tuple)

    @property
    def is_windows(self) -> bool:
        return self.os_family == OSType.WINDOWS

    @property
    def is_linux(self) -> bool:
        return self.os_family == OSType.LINUX

    @property
    def is_ubuntu(self) -> bool:
        if not self.is_linux or not self.distribution:
            return False
        return self.distribution.strip().lower() == "ubuntu"

    @property
    def available_adapters(self) -> tuple[str, ...]:
        return tuple(cap.name for cap in self.capabilities if cap.available)

    @property
    def preferred_adapter(self) -> str | None:
        adapters = self.available_adapters
        return adapters[0] if adapters else None

    def get_capability(self, name: str) -> InspectionCapability | None:
        for capability in self.capabilities:
            if capability.name == name:
                return capability
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "os_family": self.os_family.value,
            "os_name": self.os_name,
            "os_version": self.os_version,
            "distribution": self.distribution,
            "distribution_version": self.distribution_version,
            "is_ubuntu": self.is_ubuntu,
            "architecture": self.architecture,
            "python_version": self.python_version,
            "capabilities": [cap.to_dict() for cap in self.capabilities],
            "available_adapters": list(self.available_adapters),
            "preferred_adapter": self.preferred_adapter,
        }


def normalize_architecture(machine: str | None) -> str:
    """Normalize platform.machine() values into consistent architecture names."""
    if not machine or not machine.strip():
        return "unknown"

    normalized = machine.strip().lower()
    mapping = {
        "amd64": "x86_64",
        "x86_64": "x86_64",
        "x64": "x86_64",
        "i386": "x86",
        "i686": "x86",
        "x86": "x86",
        "aarch64": "arm64",
        "arm64": "arm64",
    }
    return mapping.get(normalized, normalized)


def parse_os_release(content: str) -> tuple[str | None, str | None]:
    """Parse Linux /etc/os-release content into (distribution_name, version)."""
    fields: dict[str, str] = {}
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        fields[key] = value

    distro_id = fields.get("ID", "").strip().lower()
    distro_name = fields.get("NAME", "").strip() or None
    distro_version = fields.get("VERSION_ID", "").strip() or None

    if distro_id == "ubuntu" or (distro_name and "ubuntu" in distro_name.lower()):
        return "Ubuntu", distro_version

    if distro_name:
        return distro_name, distro_version
    if distro_id:
        return distro_id.capitalize(), distro_version
    return None, None


def read_linux_os_release(
    os_release_path: Path = Path("/etc/os-release"),
) -> tuple[str | None, str | None]:
    """Read and parse /etc/os-release safely, returning (None, None) if unavailable."""
    try:
        if not os_release_path.is_file():
            return None, None
        content = os_release_path.read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        logger.debug("Could not read %s: %s", os_release_path, error)
        return None, None
    return parse_os_release(content)


def _default_module_available(module_name: str) -> bool:
    """Check whether a Python module can be located without importing it."""
    try:
        return importlib.util.find_spec(module_name) is not None
    except (ImportError, ValueError):
        return False


def _probe_windows_capabilities(
    module_checker: Callable[[str], bool],
) -> tuple[InspectionCapability, ...]:
    """Probe Windows UI Automation inspection capabilities."""
    has_pywinauto = module_checker("pywinauto")
    if has_pywinauto:
        uia_cap = InspectionCapability(
            name="windows_uia",
            available=True,
            reason="pywinauto UIA backend detected",
        )
    else:
        uia_cap = InspectionCapability(
            name="windows_uia",
            available=False,
            reason="pywinauto is not installed (install with: pip install pywinauto)",
        )

    qt_native_cap = InspectionCapability(
        name="qt_native",
        available=False,
        reason="Qt-native inspection adapter is reserved for future integration",
    )
    return (uia_cap, qt_native_cap)


def _probe_linux_capabilities(
    module_checker: Callable[[str], bool],
    env: Mapping[str, str],
) -> tuple[InspectionCapability, ...]:
    """Probe Linux/Ubuntu AT-SPI accessibility inspection capabilities."""
    has_pyatspi = module_checker("pyatspi")
    has_display = bool(env.get("DISPLAY") or env.get("WAYLAND_DISPLAY"))
    at_bridge_disabled = env.get("NO_AT_BRIDGE", "").strip() == "1"

    if not has_pyatspi:
        atspi_cap = InspectionCapability(
            name="linux_atspi",
            available=False,
            reason=(
                "pyatspi is not installed "
                "(on Ubuntu/Debian install: sudo apt install python3-pyatspi at-spi2-core)"
            ),
        )
    elif at_bridge_disabled:
        atspi_cap = InspectionCapability(
            name="linux_atspi",
            available=False,
            reason="AT-SPI accessibility bridge is disabled via NO_AT_BRIDGE=1",
        )
    elif not has_display:
        atspi_cap = InspectionCapability(
            name="linux_atspi",
            available=False,
            reason="No active X11/Wayland display detected (DISPLAY/WAYLAND_DISPLAY unset)",
        )
    else:
        atspi_cap = InspectionCapability(
            name="linux_atspi",
            available=True,
            reason="pyatspi and desktop display environment detected",
        )

    qt_native_cap = InspectionCapability(
        name="qt_native",
        available=False,
        reason="Qt-native inspection adapter is reserved for future integration",
    )
    return (atspi_cap, qt_native_cap)


class PlatformDetector:
    """Detects host OS (Windows, Linux, Ubuntu), architecture, and UIA/AT-SPI capabilities."""

    def __init__(
        self,
        *,
        system_fn: Callable[[], str] = platform.system,
        machine_fn: Callable[[], str] = platform.machine,
        release_fn: Callable[[], str] = platform.release,
        version_fn: Callable[[], str] = platform.version,
        os_release_path: Path = Path("/etc/os-release"),
        env: Mapping[str, str] | None = None,
        module_checker: Callable[[str], bool] = _default_module_available,
    ) -> None:
        self._system_fn = system_fn
        self._machine_fn = machine_fn
        self._release_fn = release_fn
        self._version_fn = version_fn
        self._os_release_path = os_release_path
        self._env = env if env is not None else os.environ
        self._module_checker = module_checker

    def detect(self) -> PlatformInfo:
        """Detect and return standardized information about the current host platform."""
        raw_system = (self._system_fn() or "").strip()
        system_lower = raw_system.lower()
        architecture = normalize_architecture(self._machine_fn())
        release = (self._release_fn() or "").strip()
        version = (self._version_fn() or "").strip()
        os_version = release or version or "unknown"
        python_version = (
            f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
        )

        if system_lower == "windows":
            os_family = OSType.WINDOWS
            os_name = "Windows"
            distribution: str | None = None
            distribution_version: str | None = None
            capabilities = _probe_windows_capabilities(self._module_checker)
        elif system_lower == "linux":
            os_family = OSType.LINUX
            distribution, distribution_version = read_linux_os_release(
                self._os_release_path
            )
            os_name = "Ubuntu" if (distribution and distribution.lower() == "ubuntu") else "Linux"
            capabilities = _probe_linux_capabilities(self._module_checker, self._env)
        else:
            os_family = OSType.UNKNOWN
            os_name = raw_system or "unknown"
            distribution = None
            distribution_version = None
            capabilities = ()

        info = PlatformInfo(
            os_family=os_family,
            os_name=os_name,
            os_version=os_version,
            distribution=distribution,
            distribution_version=distribution_version,
            architecture=architecture,
            python_version=python_version,
            capabilities=capabilities,
        )
        logger.info(
            "Detected platform: os=%s family=%s distro=%s arch=%s adapters=%s",
            info.os_name,
            info.os_family.value,
            info.distribution or "none",
            info.architecture,
            list(info.available_adapters),
        )
        return info
