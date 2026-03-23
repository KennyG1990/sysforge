"""Phase 1 — Foundation tests.

Success criteria:
1. Config loads defaults correctly, creates file on disk
2. BackupManager creates sessions, records entries, saves manifests
3. RollbackManager can list sessions and dry-run rollback
4. Scanner scans directories and produces correct ScanReport
5. Cleaner processes scan results with dry-run and execute modes
6. Reporter produces snapshots without crashing
7. Formatting helpers produce correct byte strings
8. Platform checks return sensible values on Windows
"""

import json
import time
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# 1. Config tests
# ---------------------------------------------------------------------------


class TestConfig:
    def test_default_config_values(self):
        from sysforge.config import Config

        config = Config()
        assert config.general.dry_run_default is True
        assert config.general.backup_retention_days == 30
        assert config.temp.include_windows_old is False
        assert config.browser.clean_cookies is False
        assert config.registry.auto_backup is True
        assert len(config.services.never_disable) >= 4

    def test_load_creates_default_file(self, tmp_path):
        from sysforge.config import Config

        config_path = tmp_path / "test_config.toml"
        config = Config.load(config_path)
        assert config_path.exists()
        assert config.general.dry_run_default is True

    def test_load_reads_existing_file(self, tmp_path):
        config_path = tmp_path / "test_config.toml"
        config_path.write_text(
            "[general]\ndry_run_default = false\nbackup_retention_days = 7\n",
            encoding="utf-8",
        )
        from sysforge.config import Config

        config = Config.load(config_path)
        assert config.general.dry_run_default is False
        assert config.general.backup_retention_days == 7

    def test_get_log_dir(self):
        from sysforge.config import Config

        config = Config()
        log_dir = config.get_log_dir()
        assert isinstance(log_dir, Path)

    def test_get_duplicate_paths(self):
        from sysforge.config import Config

        config = Config()
        paths = config.get_duplicate_paths()
        assert len(paths) == 4
        assert all(isinstance(p, Path) for p in paths)


# ---------------------------------------------------------------------------
# 2. Backup tests
# ---------------------------------------------------------------------------


class TestBackupManager:
    def test_create_session(self, tmp_path, monkeypatch):
        from sysforge.safety import backup as backup_mod

        monkeypatch.setattr(backup_mod, "BACKUP_DIR", tmp_path / "backups")

        from sysforge.safety.backup import BackupManager

        mgr = BackupManager()
        session = mgr.create_session()

        assert session.session_id is not None
        assert session.session_dir.exists()

    def test_backup_file(self, tmp_path, monkeypatch):
        from sysforge.safety import backup as backup_mod

        monkeypatch.setattr(backup_mod, "BACKUP_DIR", tmp_path / "backups")

        from sysforge.safety.backup import BackupManager

        mgr = BackupManager()
        session = mgr.create_session()

        # Create a test file
        test_file = tmp_path / "testfile.txt"
        test_file.write_text("hello world")

        backup_path = mgr.backup_file(test_file, "test backup")
        assert backup_path is not None
        assert backup_path.exists()
        assert backup_path.read_text() == "hello world"
        assert len(session.records) == 1
        assert session.records[0].backup_type == "file"

    def test_manifest_save_and_load(self, tmp_path, monkeypatch):
        from sysforge.safety import backup as backup_mod

        monkeypatch.setattr(backup_mod, "BACKUP_DIR", tmp_path / "backups")

        from sysforge.safety.backup import BackupManager, BackupSession

        mgr = BackupManager()
        session = mgr.create_session()

        test_file = tmp_path / "testfile.txt"
        test_file.write_text("data")
        mgr.backup_file(test_file)

        # Reload from disk
        loaded = BackupSession.load(session.session_id)
        assert loaded.session_id == session.session_id
        assert len(loaded.records) == 1

    def test_backup_service_state(self, tmp_path, monkeypatch):
        from sysforge.safety import backup as backup_mod

        monkeypatch.setattr(backup_mod, "BACKUP_DIR", tmp_path / "backups")

        from sysforge.safety.backup import BackupManager

        mgr = BackupManager()
        mgr.create_session()
        mgr.backup_service_state("TestService", "auto", "Test service backup")

        assert len(mgr.current_session.records) == 1
        assert mgr.current_session.records[0].backup_type == "service"

    def test_no_session_raises(self, tmp_path, monkeypatch):
        from sysforge.safety import backup as backup_mod

        monkeypatch.setattr(backup_mod, "BACKUP_DIR", tmp_path / "backups")

        from sysforge.safety.backup import BackupManager

        mgr = BackupManager()

        with pytest.raises(RuntimeError, match="No active backup session"):
            mgr.backup_file(tmp_path / "doesntmatter.txt")

    def test_list_sessions(self, tmp_path, monkeypatch):
        from sysforge.safety import backup as backup_mod

        monkeypatch.setattr(backup_mod, "BACKUP_DIR", tmp_path / "backups")

        from sysforge.safety.backup import BackupManager

        mgr = BackupManager()

        mgr.create_session()
        mgr.backup_service_state("svc1", "auto")
        time.sleep(0.01)  # Ensure different timestamp

        sessions = mgr.list_sessions()
        assert len(sessions) >= 1


