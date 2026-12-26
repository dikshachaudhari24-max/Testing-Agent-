"""Unit tests for cross-platform OS, architecture, and capability detection."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from application_analyzer.platform_detector import (
    OSType,
    PlatformDetector,
    normalize_architecture,
    parse_os_release,
)


class PlatformDetectorTests(unittest.TestCase):
    def test_normalize_architecture_variants(self) -> None:
        self.assertEqual(normalize_architecture("AMD64"), "x86_64")
        self.assertEqual(normalize_architecture("x86_64"), "x86_64")
        self.assertEqual(normalize_architecture("aarch64"), "arm64")
        self.assertEqual(normalize_architecture("ARM64"), "arm64")
        self.assertEqual(normalize_architecture("i686"), "x86")
        self.assertEqual(normalize_architecture(""), "unknown")
        self.assertEqual(normalize_architecture(None), "unknown")

    def test_parse_os_release_detects_ubuntu(self) -> None:
        content = (
            'PRETTY_NAME="Ubuntu 22.04.4 LTS"\n'
            'NAME="Ubuntu"\n'
            'VERSION_ID="22.04"\n'
            "ID=ubuntu\n"
            "ID_LIKE=debian\n"
        )
        distro, version = parse_os_release(content)
        self.assertEqual(distro, "Ubuntu")
        self.assertEqual(version, "22.04")

    def test_parse_os_release_detects_other_linux_distro(self) -> None:
        content = 'NAME="Fedora Linux"\nVERSION_ID=40\nID=fedora\n'
        distro, version = parse_os_release(content)
        self.assertEqual(distro, "Fedora Linux")
        self.assertEqual(version, "40")

    def test_detect_windows_with_pywinauto_available(self) -> None:
        detector = PlatformDetector(
            system_fn=lambda: "Windows",
            machine_fn=lambda: "AMD64",
            release_fn=lambda: "11",
            version_fn=lambda: "10.0.22621",
            module_checker=lambda mod: mod == "pywinauto",
        )
        info = detector.detect()

        self.assertEqual(info.os_family, OSType.WINDOWS)
        self.assertEqual(info.os_name, "Windows")
        self.assertTrue(info.is_windows)
        self.assertFalse(info.is_linux)
        self.assertFalse(info.is_ubuntu)
        self.assertEqual(info.architecture, "x86_64")
        self.assertEqual(info.available_adapters, ("windows_uia",))
        self.assertEqual(info.preferred_adapter, "windows_uia")

    def test_detect_windows_without_pywinauto(self) -> None:
        detector = PlatformDetector(
            system_fn=lambda: "Windows",
            machine_fn=lambda: "AMD64",
            release_fn=lambda: "10",
            version_fn=lambda: "10.0.19045",
            module_checker=lambda _mod: False,
        )
        info = detector.detect()

        self.assertTrue(info.is_windows)
        self.assertEqual(info.available_adapters, ())
        self.assertIsNone(info.preferred_adapter)
        uia_cap = info.get_capability("windows_uia")
        self.assertIsNotNone(uia_cap)
        assert uia_cap is not None
        self.assertFalse(uia_cap.available)
        self.assertIn("pywinauto", uia_cap.reason or "")

    def test_detect_ubuntu_with_atspi_available(self) -> None:
        with TemporaryDirectory() as directory:
            os_release = Path(directory) / "os-release"
            os_release.write_text(
                'NAME="Ubuntu"\nVERSION_ID="24.04"\nID=ubuntu\n',
                encoding="utf-8",
            )
            detector = PlatformDetector(
                system_fn=lambda: "Linux",
                machine_fn=lambda: "x86_64",
                release_fn=lambda: "6.8.0-generic",
                version_fn=lambda: "#1 SMP",
                os_release_path=os_release,
                env={"DISPLAY": ":0"},
                module_checker=lambda mod: mod == "pyatspi",
            )
            info = detector.detect()

        self.assertEqual(info.os_family, OSType.LINUX)
        self.assertEqual(info.os_name, "Ubuntu")
        self.assertTrue(info.is_linux)
        self.assertTrue(info.is_ubuntu)
        self.assertEqual(info.distribution, "Ubuntu")
        self.assertEqual(info.distribution_version, "24.04")
        self.assertEqual(info.preferred_adapter, "linux_atspi")

    def test_detect_linux_atspi_unavailable_conditions(self) -> None:
        with TemporaryDirectory() as directory:
            missing_release = Path(directory) / "nonexistent-os-release"

            # Missing pyatspi
            no_pyatspi = PlatformDetector(
                system_fn=lambda: "Linux",
                machine_fn=lambda: "aarch64",
                release_fn=lambda: "6.1.0",
                os_release_path=missing_release,
                env={"DISPLAY": ":0"},
                module_checker=lambda _mod: False,
            ).detect()
            self.assertEqual(no_pyatspi.os_name, "Linux")
            self.assertFalse(no_pyatspi.is_ubuntu)
            self.assertEqual(no_pyatspi.architecture, "arm64")
            self.assertEqual(no_pyatspi.available_adapters, ())

            # Missing display server
            no_display = PlatformDetector(
                system_fn=lambda: "Linux",
                machine_fn=lambda: "x86_64",
                release_fn=lambda: "6.1.0",
                os_release_path=missing_release,
                env={},
                module_checker=lambda mod: mod == "pyatspi",
            ).detect()
            atspi_cap = no_display.get_capability("linux_atspi")
            assert atspi_cap is not None
            self.assertFalse(atspi_cap.available)
            self.assertIn("DISPLAY", atspi_cap.reason or "")

            # Accessibility bridge disabled
            bridge_off = PlatformDetector(
                system_fn=lambda: "Linux",
                machine_fn=lambda: "x86_64",
                release_fn=lambda: "6.1.0",
                os_release_path=missing_release,
                env={"WAYLAND_DISPLAY": "wayland-0", "NO_AT_BRIDGE": "1"},
                module_checker=lambda mod: mod == "pyatspi",
            ).detect()
            atspi_cap_off = bridge_off.get_capability("linux_atspi")
            assert atspi_cap_off is not None
            self.assertFalse(atspi_cap_off.available)
            self.assertIn("NO_AT_BRIDGE", atspi_cap_off.reason or "")

    def test_detect_unknown_platform(self) -> None:
        detector = PlatformDetector(
            system_fn=lambda: "FreeBSD",
            machine_fn=lambda: "amd64",
            release_fn=lambda: "14.0",
        )
        info = detector.detect()
        self.assertEqual(info.os_family, OSType.UNKNOWN)
        self.assertEqual(info.os_name, "FreeBSD")
        self.assertEqual(info.available_adapters, ())
        self.assertIsNone(info.preferred_adapter)

    def test_host_platform_detection_returns_standardized_dict(self) -> None:
        info = PlatformDetector().detect()
        payload = info.to_dict()
        self.assertIn("os_family", payload)
        self.assertIn("architecture", payload)
        self.assertIn("capabilities", payload)
        self.assertTrue(payload["python_version"])


if __name__ == "__main__":
    unittest.main()
