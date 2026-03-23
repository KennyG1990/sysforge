"""OS version detection and feature gating."""

import platform
import sys


def get_windows_version() -> tuple[int, int, int]:
    """
    Get the Windows version as (major, minor, build).

    Returns:
        Tuple of (major, minor, build) integers.
        Example: (10, 0, 19045) for Windows 10 22H2.
    """
    ver = platform.version().split(".")
    try:
        return (int(ver[0]), int(ver[1]), int(ver[2]))
    except (IndexError, ValueError):
        return (0, 0, 0)


def get_windows_edition() -> str:
    """Get the Windows edition string (e.g., 'Windows-10-10.0.19045-SP0')."""
    return platform.platform()


def is_windows() -> bool:
    """Check if the current OS is Windows."""
    return sys.platform == "win32"


def require_windows() -> None:
    """Exit with error if not running on Windows."""
    if not is_windows():
        print("[!] SysForge only supports Windows.")
        sys.exit(1)


def is_windows_10_or_later() -> bool:
    """Check if running Windows 10 or later."""
    major, _, _ = get_windows_version()
    return major >= 10


def supports_prefetch() -> bool:
    """Prefetch cleanup requires admin on all supported Windows versions."""
    return is_windows()


def supports_delivery_optimization() -> bool:
    """Delivery Optimization exists on Windows 10+."""
    return is_windows_10_or_later()


def get_system_summary() -> dict[str, str]:
    """Get a summary of the current system for reports."""
    return {
        "platform": platform.platform(),
        "architecture": platform.architecture()[0],
        "processor": platform.processor(),
        "python_version": platform.python_version(),
        "hostname": platform.node(),
    }