# ---------------------------------------------------------------------------
# 3. Scanner tests
# ---------------------------------------------------------------------------


class TestScanner:
    def test_scan_result_properties(self):
        from sysforge.core.scanner import ScanResult

        r = ScanResult(
            path="/tmp/test.txt",
            size_bytes=1024,
            category="temp",
            age_days=5.0,
            is_locked=False,
            risk_level="safe",
            description="test file",
        )
        assert r.is_safe is True
        assert r.size_bytes == 1024

    def test_scan_report_aggregation(self):
        from sysforge.core.scanner import ScanResult, ScanReport

        report = ScanReport()
        report.results.append(
            ScanResult(
                path="/a",
                size_bytes=100,
                category="temp",
                age_days=1,
                is_locked=False,
                risk_level="safe",
                description="a",
            )
        )
        report.results.append(
            ScanResult(
                path="/b",
                size_bytes=200,
                category="temp",
                age_days=1,
                is_locked=True,
                risk_level="safe",
                description="b",
            )
        )
        report.results.append(
            ScanResult(
                path="/c",
                size_bytes=300,
                category="browser",
                age_days=1,
                is_locked=False,
                risk_level="low",
                description="c",
            )
        )

        assert report.total_size == 600
        assert report.total_items == 3
        assert report.locked_items == 1
        assert report.cleanable_size == 400
        assert len(report.by_category()) == 2

    def test_scan_report_merge(self):
        from sysforge.core.scanner import ScanResult, ScanReport

        r1 = ScanReport(
            results=[
                ScanResult("/a", 100, "temp", 1, False, "safe", "a"),
            ],
            scan_duration_seconds=1.0,
        )
        r2 = ScanReport(
            results=[
                ScanResult("/b", 200, "browser", 2, False, "safe", "b"),
            ],
            scan_duration_seconds=2.0,
        )

        r1.merge(r2)
        assert r1.total_items == 2
        assert r1.scan_duration_seconds == 3.0

    def test_scan_directory_finds_files(self, tmp_path):
        from sysforge.core.scanner import scan_directory

        # Create test files
        (tmp_path / "file1.tmp").write_text("data1")
        (tmp_path / "file2.tmp").write_text("data2data2")
        (tmp_path / "keep.txt").write_text("keep")

        report = scan_directory(
            tmp_path,
            "test_cat",
            "Test scan",
            patterns=["*.tmp"],
            risk_level="safe",
        )
        assert len(report.results) == 2
        assert all(r.category == "test_cat" for r in report.results)

    def test_scan_directory_nonexistent(self, tmp_path):
        from sysforge.core.scanner import scan_directory

        report = scan_directory(
            tmp_path / "nope",
            "cat",
            "desc",
        )
        assert len(report.results) == 0

    def test_scan_directory_all_files(self, tmp_path):
        from sysforge.core.scanner import scan_directory

        (tmp_path / "a.txt").write_text("aaa")
        (tmp_path / "b.log").write_text("bbb")

        report = scan_directory(tmp_path, "all", "All files")
        assert len(report.results) == 2

    def test_is_file_locked(self, tmp_path):
        from sysforge.core.scanner import is_file_locked

        f = tmp_path / "unlocked.txt"
        f.write_text("test")
        assert is_file_locked(f) is False

    def test_scanner_coordinator(self, tmp_path):
        from sysforge.core.scanner import Scanner, BaseModule, ScanReport, ScanResult

        class MockModule(BaseModule):
            name = "mock"
            display_name = "Mock Module"

            def scan(self, config):
                return ScanReport(
                    results=[
                        ScanResult(
                            "/mock/file", 500, "mock", 1, False, "safe", "mock file"
                        ),
                    ]
                )

            def clean(self, results, config, dry_run=True):
                return results if not dry_run else []

        from sysforge.config import Config

        scanner = Scanner([MockModule()], Config())
        report = scanner.scan_all()

        assert report.total_items == 1
        assert report.results[0].category == "mock"

    def test_scanner_unknown_module(self):
        from sysforge.core.scanner import Scanner
        from sysforge.config import Config

        scanner = Scanner([], Config())
        report = scanner.scan_all(module_names=["nonexistent"])
        assert len(report.errors) == 1


# ---------------------------------------------------------------------------
# 4. Cleaner tests
# ---------------------------------------------------------------------------


