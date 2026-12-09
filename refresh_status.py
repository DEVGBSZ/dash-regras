"""Estado persistente e resumido da última tentativa por fonte de dados."""

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path

from data_paths import refresh_status_path, team_cache_path
from jira_data import LOCAL_ZONE, get_data


SOURCES = (
    ("regras", "Jira Regras"),
    ("procedimentos", "Jira PdC"),
    ("equipes", "Equipes"),
    ("cartas", "Cartas"),
)


def read_status():
    try:
        value = json.loads(refresh_status_path().read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def save_status(results, attempted_at):
    path = refresh_status_path()
    previous = read_status()
    for key, success in results.items():
        entry = dict(previous.get(key) or {})
        if key == "cartas" and entry.get("origin") != "jira":
            entry.pop("last_success", None)
        entry.update(last_attempt=attempted_at, ok=bool(success))
        if key == "cartas":
            entry["origin"] = "jira"
        if success:
            entry["last_success"] = attempted_at
        previous[key] = entry
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix="refresh_status_", suffix=".json", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as temporary:
            json.dump(previous, temporary, ensure_ascii=False)
        os.replace(temporary_name, path)
    finally:
        Path(temporary_name).unlink(missing_ok=True)


def _file_stamp(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value.get("synced_at")
    except (OSError, ValueError, TypeError):
        return None


def _label(stamp):
    if not stamp:
        return "sem dados"
    try:
        value = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        if value.tzinfo is None:
            value = value.replace(tzinfo=LOCAL_ZONE)
        return value.astimezone(LOCAL_ZONE).strftime("%d/%m %H:%M")
    except (ValueError, TypeError, AttributeError):
        return "data indisponível"


def source_status_labels():
    data = get_data()
    report = read_status()
    jira_stamp = data.get("synced_at")
    jira_stamp = jira_stamp.isoformat() if jira_stamp else None
    feeds = data.get("feeds", {})
    stamps = {
        "regras": feeds.get("regras", {}).get("synced_at") or (jira_stamp if feeds.get("regras", {}).get("state") == "ok" else None),
        "procedimentos": feeds.get("procedimentos", {}).get("synced_at") or (jira_stamp if feeds.get("procedimentos", {}).get("state") == "ok" else None),
        "equipes": _file_stamp(team_cache_path()),
        "cartas": feeds.get("cartas", {}).get("synced_at") or (jira_stamp if feeds.get("cartas", {}).get("state") == "ok" else None),
    }
    labels = []
    for key, name in SOURCES:
        entry = report.get(key) or {}
        if key == "cartas" and (entry.get("origin") != "jira" or "cartas" not in feeds):
            entry = {}
        stamp = entry.get("last_success") or stamps[key]
        label = f"{name}: {_label(stamp)}"
        if entry.get("ok") is False:
            label += " · falhou na última tentativa"
        labels.append(label)
    if os.environ.get("RAILWAY_ENVIRONMENT_NAME") and not (
        os.environ.get("RAILWAY_VOLUME_MOUNT_PATH") or os.environ.get("DASHBOARD_DATA_DIR")
    ):
        labels.append("Armazenamento: volume persistente não conectado")
    return labels
