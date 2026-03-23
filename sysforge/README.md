# SysForge

**No-nonsense Windows system optimizer.** No bloat, no telemetry, no upsells. Just real cleaning, real metrics, and real performance gains.

---

## Quick Start

```bash
# Install dependencies
cd sysforge
pip install -r requirements.txt

# Scan your system (dry-run — nothing gets deleted)
python -m sysforge.main scan

# Clean with confirmation prompt
python -m sysforge.main clean --execute

# Clean specific modules only
python -m sysforge.main clean --modules temp,browser --execute
```

---

## Installation

### Requirements

- **Windows 10 or later**
- **Python 3.10+**
- **Administrator privileges** for registry cleaning, service management, and Prefetch cleanup (other features work without admin)

### Setup

```bash
git clone <repo-url>
cd sysforge
pip install -r requirements.txt
```

A default config file is auto-created at `~/.sysforge/config.toml` on first run.

---

## Commands

### `scan` — Preview what would be cleaned

Scans your system and reports all junk files, orphaned entries, and optimization opportunities — **without deleting anything**.

```bash
python -m sysforge.main scan                      # Scan all modules
python -m sysforge.main scan --modules temp        # Scan temp files only
python -m sysforge.main scan --modules temp,browser  # Scan multiple modules
```

**This is always safe to run.** Nothing is modified.

---

### `clean` — Scan and clean

Scans first, shows you exactly what will be cleaned, then asks for confirmation before doing anything.

```bash
# Dry run (default) — shows what WOULD be cleaned
python -m sysforge.main clean

# Actually clean — prompts for yes/no confirmation
python -m sysforge.main clean --execute

# Clean specific modules
python -m sysforge.main clean --modules temp,browser --execute
```

> **Safety:** Without `--execute`, nothing is deleted. With `--execute`, you still get a confirmation prompt before anything happens.

---

### `startup` — Manage startup programs

```bash
python -m sysforge.main startup list               # List all startup entries
python -m sysforge.main startup disable "Spotify"   # Disable a startup entry
python -m sysforge.main startup enable "Spotify"    # Re-enable a startup entry
```

Sources checked:

- Registry: `HKCU\...\Run`, `HKLM\...\Run`
- Startup folders (user + all users)
- Scheduled tasks

---

### `services` — Manage Windows services

```bash
python -m sysforge.main services list              # List running services with categorization
python -m sysforge.main services disable DiagTrack  # Disable a bloat service
python -m sysforge.main services restore DiagTrack  # Restore original start type
```

Services are categorized as **essential**, **optional**, or **bloat**. Essential services are protected and cannot be disabled through SysForge.

> **Note:** Service changes require admin privileges and a reboot.

---

### `duplicates` — Find duplicate files

```bash
python -m sysforge.main duplicates                            # Scan default dirs
python -m sysforge.main duplicates --path "C:\Users\You\Downloads"  # Scan specific dir
python -m sysforge.main duplicates --keep newest              # Auto-keep newest copy
```

Uses a 3-pass algorithm for performance:

1. Group by file size
2. Compare first 4KB hash (fast reject)
3. Full SHA-256 only for probable matches

---

### `disk` — Analyze disk space

```bash
python -m sysforge.main disk                       # Default: files >100MB, older than 180 days
python -m sysforge.main disk --large 500MB         # Find files over 500MB
python -m sysforge.main disk --old 30              # Find files not modified in 30 days
```

---

### `network` — Network utilities

```bash
python -m sysforge.main network flush-dns          # Flush DNS cache
python -m sysforge.main network reset-winsock       # Reset Winsock catalog (admin)
python -m sysforge.main network reset-tcpip         # Reset TCP/IP stack (admin)
python -m sysforge.main network renew-ip            # Release and renew IP address
```

---

### `rollback` — Undo previous changes

Every clean operation creates a backup session. You can view and restore them.

```bash
python -m sysforge.main rollback --list            # List all backup sessions
python -m sysforge.main rollback --session last --execute  # Rollback most recent session
python -m sysforge.main rollback --session 2026-03-21_001612 --execute  # Rollback specific session
```

