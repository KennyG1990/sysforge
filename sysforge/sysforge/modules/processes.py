"""
Process Security Scanner module.

Enumerates active processes, inspects their executables, and flags
suspicious activity based on digital signatures and heuristic paths.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from dataclasses import dataclass
from typing import ClassVar

import psutil

from sysforge.config import Config


@dataclass
class ProcessInfo:
    pid: int
    name: str
    exe_path: str
    username: str
    cpu_percent: float
    mem_mb: float
    signature_status: str = "Unknown"
    is_signed: bool = False
    signer_name: str | None = None
    is_suspicious: bool = False
    suspicious_reasons: list[str] = None

    def __post_init__(self):
        if self.suspicious_reasons is None:
            self.suspicious_reasons = []


class ProcessScanner:
    """Scans and analyzes running processes for security risks."""

    # Paths where typical legitimate software doesn't usually run from
    SUSPICIOUS_PATHS: ClassVar[tuple[str, ...]] = (
        r"\AppData\Local\Temp",
        r"\AppData\Roaming\Temp",
        r"\Windows\Temp",
        r"\Downloads",
        r"\PerfLogs",
    )

    # Publishers we can generally trust without raising warnings
    TRUSTED_PUBLISHERS: ClassVar[tuple[str, ...]] = (
        "Microsoft Corporation",
        "Google LLC",
        "Mozilla Corporation",
        "NVIDIA Corporation",
        "Advanced Micro Devices, Inc.",
        "Intel Corporation",
        "Adobe Inc.",
        "Spotify AB",
        "Discord Inc.",
    )

    def __init__(self, config: Config):
        self.config = config

    def enumerate_processes(self) -> list[ProcessInfo]:
        """Get all running processes that we have access to inspect."""
        processes = []

        for proc in psutil.process_iter(
            ["pid", "name", "exe", "username", "cpu_percent"]
        ):
            try:
                # We skip System Idle Process and System
                if proc.info["pid"] in (0, 4):
                    continue

                exe = proc.info["exe"]
                if not exe:
                    # Can't check signature or path without the executable
                    continue

                mem_info = proc.memory_info()

                info = ProcessInfo(
                    pid=proc.info["pid"],
                    name=proc.info["name"] or "Unknown",
                    exe_path=exe,
                    username=proc.info["username"] or "Unknown",
                    cpu_percent=proc.info.get("cpu_percent", 0.0) or 0.0,
                    mem_mb=mem_info.rss / (1024 * 1024),
                )
                processes.append(info)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue

        return processes

    def verify_signatures(self, processes: list[ProcessInfo]) -> None:
        """Batch verify digital signatures of executable files using PowerShell."""
        unique_paths = {p.exe_path for p in processes if os.path.exists(p.exe_path)}
        if not unique_paths:
            return

        # Write paths to a temp file to avoid CLI length limits
        fd, temp_path = tempfile.mkstemp(suffix=".txt", prefix="sysforge_paths_")
        with os.fdopen(fd, "w", encoding="utf-16") as f:
            for path in unique_paths:
                f.write(f"{path}\n")

        # PowerShell script to read paths and get signatures
        ps_script = f"""
        $paths = Get-Content -LiteralPath '{temp_path}'
        $results = @()
        foreach ($p in $paths) {{
            if (Test-Path -LiteralPath $p) {{
                $sig = Get-AuthenticodeSignature -LiteralPath $p
                $signer = $null
                if ($sig.SignerCertificate) {{
                    $subject = $sig.SignerCertificate.Subject
                    if ($subject -match 'CN=([^,]+)') {{
                        $signer = $matches[1]
                    }} else {{
                        $signer = $subject
                    }}
                }}
                
                $results += @{{
                    Path = [string]$p
                    Status = $sig.Status.ToString()
                    Signer = $signer
                }}
            }}
        }}
        $results | ConvertTo-Json -Compress
        """

        try:
            result = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
                capture_output=True,
                text=True,
                check=False,
            )

            if result.returncode == 0 and result.stdout.strip():
                try:
                    # Output might be a single dict or a list of dicts
                    sig_data = json.loads(result.stdout)

                    if isinstance(sig_data, dict):
                        sig_data = [sig_data]

                    # Map results back to paths
                    sig_map = {
                        item["Path"]: item for item in sig_data if "Path" in item
                    }

                    for p in processes:
                        if p.exe_path in sig_map:
                            data = sig_map[p.exe_path]
                            status = data.get("Status", "Unknown")
                            p.signature_status = status
                            p.is_signed = status == "Valid"
                            p.signer_name = data.get("Signer")
                except json.JSONDecodeError:
                    pass

        finally:
            # Clean up temp file
            try:
                os.remove(temp_path)
            except OSError:
                pass

    def check_heuristics(self, processes: list[ProcessInfo]) -> None:
        """Apply path and signature heuristics to determine risk."""
        for p in processes:
            # Check Path
            path_lower = p.exe_path.lower()
            for susp_path in self.SUSPICIOUS_PATHS:
                if susp_path.lower() in path_lower:
                    p.is_suspicious = True
                    p.suspicious_reasons.append(
                        f"Running from suspicious location: {susp_path}"
                    )
                    break

            # Check Signature
            if not p.is_signed:
                p.is_suspicious = True
                if p.signature_status == "HashMismatch":
                    p.suspicious_reasons.append(
                        "Digital signature hash mismatch! (File manipulated?)"
                    )
                elif p.signature_status == "NotSigned":
                    p.suspicious_reasons.append("Unsigned executable")
                else:
                    p.suspicious_reasons.append(
                        f"Signature error: {p.signature_status}"
                    )

    def scan(self) -> list[ProcessInfo]:
        """Main entry point: enumerate, check sigs, check heuristics."""
        processes = self.enumerate_processes()
        self.verify_signatures(processes)
        self.check_heuristics(processes)

        # Sort so suspicious ones are at the top, then by CPU/Memory
        return sorted(processes, key=lambda p: (not p.is_suspicious, -p.mem_mb))
