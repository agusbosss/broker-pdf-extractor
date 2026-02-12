import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple


def get_app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_documents_fallback_dir() -> Path:
    user_profile = Path(os.environ.get("USERPROFILE", str(Path.home())))
    return user_profile / "Documents" / "BrokerPdfExtractor"


def _can_write_in_dir(directory: Path) -> bool:
    directory.mkdir(parents=True, exist_ok=True)
    test_file = directory / f".__write_test_{datetime.now().strftime('%Y%m%d%H%M%S%f')}"
    try:
        with open(test_file, "w", encoding="utf-8") as f:
            f.write("ok")
        test_file.unlink(missing_ok=True)
        return True
    except PermissionError:
        return False


def resolve_output_dir() -> Tuple[Path, bool, Optional[str]]:
    app_dir = get_app_dir()
    if _can_write_in_dir(app_dir):
        return app_dir, False, None

    fallback = get_documents_fallback_dir()
    fallback.mkdir(parents=True, exist_ok=True)
    msg = "No pude escribir junto al ejecutable, guardé en Documents\\BrokerPdfExtractor."
    return fallback, True, msg


def get_log_path(base_dir: Path) -> Path:
    log_dir = base_dir / "out"
    log_dir.mkdir(parents=True, exist_ok=True)
    return log_dir / "log.txt"
