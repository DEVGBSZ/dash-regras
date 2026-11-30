"""Lista as issues do feed Appfire de Procedimentos sem atualizar o dashboard."""

from pathlib import Path
import argparse
import sys
from time import monotonic

import requests

from etl import fetch_odata_entity
from jira_data import text


FEED_FILE = Path(__file__).resolve().with_name(".procedimentos-feed-url")
DEFAULT_MAX_WAIT = 180


def issue_rows(frame):
    required = {"chave", "tipo_de_item"}
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError("O feed Issues não possui as colunas esperadas: " + ", ".join(sorted(missing)))
    return sorted(((text(row.get("chave")), text(row.get("tipo_de_item")), text(row.get("resumo")))
                   for _, row in frame.iterrows()),
                  key=lambda row: row[0])


def main():
    parser = argparse.ArgumentParser(description="Lista as issues do conector Appfire de Procedimentos.")
    parser.add_argument("--max-wait", type=int, default=DEFAULT_MAX_WAIT,
                        help="Segundos máximos sem receber issues antes de interromper (padrão: 180).")
    args = parser.parse_args()
    if args.max_wait < 1:
        raise ValueError("--max-wait deve ser maior que zero.")
    if not FEED_FILE.is_file():
        raise FileNotFoundError("A URL do feed de Procedimentos ainda não foi cadastrada neste computador.")
    feed_url = FEED_FILE.read_text(encoding="utf-8").strip()
    if not feed_url.startswith("https://bi-reports.appfire.app/aio-app/rest/aio-cn/1.0/powerbi/export/"):
        raise ValueError("A URL cadastrada não corresponde a um feed Appfire esperado.")
    last_count = 0
    last_record_at = monotonic()

    def progress(page):
        nonlocal last_count, last_record_at
        if "processada" not in page["message"]:
            return
        count = page["records"]
        if count > last_count:
            last_record_at = monotonic()
        last_count = count
        if page["page"] % 5 == 0:
            print(f"Página {page['page']}: {count} issues recebidas.", flush=True)
        if monotonic() - last_record_at >= args.max_wait:
            raise RuntimeError(
                f"O Appfire não entregou novas issues por {args.max_wait} segundos, "
                "embora continue indicando outras páginas. A extração não foi concluída."
            )

    with requests.Session() as session:
        frame = fetch_odata_entity("Issues", session, progress_callback=progress, feed_base_url=feed_url)
    if frame.empty:
        print("O feed de Procedimentos não retornou issues.")
        return
    rows = issue_rows(frame)
    print(f"\nIssues de Procedimentos: {len(rows)}")
    for key, kind, title in rows:
        print("\t".join(part for part in (key, kind, title) if part))


if __name__ == "__main__":
    try:
        main()
    except requests.RequestException as error:
        print(f"Consulta não concluída: falha de rede ({type(error).__name__}).", file=sys.stderr)
        sys.exit(1)
    except (FileNotFoundError, ValueError, RuntimeError) as error:
        # A URL do feed não deve aparecer em mensagens de erro do terminal.
        print(f"Consulta não concluída: {error}", file=sys.stderr)
        sys.exit(1)
