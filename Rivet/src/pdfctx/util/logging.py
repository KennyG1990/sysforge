from __future__ import annotations

import logging
from pathlib import Path


def configure_logging(*, cache_dir: Path, debug: bool) -> None:
    """Configure a persistent, file-backed logger for long-running commands.

    Rationale: users may not be able to monitor terminals; we persist warnings/errors
    to `<cache_dir>/run.log` for later inspection.
    """

    cache_dir.mkdir(parents=True, exist_ok=True)
    log_path = cache_dir / "run.log"

    logger = logging.getLogger("pdfctx")
    logger.setLevel(logging.DEBUG if debug else logging.INFO)
    logger.propagate = False

    # Avoid duplicate handlers if multiple commands run in-process.
    for h in list(logger.handlers):
        logger.removeHandler(h)

    fh = logging.FileHandler(str(log_path), encoding="utf-8")
    fh.setLevel(logging.DEBUG if debug else logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    fh.setFormatter(fmt)
    logger.addHandler(fh)

