"""Atualiza a base isolada da tela principal com leituras do feed Jira existente."""

import json
import os
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import requests
from data_paths import snapshot_path
from letters_data import normalize_letters

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))
from etl import fetch_odata_entity, get_feed_configuration

SNAPSHOT_PATH = snapshot_path()
ENTITIES = {"issues": "Issues", "comments": "Comments", "history": "History",
            "categorias": "Categorias", "subtarefas": "Subtarefas", "palavras_chave": "Palavras-chave"}
PROCEDURES_ENTITIES = {key: ENTITIES[key] for key in ("issues", "history")}
LETTERS_ENTITIES = {"issues": "Issues"}
FEED_ENTITIES = {"regras": ENTITIES, "procedimentos": PROCEDURES_ENTITIES,
                 "cartas": LETTERS_ENTITIES}
LETTERS_INITIATIVE_KEY = "CARTA-15"  # Controle de Processos


def _active_letter_details(email, token, site):
    """Consulta cartas e campos adicionais em uma unica busca paginada no Jira."""
    jql = (f'project = CARTA AND issuekey in portfolioChildIssuesOf("{LETTERS_INITIATIVE_KEY}") '
           'AND issuetype in ("Carta Recebida", "Carta Enviada")')
    details = {}
    page_token = None
    with requests.Session() as session:
        while True:
            params = {"jql": jql, "fields": "key,assignee,issuelinks,customfield_10159", "maxResults": 100}
            if page_token:
                params["nextPageToken"] = page_token
            response = session.get(
                f"{site}/rest/api/3/search/jql", params=params,
                auth=(email, token), headers={"Accept": "application/json"}, timeout=20,
            )
            response.raise_for_status()
            page = response.json()
            for issue in page.get("issues", []):
                if issue.get("key"):
                    details[issue["key"]] = issue.get("fields") or {}
            if page.get("isLast", True):
                return details
            page_token = page.get("nextPageToken")
            if not page_token:
                raise ValueError("Pagina do Jira sem token de continuacao")


def _filter_active_letters(frame):
    email = os.environ.get("ATLASSIAN_EMAIL", "").strip()
    token = os.environ.get("ATLASSIAN_API_TOKEN", "").strip()
    if not email or not token:
        # No computador local, o conector Appfire deve ter a JQL restrita.
        # Sem credenciais Jira nao ha como confirmar a iniciativa de cada issue.
        return frame
    site = os.environ.get("ATLASSIAN_JIRA_SITE", "https://centraldeservicosccee.atlassian.net").rstrip("/")
    details = _active_letter_details(email, token, site)
    key_column = next((column for column in ("chave", "issue_key", "key") if column in frame), None)
    if key_column is None:
        raise ValueError("Feed de Cartas sem chave Jira")
    filtered = frame.loc[frame[key_column].isin(details)].copy()
    for index, key in filtered[key_column].items():
        fields = details[key]
        assignee = (fields.get("assignee") or {}).get("displayName")
        if assignee:
            filtered.at[index, "responsavel_name"] = assignee
        category = fields.get("customfield_10159") or {}
        if category.get("value"):
            filtered.at[index, "tipo_carta"] = category["value"]
        links = []
        for link in fields.get("issuelinks") or []:
            related = link.get("outwardIssue") or link.get("inwardIssue") or {}
            if related.get("key"):
                links.append({"key": related["key"], "title": related.get("fields", {}).get("summary") or ""})
        filtered.at[index, "linked_issues"] = json.dumps(links, ensure_ascii=False)
    return filtered


def _fetch_entity(entity, url, progress_callback=None, max_empty_pages=12):
    with requests.Session() as session:
        return fetch_odata_entity(
            entity, session, progress_callback=progress_callback, feed_base_url=url,
            max_seconds=45 if entity == "Issues" else 90,
            max_consecutive_empty_pages=max_empty_pages,
        )


