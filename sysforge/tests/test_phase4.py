"""Phase 4 — Deep Scan tests.

Success criteria:
1. RegistryCleaner scan runs without crashing on real system
2. Registry path checker correctly identifies existing vs missing paths
3. DuplicateFinder detects duplicate files via 3-pass algorithm
4. DuplicateFinder respects exclusion patterns and min size
5. DuplicateFinder clean with dry_run preserves files
6. DiskAnalyzer finds large files above threshold
7. DiskAnalyzer finds old files beyond age cutoff
8. DiskAnalyzer calculates directory sizes correctly
9. Size threshold parser handles various formats
10. All modules integrate with Scanner coordinator
"""

import time
from pathlib import Path

import pytest

from sysforge.config import Config


# ---------------------------------------------------------------------------
# Registry tests
# ---------------------------------------------------------------------------


class TestRegistryCleaner:
    def test_module_properties(self):
        from sysforge.modules.registry import RegistryCleaner

        m = RegistryCleaner()
        assert m.name == "registry"
        assert m.requires_admin is True

    def test_scan_runs_without_crash(self):
        """Scan should complete without errors on a real Windows system."""
        from sysforge.modules.registry import RegistryCleaner

        m = RegistryCleaner()
        report = m.scan(Config())
        assert hasattr(report, "results")
        # All results should be registry type
        for r in report.results:
            assert r.item_type == "registry"
            assert r.category == "registry"

    def test_check_path_existing(self):
        """Existing file paths should be detected."""
        from sysforge.modules.registry import _check_path_exists

        # Python executable should exist
        import sys

        assert _check_path_exists(sys.executable) is True

    def test_check_path_nonexistent(self):
        """Non-existent paths should be detected."""
        from sysforge.modules.registry import _check_path_exists

        assert _check_path_exists(r"C:\Totally\Fake\Path\nonexistent.exe") is False

    def test_check_path_quoted(self):
        """Quoted paths should be handled correctly."""
        from sysforge.modules.registry import _check_path_exists
        import sys

        quoted = f'"{sys.executable}" /arg1 /arg2'
        assert _check_path_exists(quoted) is True

    def test_check_path_empty(self):
        """Empty paths should return True (not an orphan)."""
        from sysforge.modules.registry import _check_path_exists

        assert _check_path_exists("") is True
        assert _check_path_exists("   ") is True

    def test_check_path_url(self):
        """URLs should be skipped (return True)."""
        from sysforge.modules.registry import _check_path_exists

        assert _check_path_exists("https://example.com") is True

    def test_clean_returns_empty(self):
        """Registry entries are not auto-cleaned for safety."""
        from sysforge.modules.registry import RegistryCleaner

        m = RegistryCleaner()
        result = m.clean([], Config(), dry_run=False)
        assert result == []


# ---------------------------------------------------------------------------
# Duplicate Finder tests
# ---------------------------------------------------------------------------


class TestDuplicateFinder:
    def test_module_properties(self):
        from sysforge.modules.duplicates import DuplicateFinder

        m = DuplicateFinder()
        assert m.name == "duplicates"

    def test_find_duplicates_basic(self, tmp_path):
        """Should detect identical files across directories."""
        from sysforge.modules.duplicates import find_duplicates

        # Create duplicate files
        dir_a = tmp_path / "dir_a"
        dir_b = tmp_path / "dir_b"
        dir_a.mkdir()
        dir_b.mkdir()

        content = "x" * 2048  # 2KB content (above 1KB min)
        (dir_a / "file1.txt").write_text(content)
        (dir_b / "file1_copy.txt").write_text(content)
        (dir_a / "unique.txt").write_text("unique content here 1234567890" * 50)

        dups = find_duplicates([dir_a, dir_b], min_size=1024)
        assert len(dups) == 1
        # The group should have exactly 2 files
        group = list(dups.values())[0]
        assert len(group) == 2

    def test_no_duplicates(self, tmp_path):
        """Should return empty when no duplicates exist."""
        from sysforge.modules.duplicates import find_duplicates

        (tmp_path / "a.txt").write_text("unique content a " * 100)
        (tmp_path / "b.txt").write_text("unique content b " * 100)

        dups = find_duplicates([tmp_path], min_size=100)
        assert len(dups) == 0

    def test_min_size_filter(self, tmp_path):
        """Files under min_size should be ignored."""
        from sysforge.modules.duplicates import find_duplicates

        content = "small"  # 5 bytes
        (tmp_path / "a.txt").write_text(content)
        (tmp_path / "b.txt").write_text(content)

        dups = find_duplicates([tmp_path], min_size=1024)
        assert len(dups) == 0

    def test_exclusion_patterns(self, tmp_path):
        """Excluded directories should be skipped."""
        from sysforge.modules.duplicates import find_duplicates

        content = "x" * 2048
        (tmp_path / "file1.txt").write_text(content)
        node_modules = tmp_path / "node_modules"
        node_modules.mkdir()
        (node_modules / "file2.txt").write_text(content)

        dups = find_duplicates(
            [tmp_path], min_size=1024, exclude_patterns=["node_modules"]
        )
        assert len(dups) == 0

    def test_clean_dry_run_preserves(self, tmp_path):
        """Dry run should not delete duplicates."""
        from sysforge.modules.duplicates import DuplicateFinder
        from sysforge.core.scanner import ScanResult

        dup_file = tmp_path / "dup.txt"
        dup_file.write_text("duplicate content " * 100)

        results = [
            ScanResult(
                path=str(dup_file),
                size_bytes=1700,
                category="duplicates",
                age_days=0,
                is_locked=False,
                risk_level="low",
                description="Duplicate",
            )
        ]

        finder = DuplicateFinder()
        cleaned = finder.clean(results, Config(), dry_run=True)
        assert len(cleaned) == 1
        assert dup_file.exists()

    def test_clean_execute_deletes(self, tmp_path):
        """Execute should delete duplicate files."""
        from sysforge.modules.duplicates import DuplicateFinder
        from sysforge.core.scanner import ScanResult

        dup_file = tmp_path / "dup.txt"
        dup_file.write_text("duplicate content " * 100)

        results = [
            ScanResult(
                path=str(dup_file),
                size_bytes=1700,
                category="duplicates",
                age_days=0,
                is_locked=False,
                risk_level="low",
                description="Duplicate",
            )
        ]

        finder = DuplicateFinder()
        cleaned = finder.clean(results, Config(), dry_run=False)
        assert len(cleaned) == 1
        assert not dup_file.exists()

    def test_three_copies(self, tmp_path):
        """Three identical files should all be grouped together."""
        from sysforge.modules.duplicates import find_duplicates

        content = "triplicate " * 200
        for name in ["a.txt", "b.txt", "c.txt"]:
            (tmp_path / name).write_text(content)

        dups = find_duplicates([tmp_path], min_size=100)
        assert len(dups) == 1
        group = list(dups.values())[0]
        assert len(group) == 3


