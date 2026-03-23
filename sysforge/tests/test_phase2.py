"""Phase 2 — Quick Wins tests.

Success criteria:
1. TempFilesCleaner scans temp directories and finds test files
2. TempFilesCleaner respects max_age_days config
3. TempFilesCleaner clean() with dry_run=True doesn't delete
4. TempFilesCleaner clean() with dry_run=False deletes files
5. BrowserCacheCleaner scans mock browser cache directories
6. BrowserCacheCleaner respects locked file status
7. Both modules integrate with Scanner coordinator correctly
8. Recycle bin size query doesn't crash
"""

import os
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from sysforge.config import Config


# ---------------------------------------------------------------------------
# Temp Files tests
# ---------------------------------------------------------------------------


class TestTempFilesCleaner:
    def test_module_properties(self):
        from sysforge.modules.temp_files import TempFilesCleaner

        m = TempFilesCleaner()
        assert m.name == "temp"
        assert m.display_name == "Temporary Files"

    def test_scan_finds_temp_files(self, tmp_path, monkeypatch):
        """Create test temp files in a mock LOCALAPPDATA\Temp and verify scan finds them."""
        from sysforge.modules.temp_files import TempFilesCleaner

        temp_dir = tmp_path / "Temp"
        temp_dir.mkdir()
        (temp_dir / "file1.tmp").write_text("data1")
        (temp_dir / "file2.log").write_text("data2data2")
        (temp_dir / "subdir").mkdir()
        (temp_dir / "subdir" / "nested.txt").write_text("nested")

        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        monkeypatch.setenv("WINDIR", str(tmp_path / "Windows"))

        config = Config()
        cleaner = TempFilesCleaner()
        report = cleaner.scan(config)

        # Should find at least the 3 files in our mock temp dir
        temp_results = [r for r in report.results if "User Temp" in r.description]
        assert len(temp_results) >= 3

    def test_scan_respects_max_age(self, tmp_path, monkeypatch):
        """Files newer than max_age_days should be excluded."""
        from sysforge.modules.temp_files import TempFilesCleaner

        temp_dir = tmp_path / "Temp"
        temp_dir.mkdir()
        new_file = temp_dir / "new.tmp"
        new_file.write_text("new")

        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        monkeypatch.setenv("WINDIR", str(tmp_path / "Windows"))

        config = Config()
        config.temp.max_age_days = 999  # Only clean files older than 999 days

        cleaner = TempFilesCleaner()
        report = cleaner.scan(config)

        temp_results = [r for r in report.results if "User Temp" in r.description]
        assert len(temp_results) == 0  # New file should be excluded

    def test_dry_run_preserves_files(self, tmp_path, monkeypatch):
        """dry_run=True should report files but not delete them."""
        from sysforge.modules.temp_files import TempFilesCleaner
        from sysforge.core.scanner import ScanResult

        test_file = tmp_path / "test.tmp"
        test_file.write_text("content")

        results = [
            ScanResult(
                path=str(test_file),
                size_bytes=7,
                category="temp",
                age_days=1,
                is_locked=False,
                risk_level="safe",
                description="test",
            )
        ]

        cleaner = TempFilesCleaner()
        cleaned = cleaner.clean(results, Config(), dry_run=True)

        assert len(cleaned) == 1
        assert test_file.exists()  # File should still exist

    def test_execute_deletes_files(self, tmp_path):
        """dry_run=False should actually delete files."""
        from sysforge.modules.temp_files import TempFilesCleaner
        from sysforge.core.scanner import ScanResult

        test_file = tmp_path / "delete_me.tmp"
        test_file.write_text("content")

        results = [
            ScanResult(
                path=str(test_file),
                size_bytes=7,
                category="temp",
                age_days=1,
                is_locked=False,
                risk_level="safe",
                description="test",
            )
        ]

        cleaner = TempFilesCleaner()
        cleaned = cleaner.clean(results, Config(), dry_run=False)

        assert len(cleaned) == 1
        assert not test_file.exists()  # File should be deleted

    def test_locked_files_skipped(self):
        """Locked files should be skipped during clean."""
        from sysforge.modules.temp_files import TempFilesCleaner
        from sysforge.core.scanner import ScanResult

        results = [
            ScanResult(
                path="/fake/locked.tmp",
                size_bytes=100,
                category="temp",
                age_days=1,
                is_locked=True,
                risk_level="safe",
                description="locked file",
            )
        ]

        cleaner = TempFilesCleaner()
        cleaned = cleaner.clean(results, Config(), dry_run=False)
        assert len(cleaned) == 0

    def test_recycle_bin_size_query(self):
        """Recycle bin size query should return an integer, not crash."""
        from sysforge.modules.temp_files import TempFilesCleaner

        size = TempFilesCleaner._get_recycle_bin_size()
        assert isinstance(size, int)
        assert size >= 0


# ---------------------------------------------------------------------------
# Browser Cache tests
# ---------------------------------------------------------------------------