def _previous_frames(feed, tables):
    if not SNAPSHOT_PATH.exists():
        return {}
    try:
        with duckdb.connect(str(SNAPSHOT_PATH), read_only=True) as con:
            available = {row[0] for row in con.execute("SHOW TABLES").fetchall()}
            return {name: con.execute(f'SELECT * FROM "{name}"').df()
                    for name in (f"{feed}_{table}" for table in tables) if name in available}
    except (duckdb.Error, OSError):
        return {}


def _previous_feed_stamps():
    if not SNAPSHOT_PATH.exists():
        return {}
    try:
        with duckdb.connect(str(SNAPSHOT_PATH), read_only=True) as con:
            stamp, details = con.execute(
                "SELECT CAST(synced_at AS VARCHAR), report FROM snapshot_meta LIMIT 1"
            ).fetchone()
            old_report = json.loads(details)
            return {feed: info.get("synced_at") or stamp for feed, info in old_report.items()}
    except (duckdb.Error, OSError, ValueError, TypeError):
        return {}


def sync_snapshot(progress_callback=None):
    """Somente GET no Jira; nÃ£o altera o banco do dashboard original."""
    frames = {}
    report = {}
    previous_stamps = _previous_feed_stamps()
    completed = 0
    total = sum(len(entities) for entities in FEED_ENTITIES.values())

    def progress(message, fraction=0):
        if progress_callback:
            progress_callback(message, completed + fraction, total)

    successful_feeds = 0
    configured = {}
    counts_by_feed = {feed: {} for feed in FEED_ENTITIES}
    errors_by_feed = {feed: [] for feed in FEED_ENTITIES}
    error_reasons = {feed: {} for feed in FEED_ENTITIES}
    with ThreadPoolExecutor(max_workers=4, thread_name_prefix="jira-odata") as pool:
        for feed, entities in FEED_ENTITIES.items():
            try:
                configured[feed], _ = get_feed_configuration(feed)
            except RuntimeError:
                old = _previous_frames(feed, entities)
                frames.update(old)
                report[feed] = {"state": "stale" if f"{feed}_issues" in old else "not_configured",
                                "errors": [], "reason": "feed_not_configured",
                                "synced_at": previous_stamps.get(feed)}
                completed += len(entities)
                progress(f"Feed de {feed} nao configurado; seguindo com os demais dados.")

        def page_progress(event, feed_name):
            page = event.get("page") or 1
            fraction = min(0.9, page / (page + 4))
            progress(f"{feed_name}: {event.get('message', 'consultando pagina')}", fraction)

        def collect(jobs):
            nonlocal completed
            for future in as_completed(jobs):
                feed, table, entity = jobs[future]
                try:
                    frame = future.result()
                    if feed == "cartas" and table == "issues":
                        frame = normalize_letters(_filter_active_letters(frame))
                    counts_by_feed[feed][table] = len(frame)
                    if len(frame.columns):
                        frames[f"{feed}_{table}"] = frame
                except Exception as error:
                    # Nao registrar excecoes HTTP que possam conter a URL autenticada.
                    errors_by_feed[feed].append(table)
                    error_reasons[feed][table] = (
                        "empty_pagination" if "páginas vazias consecutivas" in str(error) else
                        "timeout" if isinstance(error, TimeoutError) else "fetch_failed"
                    )
                    print(f"Nao foi possivel ler {feed}/{table}.")
                completed += 1
                progress(f"{feed}: {entity} concluido.")

        # Primeiro verifica Issues em cada conector. Sem Issues, as outras
        # entidades nao conseguem atualizar o feed e so prolongam a falha.
        issue_jobs = {}
        for feed in configured:
            callback = lambda event, name=feed: page_progress(event, name)
            future = pool.submit(_fetch_entity, "Issues", configured[feed], callback, 6)
            issue_jobs[future] = (feed, "issues", "Issues")
        collect(issue_jobs)

        other_jobs = {}
        for feed, entities in FEED_ENTITIES.items():
            if feed not in configured:
                continue
            if errors_by_feed[feed] or (not counts_by_feed[feed].get("issues") and feed != "cartas"):
                skipped = len(entities) - 1
                completed += skipped
                progress(f"{feed}: Issues indisponivel; {skipped} entidades ignoradas.")
                continue
            for table, entity in entities.items():
                if table == "issues":
                    continue
                callback = lambda event, name=feed: page_progress(event, name)
                future = pool.submit(_fetch_entity, entity, configured[feed], callback, 12)
                other_jobs[future] = (feed, table, entity)
        collect(other_jobs)

    for feed, entities in FEED_ENTITIES.items():
        if feed not in configured:
            continue
        counts, errors = counts_by_feed[feed], errors_by_feed[feed]
        # Um resultado vazio completo de Cartas e valido: a ultima carta pode
        # ter sido removida no Jira e nao deve permanecer no painel.
        empty_letters = feed == "cartas" and counts.get("issues") == 0 and not errors
        old = _previous_frames(feed, entities) if errors or (not counts.get("issues") and not empty_letters) else {}
        if not counts.get("issues") and not empty_letters:
            for table in entities:
                frames.pop(f"{feed}_{table}", None)
            frames.update(old)
            report[feed] = {"state": "stale", "errors": ["issues"],
                            "counts": {"issues": len(old[f"{feed}_issues"]) if f"{feed}_issues" in old else 0},
                            "reason": error_reasons[feed].get("issues", "empty_issues"),
                            "synced_at": previous_stamps.get(feed)}
            continue
        successful_feeds += 1
        for table in errors:
            if f"{feed}_{table}" in old:
                frames[f"{feed}_{table}"] = old[f"{feed}_{table}"]
        report[feed] = {"state": "partial" if errors else "ok", "counts": counts,
                        "errors": errors, "synced_at": (previous_stamps.get(feed) if errors else
                                                          datetime.now(timezone.utc).isoformat())}
    if not successful_feeds:
        if SNAPSHOT_PATH.exists():
            if progress_callback:
                progress_callback("Appfire indisponivel; bases anteriores preservadas.", total, total)
            return report
        raise RuntimeError("Nenhum feed Jira pôde ser atualizado; base anterior preservada.")
    SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix="jira_snapshot_", suffix=".duckdb", dir=SNAPSHOT_PATH.parent)
    os.close(descriptor)
    temporary_path = Path(temporary_name)
    # O DuckDB cria o arquivo; um arquivo vazio prÃ©-existente nÃ£o Ã© uma base vÃ¡lida.
    temporary_path.unlink()
    try:
        with duckdb.connect(str(temporary_path)) as con:
            for (table,) in con.execute("SHOW TABLES").fetchall():
                con.execute('DROP TABLE "' + table.replace('"', '""') + '"')
            for table, frame in frames.items():
                con.register("incoming", frame)
                con.execute(f'CREATE TABLE "{table}" AS SELECT * FROM incoming')
                con.unregister("incoming")
            con.execute("CREATE TABLE snapshot_meta (synced_at TIMESTAMPTZ, report VARCHAR)")
            con.execute("INSERT INTO snapshot_meta VALUES (?, ?)", [datetime.now(timezone.utc), json.dumps(report)])
        os.replace(temporary_path, SNAPSHOT_PATH)
    finally:
        temporary_path.unlink(missing_ok=True)
    if progress_callback:
        progress_callback("AtualizaÃ§Ã£o concluÃ­da.", total, total)
    return report


if __name__ == "__main__":
    try:
        print(json.dumps(sync_snapshot(), ensure_ascii=False))
    except Exception as error:
        print(f"SincronizaÃ§Ã£o nÃ£o concluÃ­da ({type(error).__name__}); confira a configuraÃ§Ã£o e a conexÃ£o.")
        sys.exit(1)

