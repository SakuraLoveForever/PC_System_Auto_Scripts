"""Portable settings, migration and atomic persistence; no Tk dependency."""
from __future__ import annotations

import json
import logging
import logging.handlers
import os
import re
import sys
from pathlib import Path
from typing import List

from i18n import DEFAULT_LANG
from styles import DEFAULT_STYLE, STYLES
from power_manager import set_unsupported_targets

log = logging.getLogger("pc_auto_scripts")

if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILENAME = "config.json"
ICON_FILE = BASE_DIR / "app_icon.ico"

APP_DIR_NAME = "PC_System_Auto_Scripts"

CONFIG_DEFAULTS = {
    "ui_motion": "on",
    "style": DEFAULT_STYLE,
    "language": DEFAULT_LANG,
    "monitor_enabled": False,
    "check_interval": 60,
    "target_guid": "",
    "minimize_to_tray": True,
    "start_to_tray": True,
    "col_widths": [0.24, 0.43, 0.12, 0.18],
    "setup_completed": False,
    # Guids Windows refused to activate (usually shadowed built-in templates).
    "unsupported_targets": [],
}

INT_MIN, INT_MAX = 10, 3600
COL_MIN_VALUE, COL_MAX_VALUE = 0.02, 0.9
COL_LEN = 4

CONFIG_FILE_ERROR = ""

_GUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def _dir_is_writable(path: Path) -> bool:
    probe = path / ".pc_auto_scripts_write_test"
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def _resolve_data_dir() -> Path:
    """Data directory: explicit override, then the portable folder, then the profile.

    The override (``PC_AUTO_SCRIPTS_DATA_DIR``) keeps automated checks and shared
    installs from ever writing into the application folder.
    """
    override = os.environ.get("PC_AUTO_SCRIPTS_DATA_DIR", "").strip()
    if override:
        try:
            path = Path(override).expanduser()
            path.mkdir(parents=True, exist_ok=True)
            return path
        except OSError:
            log.warning("PC_AUTO_SCRIPTS_DATA_DIR=%s is not usable; falling back", override)
    if _dir_is_writable(BASE_DIR):
        return BASE_DIR
    local = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or ""
    fallback = Path(local) / APP_DIR_NAME if local else Path.home() / f".{APP_DIR_NAME}"
    try:
        fallback.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return fallback


DATA_DIR = _resolve_data_dir()


def _resolve_config_file() -> Path:
    """config.json next to the exe, or the user-profile copy when read-only."""
    portable = BASE_DIR / CONFIG_FILENAME
    if DATA_DIR == BASE_DIR:
        return portable
    migrated = DATA_DIR / CONFIG_FILENAME
    override = os.environ.get("PC_AUTO_SCRIPTS_DATA_DIR", "").strip()
    if override and DATA_DIR == Path(override).expanduser():
        return migrated
    if portable.exists() and not migrated.exists():
        try:
            migrated.write_text(portable.read_text(encoding="utf-8"), encoding="utf-8")
        except OSError:
            pass
    return migrated


CONFIG_FILE = _resolve_config_file()



def setup_logging() -> None:
    """Rolling log file in the data directory; never fatal if unavailable."""
    if log.handlers:
        return
    log.setLevel(logging.INFO)
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            DATA_DIR / "pc_auto_scripts.log", maxBytes=512 * 1024,
            backupCount=3, encoding="utf-8")
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s: %(message)s"))
        log.addHandler(handler)
    except OSError:
        pass


def _coerce_bool(value, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "1", "yes", "on"):
            return True
        if lowered in ("false", "0", "no", "off"):
            return False
    return default


def _coerce_interval(value, default: int) -> int:
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return default
    if number < INT_MIN or number > INT_MAX:
        return default
    return number


def _coerce_guid(value) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return text.lower() if _GUID_RE.match(text) else ""


def _coerce_choice(value, allowed, default: str) -> str:
    text = str(value or "").strip()
    return text if text in allowed else default