class TestBrowserCacheCleaner:
    def test_module_properties(self):
        from sysforge.modules.browser_cache import BrowserCacheCleaner

        m = BrowserCacheCleaner()
        assert m.name == "browser"
        assert m.display_name == "Browser Cache"

    def test_scan_mock_chrome_cache(self, tmp_path, monkeypatch):
        """Create a mock Chrome cache directory and verify scan finds files."""
        from sysforge.modules.browser_cache import BrowserCacheCleaner

        # Build mock Chrome directory structure
        chrome_cache = (
            tmp_path / "Google" / "Chrome" / "User Data" / "Default" / "Cache"
        )
        chrome_cache.mkdir(parents=True)
        (chrome_cache / "data_0").write_bytes(b"\x00" * 1024)
        (chrome_cache / "data_1").write_bytes(b"\x00" * 2048)

        gpu_cache = (
            tmp_path / "Google" / "Chrome" / "User Data" / "Default" / "GPUCache"
        )
        gpu_cache.mkdir(parents=True)
        (gpu_cache / "gpu_data").write_bytes(b"\x00" * 512)

        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))

        config = Config()
        cleaner = BrowserCacheCleaner()
        report = cleaner.scan(config)

        assert len(report.results) >= 3  # 2 cache files + 1 gpu cache file

    def test_scan_empty_no_crash(self, tmp_path, monkeypatch):
        """Scanning with no browsers installed should return empty, not crash."""
        from sysforge.modules.browser_cache import BrowserCacheCleaner

        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "empty"))
        monkeypatch.setenv("APPDATA", str(tmp_path / "empty_roaming"))

        config = Config()
        cleaner = BrowserCacheCleaner()
        report = cleaner.scan(config)

        assert len(report.results) == 0
        assert len(report.errors) == 0

    def test_clean_dry_run(self, tmp_path):
        """dry_run should not delete browser cache files."""
        from sysforge.modules.browser_cache import BrowserCacheCleaner
        from sysforge.core.scanner import ScanResult

        test_file = tmp_path / "cache_data"
        test_file.write_bytes(b"\x00" * 100)

        results = [
            ScanResult(
                path=str(test_file),
                size_bytes=100,
                category="browser",
                age_days=1,
                is_locked=False,
                risk_level="safe",
                description="Chrome Cache",
            )
        ]

        cleaner = BrowserCacheCleaner()
        cleaned = cleaner.clean(results, Config(), dry_run=True)

        assert len(cleaned) == 1
        assert test_file.exists()

    def test_clean_execute(self, tmp_path):
        """Executing clean should delete cache files."""
        from sysforge.modules.browser_cache import BrowserCacheCleaner
        from sysforge.core.scanner import ScanResult

        test_file = tmp_path / "cache_data"
        test_file.write_bytes(b"\x00" * 100)

        results = [
            ScanResult(
                path=str(test_file),
                size_bytes=100,
                category="browser",
                age_days=1,
                is_locked=False,
                risk_level="safe",
                description="Chrome Cache",
            )
        ]

        cleaner = BrowserCacheCleaner()
        cleaned = cleaner.clean(results, Config(), dry_run=False)

        assert len(cleaned) == 1
        assert not test_file.exists()

    def test_locked_files_skipped(self):
        """Locked browser cache files should be skipped."""
        from sysforge.modules.browser_cache import BrowserCacheCleaner
        from sysforge.core.scanner import ScanResult

        results = [
            ScanResult(
                path="/fake/cache",
                size_bytes=100,
                category="browser",
                age_days=1,
                is_locked=True,
                risk_level="safe",
                description="Chrome Cache (browser running)",
            )
        ]

        cleaner = BrowserCacheCleaner()
        cleaned = cleaner.clean(results, Config(), dry_run=False)
        assert len(cleaned) == 0


# ---------------------------------------------------------------------------
# Integration: Both modules through Scanner
# ---------------------------------------------------------------------------


class TestPhase2Integration:
    def test_scanner_with_both_modules(self, tmp_path, monkeypatch):
        """Both modules should work through the Scanner coordinator."""
        from sysforge.core.scanner import Scanner
        from sysforge.modules.temp_files import TempFilesCleaner
        from sysforge.modules.browser_cache import BrowserCacheCleaner

        # Set up mock directories
        temp_dir = tmp_path / "Temp"
        temp_dir.mkdir()
        (temp_dir / "junk.tmp").write_text("junk")

        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        monkeypatch.setenv("WINDIR", str(tmp_path / "Windows"))
        monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))

        modules = [TempFilesCleaner(), BrowserCacheCleaner()]
        config = Config()
        scanner = Scanner(modules, config)

        # Scan all
        report = scanner.scan_all()
        assert report.total_items >= 1

        # Scan single module
        temp_report = scanner.scan_module("temp")
        assert all(r.category == "temp" for r in temp_report.results)

    def test_available_modules(self):
        """Scanner should report correct module names."""
        from sysforge.core.scanner import Scanner
        from sysforge.modules.temp_files import TempFilesCleaner
        from sysforge.modules.browser_cache import BrowserCacheCleaner

        scanner = Scanner([TempFilesCleaner(), BrowserCacheCleaner()], Config())
        assert "temp" in scanner.available_modules
        assert "browser" in scanner.available_modules
