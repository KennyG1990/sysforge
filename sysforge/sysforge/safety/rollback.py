"""Rollback manager — restore changes from a previous backup session."""

import json
import shutil
import subprocess
from pathlib import Path

from sysforge.safety.backup import BackupManager, BackupSession, BACKUP_DIR
from sysforge.utils.formatting import (
    print_success,
    print_error,
    print_warning,
    print_info,
)


class RollbackManager:
    """Restores system state from a backup session."""

    def __init__(self, backup_manager: BackupManager):
        self._backup_manager = backup_manager

    def list_sessions(self) -> list[BackupSession]:
        """List all available backup sessions."""
        return self._backup_manager.list_sessions()

    def rollback_session(self, session_id: str, dry_run: bool = True) -> dict[str, int]:
        """
        Rollback all changes from a specific session.

        Args:
            session_id: The session ID to rollback.
            dry_run: If True, only report what would be restored.

        Returns:
            Dict with counts: {"restored": N, "failed": N, "skipped": N}
        """
        session = BackupSession.load(session_id)
        results = {"restored": 0, "failed": 0, "skipped": 0}

        for record in session.records:
            match record.backup_type:
                case "registry":
                    if dry_run:
                        print_info(
                            f"[dry-run] Would restore registry: {record.original_path}"
                        )
                        results["skipped"] += 1
                    else:
                        success = self._restore_registry(record.backup_path)
                        if success:
                            print_success(f"Restored registry: {record.original_path}")
                            results["restored"] += 1
                        else:
                            print_error(
                                f"Failed to restore registry: {record.original_path}"
                            )
                            results["failed"] += 1

                case "file":
                    if dry_run:
                        print_info(
                            f"[dry-run] Would restore file: {record.original_path}"
                        )
                        results["skipped"] += 1
                    else:
                        success = self._restore_file(
                            Path(record.backup_path),
                            Path(record.original_path),
                        )
                        if success:
                            print_success(f"Restored file: {record.original_path}")
                            results["restored"] += 1
                        else:
                            print_error(
                                f"Failed to restore file: {record.original_path}"
                            )
                            results["failed"] += 1

                case "service":
                    if dry_run:
                        print_info(
                            f"[dry-run] Would restore service {record.original_path} "
                            f"to start type: {record.backup_path}"
                        )
                        results["skipped"] += 1
                    else:
                        success = self._restore_service(
                            record.original_path,
                            record.backup_path,
                        )
                        if success:
                            print_success(f"Restored service: {record.original_path}")
                            results["restored"] += 1
                        else:
                            print_error(
                                f"Failed to restore service: {record.original_path}"
                            )
                            results["failed"] += 1

                case "startup":
                    if dry_run:
                        print_info(
                            f"[dry-run] Would restore startup: {record.original_path}"
                        )
                        results["skipped"] += 1
                    else:
                        print_warning(
                            f"Startup restore for '{record.original_path}' requires "
                            f"manual re-enable via: sysforge startup enable <name>"
                        )
                        results["skipped"] += 1

                case _:
                    print_warning(f"Unknown backup type: {record.backup_type}")
                    results["skipped"] += 1

        return results

    def rollback_latest(self, dry_run: bool = True) -> dict[str, int]:
        """Rollback the most recent session."""
        sessions = self.list_sessions()
        if not sessions:
            print_warning("No backup sessions found.")
            return {"restored": 0, "failed": 0, "skipped": 0}
        return self.rollback_session(sessions[0].session_id, dry_run=dry_run)

    @staticmethod
    def _restore_registry(reg_file_path: str) -> bool:
        """Import a .reg file back into the registry."""
        reg_path = Path(reg_file_path)
        if not reg_path.exists():
            return False
        try:
            result = subprocess.run(
                ["reg", "import", str(reg_path)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            return result.returncode == 0
        except (subprocess.TimeoutExpired, OSError):
            return False

    @staticmethod
    def _restore_file(backup_path: Path, original_path: Path) -> bool:
        """Copy a file from backup back to its original location."""
        if not backup_path.exists():
            return False
        try:
            original_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(backup_path), str(original_path))
            return True
        except (OSError, shutil.Error):
            return False

    @staticmethod
    def _restore_service(service_name: str, start_type: str) -> bool:
        """Restore a service's start type using sc.exe."""
        try:
            result = subprocess.run(
                ["sc", "config", service_name, f"start={start_type}"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            return result.returncode == 0
        except (subprocess.TimeoutExpired, OSError):
            return False