class TestCleaner:
    def test_dry_run_cleans_nothing(self, tmp_path, monkeypatch):
        from sysforge.safety import backup as backup_mod

        monkeypatch.setattr(backup_mod, "BACKUP_DIR", tmp_path / "backups")

        from sysforge.core.scanner import ScanResult, ScanReport
        from sysforge.core.cleaner import Cleaner
        from sysforge.safety.backup import BackupManager
        from sysforge.config import Config

        test_file = tmp_path / "deleteme.txt"
        test_file.write_text("content")

        report = ScanReport(
            results=[
                ScanResult(str(test_file), 7, "unknown_cat", 1, False, "safe", "test"),
            ]
        )

        cleaner = Cleaner([], BackupManager(), Config())
        clean_report = cleaner.execute(report, dry_run=True)

        assert test_file.exists()  # File should NOT be deleted
        assert clean_report.total_cleaned == 0

    def test_execute_deletes_file(self, tmp_path, monkeypatch):
        from sysforge.safety import backup as backup_mod

        monkeypatch.setattr(backup_mod, "BACKUP_DIR", tmp_path / "backups")

        from sysforge.core.scanner import ScanResult, ScanReport
        from sysforge.core.cleaner import Cleaner
        from sysforge.safety.backup import BackupManager
        from sysforge.config import Config

        test_file = tmp_path / "deleteme.txt"
        test_file.write_text("content")

        report = ScanReport(
            results=[
                ScanResult(str(test_file), 7, "unknown_cat", 1, False, "safe", "test"),
            ]
        )

        cleaner = Cleaner([], BackupManager(), Config())
        clean_report = cleaner.execute(report, dry_run=False)

        assert not test_file.exists()  # File SHOULD be deleted
        assert clean_report.total_cleaned == 1
        assert clean_report.session_id != ""

    def test_locked_file_skipped(self, tmp_path, monkeypatch):
        from sysforge.safety import backup as backup_mod

        monkeypatch.setattr(backup_mod, "BACKUP_DIR", tmp_path / "backups")

        from sysforge.core.scanner import ScanResult, ScanReport
        from sysforge.core.cleaner import Cleaner
        from sysforge.safety.backup import BackupManager
        from sysforge.config import Config

        report = ScanReport(
            results=[
                ScanResult(
                    "/fake/locked.txt", 100, "temp", 1, True, "safe", "locked file"
                ),
            ]
        )

        cleaner = Cleaner([], BackupManager(), Config())
        clean_report = cleaner.execute(report, dry_run=False)

        assert clean_report.total_cleaned == 0


# ---------------------------------------------------------------------------
# 5. Reporter tests
# ---------------------------------------------------------------------------


class TestReporter:
    def test_take_snapshot(self):
        from sysforge.core.reporter import Reporter

        reporter = Reporter()
        snapshot = reporter.take_snapshot()

        assert snapshot.disk_free_bytes > 0
        assert snapshot.disk_total_bytes > 0
        assert snapshot.memory_total_bytes > 0
        assert snapshot.process_count > 0
        assert 0 <= snapshot.disk_used_percent <= 100


# ---------------------------------------------------------------------------
# 6. Formatting tests
# ---------------------------------------------------------------------------


class TestFormatting:
    def test_format_bytes(self):
        from sysforge.utils.formatting import format_bytes

        assert format_bytes(0) == "0.0 B"
        assert format_bytes(512) == "512.0 B"
        assert format_bytes(1024) == "1.0 KB"
        assert format_bytes(1048576) == "1.0 MB"
        assert format_bytes(1073741824) == "1.0 GB"
        assert format_bytes(-1) == "0 B"

    def test_format_bytes_precision(self):
        from sysforge.utils.formatting import format_bytes

        assert format_bytes(1536) == "1.5 KB"
        assert format_bytes(2621440) == "2.5 MB"


# ---------------------------------------------------------------------------
# 7. Platform check tests
# ---------------------------------------------------------------------------


class TestPlatformCheck:
    def test_is_windows(self):
        from sysforge.utils.platform_check import is_windows
        import sys

        assert is_windows() == (sys.platform == "win32")

    def test_get_windows_version(self):
        from sysforge.utils.platform_check import get_windows_version

        major, minor, build = get_windows_version()
        assert isinstance(major, int)
        assert isinstance(minor, int)
        assert isinstance(build, int)

    def test_get_system_summary(self):
        from sysforge.utils.platform_check import get_system_summary

        summary = get_system_summary()
        assert "platform" in summary
        assert "python_version" in summary
        assert "hostname" in summary


# ---------------------------------------------------------------------------
# 8. Privileges tests (limited — can't test actual UAC in CI)
# ---------------------------------------------------------------------------


class TestPrivileges:
    def test_is_admin_returns_bool(self):
        from sysforge.utils.privileges import is_admin

        result = is_admin()
        assert isinstance(result, bool)

    def test_require_admin_returns_bool(self):
        from sysforge.utils.privileges import require_admin

        result = require_admin("test reason")
        assert isinstance(result, bool)
