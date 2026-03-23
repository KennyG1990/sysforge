"""
Registry Cleaner — detects orphaned registry entries.

Only targets provably dead entries (paths to non-existent files).
No heuristic-based "optimization" or registry defrag nonsense.
"""

from __future__ import annotations

import winreg
from pathlib import Path

from sysforge.core.scanner import BaseModule, ScanReport, ScanResult
from sysforge.utils.formatting import print_info


def _check_path_exists(path_str: str) -> bool:
    """Check if a path extracted from registry actually exists on disk."""
    if not path_str:
        return True  # Empty paths aren't orphans

    # Clean up whitespace
    clean = path_str.strip()

    # Handle command lines: "C:\path\app.exe" /arg1 /arg2
    if clean.startswith('"'):
        end_quote = clean.find('"', 1)
        if end_quote > 0:
            clean = clean[1:end_quote]
        else:
            clean = clean.strip('"')
    else:
        # Take first token before space (the executable)
        clean = clean.split(" ")[0].strip('"')

    # Expand environment variables
    import os

    clean = os.path.expandvars(clean)

    # Skip obviously non-file values
    if not clean or len(clean) < 3:
        return True
    if clean.startswith("http") or clean.startswith("www"):
        return True

    try:
        return Path(clean).exists()
    except (OSError, ValueError):
        return True  # If we can't check, assume it exists (safe side)


def _scan_uninstall_entries() -> list[ScanResult]:
    """Find uninstall entries pointing to non-existent paths."""
    results = []
    key_path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"

    for hive, hive_name in [
        (winreg.HKEY_LOCAL_MACHINE, "HKLM"),
        (winreg.HKEY_CURRENT_USER, "HKCU"),
    ]:
        try:
            key = winreg.OpenKey(
                hive, key_path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY
            )
            i = 0
            while True:
                try:
                    subkey_name = winreg.EnumKey(key, i)
                    subkey_path = f"{key_path}\\{subkey_name}"

                    try:
                        subkey = winreg.OpenKey(
                            hive,
                            subkey_path,
                            0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY,
                        )

                        # Check InstallLocation
                        try:
                            install_loc, _ = winreg.QueryValueEx(
                                subkey, "InstallLocation"
                            )
                            if install_loc and not _check_path_exists(install_loc):
                                display_name = ""
                                try:
                                    display_name, _ = winreg.QueryValueEx(
                                        subkey, "DisplayName"
                                    )
                                except OSError:
                                    display_name = subkey_name

                                results.append(
                                    ScanResult(
                                        path=f"{hive_name}\\{subkey_path}",
                                        size_bytes=0,
                                        category="registry",
                                        age_days=0,
                                        is_locked=False,
                                        risk_level="low",
                                        description=f"Dead uninstall entry: {display_name} "
                                        f"(path: {install_loc})",
                                        item_type="registry",
                                    )
                                )
                        except OSError:
                            pass

                        # Check UninstallString
                        try:
                            uninstall_str, _ = winreg.QueryValueEx(
                                subkey, "UninstallString"
                            )
                            if uninstall_str and not _check_path_exists(uninstall_str):
                                display_name = ""
                                try:
                                    display_name, _ = winreg.QueryValueEx(
                                        subkey, "DisplayName"
                                    )
                                except OSError:
                                    display_name = subkey_name

                                # Avoid duplicate if same entry was caught by InstallLocation
                                already_found = any(
                                    subkey_name in r.path for r in results
                                )
                                if not already_found:
                                    results.append(
                                        ScanResult(
                                            path=f"{hive_name}\\{subkey_path}",
                                            size_bytes=0,
                                            category="registry",
                                            age_days=0,
                                            is_locked=False,
                                            risk_level="low",
                                            description=f"Dead uninstall entry: {display_name} "
                                            f"(uninstall: {uninstall_str})",
                                            item_type="registry",
                                        )
                                    )
                        except OSError:
                            pass

                        winreg.CloseKey(subkey)
                    except OSError:
                        pass

                    i += 1
                except OSError:
                    break
            winreg.CloseKey(key)
        except (OSError, PermissionError):
            continue

    return results


def _scan_run_key_orphans() -> list[ScanResult]:
    """Find Run key entries pointing to missing executables."""
    results = []

    run_keys = [
        (
            winreg.HKEY_CURRENT_USER,
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run",
            "HKCU",
        ),
        (
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run",
            "HKLM",
        ),
    ]

    for hive, key_path, hive_name in run_keys:
        try:
            key = winreg.OpenKey(hive, key_path, 0, winreg.KEY_READ)
            i = 0
            while True:
                try:
                    name, value, _ = winreg.EnumValue(key, i)
                    if not _check_path_exists(str(value)):
                        results.append(
                            ScanResult(
                                path=f"{hive_name}\\{key_path}\\{name}",
                                size_bytes=0,
                                category="registry",
                                age_days=0,
                                is_locked=False,
                                risk_level="medium",
                                description=f"Dead Run entry: {name} → {value}",
                                item_type="registry",
                            )
                        )
                    i += 1
                except OSError:
                    break
            winreg.CloseKey(key)
        except (OSError, PermissionError):
            continue

    return results


def _scan_shared_dlls() -> list[ScanResult]:
    """Find SharedDLLs entries pointing to missing DLL files."""
    results = []
    key_path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\SharedDLLs"

    try:
        key = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            key_path,
            0,
            winreg.KEY_READ | winreg.KEY_WOW64_64KEY,
        )
        i = 0
        while True:
            try:
                dll_path, ref_count, _ = winreg.EnumValue(key, i)
                if dll_path and not Path(dll_path).exists():
                    results.append(
                        ScanResult(
                            path=f"HKLM\\{key_path}\\{dll_path}",
                            size_bytes=0,
                            category="registry",
                            age_days=0,
                            is_locked=False,
                            risk_level="low",
                            description=f"Missing SharedDLL: {dll_path}",
                            item_type="registry",
                        )
                    )
                i += 1
            except OSError:
                break
        winreg.CloseKey(key)
    except (OSError, PermissionError):
        pass

    return results


class RegistryCleaner(BaseModule):
    """Scans for orphaned registry entries."""

    @property
    def name(self) -> str:
        return "registry"

    @property
    def display_name(self) -> str:
        return "Registry Cleaner"

    @property
    def requires_admin(self) -> bool:
        return True

    def scan(self, config) -> ScanReport:
        """Scan for orphaned registry entries."""
        report = ScanReport()

        # Dead uninstall entries
        try:
            report.results.extend(_scan_uninstall_entries())
        except Exception as e:
            report.errors.append(f"Uninstall scan failed: {e}")

        # Dead Run key entries
        try:
            report.results.extend(_scan_run_key_orphans())
        except Exception as e:
            report.errors.append(f"Run key scan failed: {e}")

        # Missing SharedDLLs
        try:
            report.results.extend(_scan_shared_dlls())
        except Exception as e:
            report.errors.append(f"SharedDLLs scan failed: {e}")

        return report

    def clean(
        self, results: list[ScanResult], config, dry_run: bool = True
    ) -> list[ScanResult]:
        """
        Registry cleaning is NOT automated through the clean flow.
        Users should review scan results and manually decide.
        For safety, this returns empty — use manual registry editing tools.
        """
        if not dry_run:
            print_info(
                "Registry cleaning requires manual review. "
                "Use the scan results to identify orphaned entries, "
                "then clean them via regedit or dedicated registry tools."
            )
        return []
