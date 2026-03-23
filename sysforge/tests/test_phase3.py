"""Phase 3 — Power Tools tests.

Success criteria:
1. StartupManager enumerates startup entries from registry and folders
2. ServiceManager categorizes services correctly (essential/optional/bloat)
3. ServiceManager blocks disabling essential/protected services
4. NetworkModule commands don't crash (actual network ops tested lightly)
5. All modules integrate with Scanner without errors
"""

import subprocess
from unittest.mock import patch, MagicMock

import pytest

from sysforge.config import Config


# ---------------------------------------------------------------------------
# Startup Manager tests
# ---------------------------------------------------------------------------


class TestStartupManager:
    def test_module_properties(self):
        from sysforge.modules.startup import StartupManager

        m = StartupManager()
        assert m.name == "startup"
        assert m.display_name == "Startup Manager"

    def test_get_startup_entries_returns_list(self):
        """Should return a list (possibly empty) without crashing."""
        from sysforge.modules.startup import StartupManager

        mgr = StartupManager()
        entries = mgr.get_startup_entries()
        assert isinstance(entries, list)
        # On a real Windows system, there should be at least a few entries
        # but we don't assert count since it's environment-dependent

    def test_scan_returns_report(self):
        """Scan should return a valid ScanReport."""
        from sysforge.modules.startup import StartupManager

        mgr = StartupManager()
        report = mgr.scan(Config())
        assert hasattr(report, "results")
        assert hasattr(report, "errors")

    def test_startup_entry_dataclass(self):
        """StartupEntry should hold correct data."""
        from sysforge.modules.startup import StartupEntry

        entry = StartupEntry(
            name="TestApp",
            command="C:\\Program Files\\TestApp\\test.exe",
            source="registry_hkcu",
            status="enabled",
        )
        assert entry.name == "TestApp"
        assert entry.status == "enabled"

    def test_clean_returns_empty(self):
        """Startup clean should return empty (managed via enable/disable, not scan/clean)."""
        from sysforge.modules.startup import StartupManager

        mgr = StartupManager()
        result = mgr.clean([], Config())
        assert result == []

    def test_disable_nonexistent_entry(self):
        """Disabling a non-existent entry should return False."""
        from sysforge.modules.startup import StartupManager

        mgr = StartupManager()
        result = mgr.disable_entry("_SysForge_Nonexistent_Test_Entry_12345")
        assert result is False


# ---------------------------------------------------------------------------
# Service Manager tests
# ---------------------------------------------------------------------------


class TestServiceManager:
    def test_module_properties(self):
        from sysforge.modules.services import ServiceManager

        m = ServiceManager()
        assert m.name == "services"
        assert m.requires_admin is True

    def test_categorization_essential(self):
        from sysforge.modules.services import _get_service_category

        assert _get_service_category("WinDefend") == "essential"
        assert _get_service_category("EventLog") == "essential"
        assert _get_service_category("RpcSs") == "essential"

    def test_categorization_bloat(self):
        from sysforge.modules.services import _get_service_category

        assert _get_service_category("DiagTrack") == "bloat"
        assert _get_service_category("RemoteRegistry") == "bloat"
        assert _get_service_category("Fax") == "bloat"

    def test_categorization_optional(self):
        from sysforge.modules.services import _get_service_category

        assert _get_service_category("SysMain") == "optional"
        assert _get_service_category("WSearch") == "optional"

    def test_categorization_unknown(self):
        from sysforge.modules.services import _get_service_category

        assert _get_service_category("SomeRandomService") == "unknown"

    def test_essential_service_blocked(self):
        """Should refuse to disable an essential service."""
        from sysforge.modules.services import ServiceManager

        mgr = ServiceManager()
        config = Config()
        result = mgr.disable_service("WinDefend", config)
        assert result is False

    def test_protected_service_blocked(self):
        """Should refuse to disable a service in the never_disable list."""
        from sysforge.modules.services import ServiceManager

        mgr = ServiceManager()
        config = Config()
        result = mgr.disable_service("wuauserv", config)
        assert result is False

    def test_scan_returns_report(self):
        """Scan should return bloat/optional services."""
        from sysforge.modules.services import ServiceManager

        mgr = ServiceManager()
        report = mgr.scan(Config())
        assert hasattr(report, "results")
        # All results should be bloat or optional (not essential)
        for r in report.results:
            assert "bloat" in r.description or "optional" in r.description

    def test_get_service_description(self):
        from sysforge.modules.services import _get_service_description

        desc = _get_service_description("DiagTrack")
        assert "telemetry" in desc.lower() or "Microsoft" in desc

    def test_clean_returns_empty(self):
        """Services are managed via disable/restore, not cleaned."""
        from sysforge.modules.services import ServiceManager

        mgr = ServiceManager()
        result = mgr.clean([], Config())
        assert result == []


# ---------------------------------------------------------------------------
# Network Module tests
# ---------------------------------------------------------------------------


class TestNetworkModule:
    def test_module_properties(self):
        from sysforge.modules.network import NetworkModule

        m = NetworkModule()
        assert m.name == "network"
        assert m.display_name == "Network Utilities"

    def test_scan_returns_empty(self):
        """Network module scan should return empty report."""
        from sysforge.modules.network import NetworkModule

        m = NetworkModule()
        report = m.scan(Config())
        assert len(report.results) == 0

    def test_clean_returns_empty(self):
        """Network module clean should return empty."""
        from sysforge.modules.network import NetworkModule

        m = NetworkModule()
        result = m.clean([], Config())
        assert result == []

    def test_flush_dns_runs(self):
        """DNS flush should work without admin."""
        from sysforge.modules.network import NetworkModule

        m = NetworkModule()
        result = m.flush_dns()
        # Should succeed on any Windows machine
        assert isinstance(result, bool)

    def test_run_network_command_timeout(self):
        """A command that times out should return False."""
        from sysforge.modules.network import _run_network_command

        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("cmd", 30)):
            result = _run_network_command(["fake", "cmd"], "Test Command")
            assert result is False


# ---------------------------------------------------------------------------
# Integration: All Phase 3 modules through Scanner
# ---------------------------------------------------------------------------


class TestPhase3Integration:
    def test_scanner_with_phase3_modules(self):
        """All Phase 3 modules should register and scan via Scanner."""
        from sysforge.core.scanner import Scanner
        from sysforge.modules.startup import StartupManager
        from sysforge.modules.services import ServiceManager
        from sysforge.modules.network import NetworkModule

        modules = [StartupManager(), ServiceManager(), NetworkModule()]
        config = Config()
        scanner = Scanner(modules, config)

        assert "startup" in scanner.available_modules
        assert "services" in scanner.available_modules
        assert "network" in scanner.available_modules

        # Full scan should work without crashing
        report = scanner.scan_all()
        assert hasattr(report, "results")
        assert hasattr(report, "errors")
