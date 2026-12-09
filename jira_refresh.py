"""Atualização assíncrona e segura do snapshot usado pelo dashboard."""

import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from datetime import datetime, timezone
from threading import Lock, Thread

from data_paths import snapshot_path, team_cache_path
from jira_data import LOCAL_ZONE, get_data, invalidate_cache
from refresh_status import save_status
from sync_jira import sync_snapshot
from team_members import load_team_scope, sync_team_scope


_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="jira-refresh")
_lock = Lock()
_state = {
    "running": False,
    "progress": 0,
    "message": "Dados locais prontos.",
    "error": None,
    "version": None,
    "finished_at": None,
}


def _set_state(**changes):
    with _lock:
        _state.update(changes)


def refresh_state():
    with _lock:
        return deepcopy(_state)


def _progress(message, completed, total):
    percentage = min(90, round(completed / total * 90)) if total else 0
    with _lock:
        _state["progress"] = max(_state["progress"], percentage)
        _state["message"] = message


def _refresh():
    failures = []
    results = {key: False for key in ("regras", "procedimentos", "equipes", "cartas")}
    team_warning = ""
    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="dashboard-source") as sources:
        jobs = {
            sources.submit(sync_snapshot, progress_callback=_progress): "jira",
            sources.submit(sync_team_scope): "equipes",
        }
        for future in as_completed(jobs):
            source = jobs[future]
            try:
                value = future.result()
                if source == "jira":
                    for feed in ("regras", "procedimentos", "cartas"):
                        state = value.get(feed, {}).get("state")
                        results[feed] = state == "ok"
                        if state == "not_configured":
                            failures.append(f"Jira {feed} (feed não configurado)")
                        elif state == "partial":
                            failures.append(f"Jira {feed} (campos incompletos)")
                        elif state == "stale":
                            reason = value.get(feed, {}).get("reason")
                            detail = ("Appfire retornou páginas vazias" if reason == "empty_pagination" else
                                      "tempo limite do Appfire" if reason == "timeout" else
                                      "base anterior preservada")
                            failures.append(f"Jira {feed} ({detail}; base anterior preservada)" if reason in
                                            ("empty_pagination", "timeout") else f"Jira {feed} ({detail})")
                else:
                    results[source] = True
            except Exception as error:
                if source == "jira":
                    failures.append(f"Jira ({type(error).__name__})")
                elif source == "equipes":
                    team_warning = (" A última lista válida das equipes foi mantida." if load_team_scope() else
                                    " Configure ATLASSIAN_EMAIL e ATLASSIAN_API_TOKEN para liberar os membros da área.")
                    failures.append("equipes Atlassian")
            with _lock:
                _state["progress"] = max(_state["progress"], 92 if source == "jira" else 5)
                _state["message"] = f"{source.capitalize()} concluído; verificando as demais fontes…"

    try:
        save_status(results, datetime.now(timezone.utc).isoformat())
    except OSError:
        failures.append("registro do estado da sincronização")

    try:
        _set_state(progress=95, message="Aplicando os dados atualizados ao dashboard…")
        invalidate_cache()
        get_data()
        finished = datetime.now(LOCAL_ZONE)
        version = finished.isoformat()
        message = (
            "Atualização parcial; bases anteriores preservadas para: " + ", ".join(failures) + "." + team_warning
            if failures else f"Jira e equipes atualizados em {finished.strftime('%d/%m/%Y às %H:%M')}."
        )
        _set_state(running=False, progress=100,
                   message=message, error="; ".join(failures) if failures else None,
                   version=version, finished_at=finished.isoformat())
    except Exception as error:
        _set_state(running=False, message="Não foi possível recarregar o dashboard. As bases anteriores foram preservadas.",
                   error=type(error).__name__, finished_at=datetime.now(LOCAL_ZONE).isoformat())


def start_refresh():
    with _lock:
        if _state["running"]:
            return deepcopy(_state)
        _state.update(running=True, progress=0, message="Iniciando atualização dos feeds Jira e equipes…", error=None)
    _executor.submit(_refresh)
    return refresh_state()


def start_automatic_refresh():
    """Atualiza ao iniciar com base antiga e, depois, no intervalo configurado."""
    default_minutes = "30" if os.environ.get("RAILWAY_ENVIRONMENT_NAME") else "0"
    try:
        minutes = float(os.environ.get("DASHBOARD_AUTO_SYNC_MINUTES", default_minutes))
    except ValueError:
        minutes = 0
    if minutes <= 0:
        return
    interval = max(300, minutes * 60)

    def schedule():
        path = snapshot_path()
        team_credentials = os.environ.get("ATLASSIAN_EMAIL") and os.environ.get("ATLASSIAN_API_TOKEN")
        if (not path.exists() or time.time() - path.stat().st_mtime >= interval or
                "cartas" not in get_data().get("feeds", {}) or
                (team_credentials and not team_cache_path().exists())):
            start_refresh()
        while True:
            time.sleep(interval)
            start_refresh()

    Thread(target=schedule, name="dashboard-auto-refresh", daemon=True).start()