> Without `--execute`, rollback shows what would be restored (dry-run).

---

### `config` — View configuration

```bash
python -m sysforge.main config show                # Print current config
python -m sysforge.main config path                # Print config file path
```

---

## Configuration

Config lives at `~/.sysforge/config.toml`. Auto-created on first run with safe defaults.

```toml
[general]
dry_run_default = true          # Always preview before deleting
log_dir = "~/.sysforge/logs"
backup_retention_days = 30

[temp]
max_age_days = 0                # 0 = clean all, N = only files older than N days
include_windows_old = false     # Dangerous — requires explicit opt-in
include_delivery_opt = true

[browser]
clean_cookies = false           # Never clean cookies by default
clean_history = false           # Never clean history by default
close_browser_warning = true    # Warn if browser is running during clean

[registry]
auto_backup = true              # Always backup registry before changes
max_backup_count = 10

[duplicates]
min_file_size = 1024            # Skip files under 1KB
default_paths = ["~/Documents", "~/Downloads", "~/Pictures", "~/Videos"]
exclude_patterns = ["node_modules", ".git", "__pycache__", ".venv"]

[services]
never_disable = ["wuauserv", "WinDefend", "EventLog", "RpcSs"]
```

---

## Available Modules

| Module        | CLI Name     | What it cleans                                                          | Admin?  |
| ------------- | ------------ | ----------------------------------------------------------------------- | ------- |
| Temp Files    | `temp`       | Windows temp dirs, Prefetch, crash dumps, thumbnail caches, Recycle Bin | Partial |
| Browser Cache | `browser`    | Chrome, Edge, Firefox, Brave cache files                                | No      |
| Registry      | `registry`   | Dead uninstall entries, orphaned file extensions, stale DLLs            | Yes     |
| Startup       | `startup`    | Manage auto-start programs from registry + startup folders              | Partial |
| Services      | `services`   | Identify and disable bloat Windows services                             | Yes     |
| Duplicates    | `duplicates` | Find and remove duplicate files by content hash                         | No      |
| Disk Analyzer | `disk`       | Find large and old files consuming disk space                           | No      |
| Network       | `network`    | DNS flush, Winsock reset, TCP/IP reset                                  | Partial |

---

## Safety

### Scan-First Principle

Every clean operation starts with a scan. You always see exactly what will be affected before any action is taken.

### Dry-Run by Default

Running `clean` without `--execute` only shows what _would_ be cleaned. Nothing is modified.

### Backup & Rollback

- **Registry:** Exported to `.reg` files before any modification
- **Services:** Original start type recorded before changes
- **Sessions:** Every clean creates a timestamped backup session
- **Rollback:** `sysforge rollback --session <id> --execute` restores from any session

### Protected Items

- Cookies and browser history are **never** cleaned unless explicitly opted in via config
- Essential Windows services (`WinDefend`, `EventLog`, etc.) are protected from disabling
- `Windows.old` is never cleaned unless explicitly enabled in config

---

## Project Structure

```
sysforge/
├── main.py                  # CLI entry point
├── config.py                # TOML config loader
├── core/
│   ├── scanner.py           # Scan engine + BaseModule interface
│   ├── cleaner.py           # Execution engine with rollback
│   └── reporter.py          # System metrics + rich reports
├── modules/
│   ├── temp_files.py        # Temp & cache cleaning
│   ├── browser_cache.py     # Browser data cleaning
│   ├── registry.py          # Registry orphan cleanup
│   ├── startup.py           # Startup manager
│   ├── services.py          # Service bloat detector
│   ├── duplicates.py        # Duplicate file finder
│   ├── disk_analyzer.py     # Large/old file discovery
│   └── network.py           # Network stack utilities
├── safety/
│   ├── backup.py            # Backup manager
│   └── rollback.py          # Session-based undo
├── utils/
│   ├── privileges.py        # UAC elevation
│   ├── platform_check.py    # OS detection
│   └── formatting.py        # Rich terminal helpers
└── tests/                   # pytest suite
```

---

## License

MIT
