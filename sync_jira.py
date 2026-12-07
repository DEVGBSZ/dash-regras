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

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))
from etl import fetch_odata_entity, get_feed_configuration

SNAPSHOT_PATH = snapshot_path()
ENTITIES = {"issues": "Issues", "comments": "Comments", "history": "History",
            "categorias": "Categorias", "subtarefas": "Subtarefas", "palavras_chave": "Palavras-chave"}
PROCEDURES_ENTITIES = {key: ENTITIES[key] for key in ("issues", "history")}


def _fetch_entity(entity, url):
    with requests.Session() as session:
        return fetch_odata_entity(entity, session, feed_base_url=url)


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
    total = len(ENTITIES) + len(PROCEDURES_ENTITIES)

    def progress(message):
        if progress_callback:
            progress_callback(message, completed, total)

    successful_feeds = 0
    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="jira-odata") as pool:
        for feed in ("regras", "procedimentos"):
            entities = ENTITIES if feed == "regras" else PROCEDURES_ENTITIES
            try:
                url, _ = get_feed_configuration(feed)
            except RuntimeError:
                old = _previous_frames(feed, entities)
                frames.update(old)
                report[feed] = {"state": "stale" if f"{feed}_issues" in old else "not_configured",
                                "errors": [], "reason": "feed_not_configured",
                                "synced_at": previous_stamps.get(feed)}
                completed += len(entities)
                progress(f"Feed de {feed} nÃ£o configurado; seguindo com os demais dados.")
                continue
            counts, errors = {}, []
            jobs = {pool.submit(_fetch_entity, entity, url): (table, entity)
                    for table, entity in entities.items()}
            for future in as_completed(jobs):
                table, entity = jobs[future]
                progress(f"Atualizando {feed}: {entity}â€¦")
                try:
                    frame = future.result()
                    counts[table] = len(frame)
                    if len(frame.columns):
                        frames[f"{feed}_{table}"] = frame
                except Exception:
                    # NÃ£o registrar exceÃ§Ãµes HTTP que possam conter a URL autenticada.
                    errors.append(table)
                    print(f"NÃ£o foi possÃ­vel ler {feed}/{table}.")
                completed += 1
                progress(f"{feed}: {entity} concluÃ­do.")
            old = _previous_frames(feed, entities) if errors or not counts.get("issues") else {}
            if not counts.get("issues"):
                for table in entities:
                    frames.pop(f"{feed}_{table}", None)
                frames.update(old)
                report[feed] = {"state": "stale", "errors": ["issues"],
                                "counts": {"issues": len(old[f"{feed}_issues"]) if f"{feed}_issues" in old else 0},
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

