"""Configuration management — TOML config loader with safe defaults."""

import sys
from dataclasses import dataclass, field
from pathlib import Path

# tomllib is stdlib in 3.11+, tomli is the backport for 3.10
if sys.version_info >= (3, 11):
    import tomllib
else:
    try:
        import tomli as tomllib
    except ImportError:
        tomllib = None  # type: ignore


SYSFORGE_DIR = Path.home() / ".sysforge"
DEFAULT_CONFIG_PATH = SYSFORGE_DIR / "config.toml"

DEFAULT_CONFIG_TOML = """\
[general]
dry_run_default = true
log_dir = "~/.sysforge/logs"
backup_retention_days = 30

[temp]
max_age_days = 0
include_windows_old = false
include_delivery_opt = true

[browser]
clean_cookies = false
clean_history = false
close_browser_warning = true

[registry]
auto_backup = true
max_backup_count = 10

[duplicates]
min_file_size = 1024
default_paths = ["~/Documents", "~/Downloads", "~/Pictures", "~/Videos"]
exclude_patterns = ["node_modules", ".git", "__pycache__", ".venv"]

[services]
never_disable = ["wuauserv", "WinDefend", "EventLog", "RpcSs", "Dhcp", "DcomLaunch"]
"""


@dataclass
class GeneralConfig:
    dry_run_default: bool = True
    log_dir: str = "~/.sysforge/logs"
    backup_retention_days: int = 30


@dataclass
class TempConfig:
    max_age_days: int = 0
    include_windows_old: bool = False
    include_delivery_opt: bool = True


@dataclass
class BrowserConfig:
    clean_cookies: bool = False
    clean_history: bool = False
    close_browser_warning: bool = True


@dataclass
class RegistryConfig:
    auto_backup: bool = True
    max_backup_count: int = 10


@dataclass
class DuplicatesConfig:
    min_file_size: int = 1024
    default_paths: list[str] = field(
        default_factory=lambda: ["~/Documents", "~/Downloads", "~/Pictures", "~/Videos"]
    )
    exclude_patterns: list[str] = field(
        default_factory=lambda: ["node_modules", ".git", "__pycache__", ".venv"]
    )


@dataclass
class ServicesConfig:
    never_disable: list[str] = field(
        default_factory=lambda: [
            "wuauserv",
            "WinDefend",
            "EventLog",
            "RpcSs",
            "Dhcp",
            "DcomLaunch",
        ]
    )


@dataclass
class Config:
    """Root configuration object with all section configs."""

    general: GeneralConfig = field(default_factory=GeneralConfig)
    temp: TempConfig = field(default_factory=TempConfig)
    browser: BrowserConfig = field(default_factory=BrowserConfig)
    registry: RegistryConfig = field(default_factory=RegistryConfig)
    duplicates: DuplicatesConfig = field(default_factory=DuplicatesConfig)
    services: ServicesConfig = field(default_factory=ServicesConfig)

    @classmethod
    def load(cls, config_path: Path | None = None) -> "Config":
        """
        Load config from TOML file, falling back to defaults.
        Creates default config file if it doesn't exist.
        """
        path = config_path or DEFAULT_CONFIG_PATH

        if not path.exists():
            cls._create_default_config(path)
            return cls()

        if tomllib is None:
            # No TOML parser available, use defaults
            return cls()

        try:
            with open(path, "rb") as f:
                raw = tomllib.load(f)
        except Exception:
            return cls()

        return cls._from_dict(raw)

    @classmethod
    def _from_dict(cls, raw: dict) -> "Config":
        """Build Config from a parsed TOML dict, with defaults for missing keys."""
        config = cls()

        if "general" in raw:
            g = raw["general"]
            config.general = GeneralConfig(
                dry_run_default=g.get("dry_run_default", True),
                log_dir=g.get("log_dir", "~/.sysforge/logs"),
                backup_retention_days=g.get("backup_retention_days", 30),
            )

        if "temp" in raw:
            t = raw["temp"]
            config.temp = TempConfig(
                max_age_days=t.get("max_age_days", 0),
                include_windows_old=t.get("include_windows_old", False),
                include_delivery_opt=t.get("include_delivery_opt", True),
            )

        if "browser" in raw:
            b = raw["browser"]
            config.browser = BrowserConfig(
                clean_cookies=b.get("clean_cookies", False),
                clean_history=b.get("clean_history", False),
                close_browser_warning=b.get("close_browser_warning", True),
            )

        if "registry" in raw:
            r = raw["registry"]
            config.registry = RegistryConfig(
                auto_backup=r.get("auto_backup", True),
                max_backup_count=r.get("max_backup_count", 10),
            )

        if "duplicates" in raw:
            d = raw["duplicates"]
            config.duplicates = DuplicatesConfig(
                min_file_size=d.get("min_file_size", 1024),
                default_paths=d.get("default_paths", config.duplicates.default_paths),
                exclude_patterns=d.get(
                    "exclude_patterns", config.duplicates.exclude_patterns
                ),
            )

        if "services" in raw:
            s = raw["services"]
            config.services = ServicesConfig(
                never_disable=s.get("never_disable", config.services.never_disable),
            )

        return config

    @staticmethod
    def _create_default_config(path: Path) -> None:
        """Write the default config file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(DEFAULT_CONFIG_TOML, encoding="utf-8")

    def get_log_dir(self) -> Path:
        """Resolve the log directory path."""
        return Path(self.general.log_dir).expanduser()

    def get_duplicate_paths(self) -> list[Path]:
        """Resolve duplicate scan paths."""
        return [Path(p).expanduser() for p in self.duplicates.default_paths]