def _coerce_col_widths(value) -> List[float]:
    if not isinstance(value, (list, tuple)) or len(value) != COL_LEN:
        return list(CONFIG_DEFAULTS["col_widths"])
    widths: List[float] = []
    for entry in value:
        try:
            number = float(entry)
        except (TypeError, ValueError):
            return list(CONFIG_DEFAULTS["col_widths"])
        if number != number or number < COL_MIN_VALUE or number > COL_MAX_VALUE:
            return list(CONFIG_DEFAULTS["col_widths"])
        widths.append(number)
    return widths


def _should_start_to_tray(cfg: dict, args) -> bool:
    return "--startup" in args and bool(cfg.get("start_to_tray", True))


def _normalize_config(raw) -> dict:
    """Validate an arbitrary JSON object into a complete, usable config."""
    cfg = dict(CONFIG_DEFAULTS)
    if not isinstance(raw, dict):
        return cfg

    cfg["style"] = _coerce_choice(raw.get("ui_theme"), STYLES, DEFAULT_STYLE)
    if "ui_theme" in raw:
        cfg["ui_theme"] = cfg["style"]
    cfg["language"] = DEFAULT_LANG
    cfg["monitor_enabled"] = _coerce_bool(raw.get("monitor_enabled"), CONFIG_DEFAULTS["monitor_enabled"])
    cfg["check_interval"] = _coerce_interval(raw.get("check_interval"), CONFIG_DEFAULTS["check_interval"])
    cfg["target_guid"] = _coerce_guid(raw.get("target_guid"))
    cfg["minimize_to_tray"] = _coerce_bool(raw.get("minimize_to_tray"), True)
    cfg["start_to_tray"] = _coerce_bool(raw.get("start_to_tray"), True)
    cfg["ui_motion"] = _coerce_choice(raw.get("ui_motion"), ("on", "off", "system"), "on")
    cfg["col_widths"] = _coerce_col_widths(raw.get("col_widths"))
    cfg["setup_completed"] = _coerce_bool(raw.get("setup_completed"), False)
    cfg["unsupported_targets"] = _coerce_guid_list(raw.get("unsupported_targets"))
    return cfg


def _coerce_guid_list(value) -> List[str]:
    if not isinstance(value, (list, tuple)):
        return []
    guids = []
    for entry in value:
        guid = _coerce_guid(entry)
        if guid and guid not in guids:
            guids.append(guid)
    return guids


def load_config() -> dict:
    """Load and validate config.json.

    New configurations leave automatic monitoring disabled until setup opts in.
    """
    global CONFIG_FILE_ERROR
    CONFIG_FILE_ERROR = ""
    first_run = not CONFIG_FILE.exists()
    raw = None
    if not first_run:
        try:
            raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            CONFIG_FILE_ERROR = f"config.json 解析失败，已回退默认值 ({exc})"
            _quarantine_config()
        except OSError as exc:
            CONFIG_FILE_ERROR = f"无法读取 config.json：{exc}"
    cfg = _normalize_config(raw)
    set_unsupported_targets(cfg.get("unsupported_targets"))
    if first_run or CONFIG_FILE_ERROR:
        ok, error = save_config(cfg)
        if not ok:
            CONFIG_FILE_ERROR = CONFIG_FILE_ERROR or error
    return cfg


def _quarantine_config(keep: bool = True) -> None:
    """Keep a copy of a damaged config so the user can inspect it."""
    if not keep or not CONFIG_FILE.exists():
        return
    try:
        CONFIG_FILE.replace(CONFIG_FILE.with_suffix(".json.corrupt"))
    except OSError:
        pass


def save_config(cfg: dict) -> tuple:
    """Write config atomically. Returns (ok, error_message)."""
    temp = CONFIG_FILE.with_suffix(".json.tmp")
    try:
        payload = json.dumps(dict(cfg), indent=2, ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        return False, f"配置内容无法序列化：{exc}"
    try:
        CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(temp, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, CONFIG_FILE)
        return True, ""
    except OSError as exc:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass
        log.warning("config save failed: %s", exc)
        return False, f"无法保存配置到 {CONFIG_FILE}：{exc}"