# ---------------------------------------------------------------------------
# Disk Analyzer tests
# ---------------------------------------------------------------------------


class TestDiskAnalyzer:
    def test_module_properties(self):
        from sysforge.modules.disk_analyzer import DiskAnalyzer

        m = DiskAnalyzer()
        assert m.name == "disk"

    def test_parse_size_threshold(self):
        from sysforge.modules.disk_analyzer import _parse_size_threshold

        assert _parse_size_threshold("100MB") == 100 * 1024 * 1024
        assert _parse_size_threshold("1GB") == 1024 * 1024 * 1024
        assert _parse_size_threshold("500KB") == 500 * 1024
        assert _parse_size_threshold("100B") == 100

    def test_find_large_files(self, tmp_path):
        from sysforge.modules.disk_analyzer import find_large_files

        small = tmp_path / "small.txt"
        small.write_text("small")

        large = tmp_path / "large.bin"
        large.write_bytes(b"\x00" * 10240)  # 10KB

        results = find_large_files(tmp_path, min_size_bytes=5000)
        assert len(results) == 1
        assert results[0][0] == large

    def test_find_old_files(self, tmp_path):
        from sysforge.modules.disk_analyzer import find_old_files
        import os

        old_file = tmp_path / "old.txt"
        old_file.write_text("old content" * 200)
        # Set modification time to 200 days ago
        old_time = time.time() - (200 * 86400)
        os.utime(old_file, (old_time, old_time))

        new_file = tmp_path / "new.txt"
        new_file.write_text("new content" * 200)

        results = find_old_files(tmp_path, min_age_days=180, min_size_bytes=100)
        assert len(results) == 1
        assert results[0][0] == old_file

    def test_directory_sizes(self, tmp_path):
        from sysforge.modules.disk_analyzer import get_directory_sizes

        subdir_a = tmp_path / "dir_a"
        subdir_b = tmp_path / "dir_b"
        subdir_a.mkdir()
        subdir_b.mkdir()

        (subdir_a / "big.bin").write_bytes(b"\x00" * 5000)
        (subdir_b / "small.txt").write_text("tiny")

        results = get_directory_sizes(tmp_path)
        assert len(results) == 2
        # dir_a should be first (larger)
        assert results[0][0].name == "dir_a"

    def test_clean_returns_empty(self):
        """Disk analysis results are not auto-cleaned."""
        from sysforge.modules.disk_analyzer import DiskAnalyzer

        m = DiskAnalyzer()
        result = m.clean([], Config())
        assert result == []


# ---------------------------------------------------------------------------
# Integration
# ---------------------------------------------------------------------------


class TestPhase4Integration:
    def test_scanner_with_all_modules(self):
        """All 8 modules should register and scan via Scanner."""
        from sysforge.core.scanner import Scanner
        from sysforge.modules.temp_files import TempFilesCleaner
        from sysforge.modules.browser_cache import BrowserCacheCleaner
        from sysforge.modules.startup import StartupManager
        from sysforge.modules.services import ServiceManager
        from sysforge.modules.network import NetworkModule
        from sysforge.modules.registry import RegistryCleaner
        from sysforge.modules.duplicates import DuplicateFinder
        from sysforge.modules.disk_analyzer import DiskAnalyzer

        modules = [
            TempFilesCleaner(),
            BrowserCacheCleaner(),
            StartupManager(),
            ServiceManager(),
            NetworkModule(),
            RegistryCleaner(),
            DuplicateFinder(),
            DiskAnalyzer(),
        ]
        config = Config()
        scanner = Scanner(modules, config)

        assert len(scanner.available_modules) == 8
        assert "temp" in scanner.available_modules
        assert "browser" in scanner.available_modules
        assert "startup" in scanner.available_modules
        assert "services" in scanner.available_modules
        assert "network" in scanner.available_modules
        assert "registry" in scanner.available_modules
        assert "duplicates" in scanner.available_modules
        assert "disk" in scanner.available_modules
