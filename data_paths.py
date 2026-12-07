"""Localização dos dados gerados pelo dashboard, inclusive no volume da Railway."""

import os
from pathlib import Path


APP_DIR = Path(__file__).resolve().parent


def data_path(filename, override=None):
    if override and os.environ.get(override):
        return Path(os.environ[override]).expanduser()
    root = os.environ.get("DASHBOARD_DATA_DIR") or os.environ.get("RAILWAY_VOLUME_MOUNT_PATH")
    return Path(root).expanduser() / filename if root else APP_DIR / filename


def snapshot_path():
    return data_path("jira_snapshot.duckdb", "JIRA_SNAPSHOT_PATH")


def team_cache_path():
    return data_path("team_members_cache.json", "ATLASSIAN_TEAM_CACHE_PATH")


def letters_cache_path():
    return data_path("sharepoint_cards_cache.json", "SHAREPOINT_CARDS_CACHE_PATH")


def refresh_status_path():
    return data_path("refresh_status.json", "DASHBOARD_REFRESH_STATUS_PATH")
