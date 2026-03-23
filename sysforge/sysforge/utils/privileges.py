"""UAC privilege detection and elevation utilities."""

import ctypes
import sys
import os


def is_admin() -> bool:
    """Check if the current process has administrator privileges."""
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except (AttributeError, OSError):
        return False


def require_admin(reason: str = "") -> bool:
    """
    Check for admin privileges and provide guidance if missing.

    Args:
        reason: Human-readable explanation of why admin is needed.

    Returns:
        True if running as admin, False otherwise.
    """
    if is_admin():
        return True

    msg = "Administrator privileges required"
    if reason:
        msg += f": {reason}"
    return False


def elevate_and_rerun() -> None:
    """
    Re-launch the current script with administrator privileges via UAC prompt.
    The current process will exit after launching the elevated one.
    """
    if is_admin():
        return

    script = os.path.abspath(sys.argv[0])
    params = " ".join(f'"{arg}"' for arg in sys.argv[1:])

    try:
        ctypes.windll.shell32.ShellExecuteW(
            None,  # hwnd
            "runas",  # operation — triggers UAC
            sys.executable,  # executable
            f'"{script}" {params}',  # parameters
            None,  # working directory
            1,  # SW_SHOWNORMAL
        )
        sys.exit(0)
    except OSError as e:
        print(f"[!] Failed to elevate: {e}")
        sys.exit(1)
