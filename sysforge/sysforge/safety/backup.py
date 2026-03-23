"""Backup manager — registry exports and file backups before any destructive action."""

import json
import shutil
import subprocess
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path


SYSFORGE_DIR = Path.home() / ".sysforge"
BACKUP_DIR = SYSFORGE_DIR / "backups"


@dataclass
class BackupRecord:
    """Record of a single backup item within a session."""

    backup_type: str  # "file", "registry", "service", "startup"
    original_path: str  # Original location or registry key
    backup_path: str  # Where the backup was saved
    description: str  # Human-readable description
    timestamp: str = ""

    def __post_init__(self):
        if not self.timestamp:
            self.timestamp = datetime.now().isoformat()


@dataclass
class BackupSession:
    """A session groups all backups from a single clean operation."""

    session_id: str
    created_at: str
    records: list[BackupRecord] = field(default_factory=list)

    @property
    def session_dir(self) -> Path:
        return BACKUP_DIR / self.session_id

    def save_manifest(self) -> Path:
        """Save session manifest to disk."""
        manifest_path = self.session_dir / "manifest.json"
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "session_id": self.session_id,
            "created_at": self.created_at,
            "records": [asdict(r) for r in self.records],
        }
        manifest_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return manifest_path

    @classmethod
    def load(cls, session_id: str) -> "BackupSession":
        """Load a session from its manifest file."""
        manifest_path = BACKUP_DIR / session_id / "manifest.json"
        if not manifest_path.exists():
            raise FileNotFoundError(f"Session {session_id} not found.")
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        records = [BackupRecord(**r) for r in data.get("records", [])]
        return cls(
            session_id=data["session_id"],
            created_at=data["created_at"],
            records=records,
        )


class BackupManager:
    """Manages backups for all destructive operations."""

    def __init__(self):
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        self._current_session: BackupSession | None = None

    def create_session(self) -> BackupSession:
        """Create a new backup session with a timestamped ID."""
        session_id = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        session = BackupSession(
            session_id=session_id,
            created_at=datetime.now().isoformat(),
        )
        session.session_dir.mkdir(parents=True, exist_ok=True)
        self._current_session = session
        return session

    @property
    def current_session(self) -> BackupSession | None:
        return self._current_session

    def backup_registry_key(self, key_path: str, description: str = "") -> Path | None:
        """
        Export a registry key to a .reg file in the current session.

        Args:
            key_path: Full registry key path (e.g., 'HKCU\\SOFTWARE\\Microsoft\\...')
            description: Human-readable description.

        Returns:
            Path to the exported .reg file, or None on failure.
        """
        if not self._current_session:
            raise RuntimeError("No active backup session. Call create_session() first.")

        safe_name = key_path.replace("\\", "_").replace("/", "_")[:100]
        export_path = self._current_session.session_dir / f"reg_{safe_name}.reg"

        try:
            result = subprocess.run(
                ["reg", "export", key_path, str(export_path), "/y"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode != 0:
                return None

            record = BackupRecord(
                backup_type="registry",
                original_path=key_path,
                backup_path=str(export_path),
                description=description or f"Registry key: {key_path}",
            )
            self._current_session.records.append(record)
            self._current_session.save_manifest()
            return export_path

        except (subprocess.TimeoutExpired, OSError):
            return None

    def backup_file(self, file_path: Path, description: str = "") -> Path | None:
        """
        Copy a file to the backup directory before deletion.

        Args:
            file_path: Path to the file to back up.
            description: Human-readable description.

        Returns:
            Path to the backup copy, or None on failure.
        """
        if not self._current_session:
            raise RuntimeError("No active backup session. Call create_session() first.")

        if not file_path.exists():
            return None

        # Preserve relative path structure in backup
        try:
            relative = file_path.relative_to(file_path.anchor)
        except ValueError:
            relative = Path(file_path.name)

        backup_path = self._current_session.session_dir / "files" / relative
        backup_path.parent.mkdir(parents=True, exist_ok=True)

        try:
            shutil.copy2(str(file_path), str(backup_path))
            record = BackupRecord(
                backup_type="file",
                original_path=str(file_path),
                backup_path=str(backup_path),
                description=description or f"File: {file_path.name}",
            )
            self._current_session.records.append(record)
            self._current_session.save_manifest()
            return backup_path

        except (OSError, shutil.Error):
            return None

    def backup_service_state(
        self, service_name: str, start_type: str, description: str = ""
    ) -> None:
        """Record original service start type for potential restore."""
        if not self._current_session:
            raise RuntimeError("No active backup session. Call create_session() first.")

        record = BackupRecord(
            backup_type="service",
            original_path=service_name,
            backup_path=start_type,  # Store the original start type
            description=description or f"Service: {service_name} (was: {start_type})",
        )
        self._current_session.records.append(record)
        self._current_session.save_manifest()

    def backup_startup_entry(
        self, name: str, value: str, source: str, description: str = ""
    ) -> None:
        """Record a startup entry before disabling it."""
        if not self._current_session:
            raise RuntimeError("No active backup session. Call create_session() first.")

        record = BackupRecord(
            backup_type="startup",
            original_path=f"{source}\\{name}",
            backup_path=value,  # Store the original command/path
            description=description or f"Startup: {name}",
        )
        self._current_session.records.append(record)
        self._current_session.save_manifest()

    def list_sessions(self) -> list[BackupSession]:
        """List all available backup sessions, newest first."""
        sessions = []
        if not BACKUP_DIR.exists():
            return sessions

        for session_dir in sorted(BACKUP_DIR.iterdir(), reverse=True):
            manifest = session_dir / "manifest.json"
            if manifest.exists():
                try:
                    sessions.append(BackupSession.load(session_dir.name))
                except (json.JSONDecodeError, KeyError):
                    continue
        return sessions

    def cleanup_old_sessions(self, max_age_days: int = 30) -> int:
        """Remove backup sessions older than max_age_days. Returns count removed."""
        removed = 0
        cutoff = datetime.now()

        for session in self.list_sessions():
            try:
                created = datetime.fromisoformat(session.created_at)
                age = (cutoff - created).days
                if age > max_age_days:
                    shutil.rmtree(session.session_dir, ignore_errors=True)
                    removed += 1
            except (ValueError, OSError):
                continue
        return removed
