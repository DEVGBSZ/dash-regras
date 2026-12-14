"""Lista os registros do conector Appfire de Cartas sem alterar o dashboard."""

import argparse
import sys

import requests

from etl import fetch_odata_entity, get_feed_configuration
from letters_data import normalize_letters


if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def main():
    parser = argparse.ArgumentParser(description="Consulta as cartas diretamente no conector Appfire.")
    parser.add_argument("--max-wait", type=int, default=90,
                        help="Tempo máximo da consulta em segundos (padrão: 90).")
    parser.add_argument("--max-empty-pages", type=int, default=6,
                        help="Máximo de páginas vazias consecutivas (padrão: 6).")
    args = parser.parse_args()
    if args.max_wait < 1 or args.max_empty_pages < 1:
        parser.error("Os limites devem ser maiores que zero.")

    url, _ = get_feed_configuration("cartas")

    def progress(event):
        if "processada" in event.get("message", ""):
            print(f"Página {event['page']}: {event['records']} carta(s) recebida(s).", flush=True)

    with requests.Session() as session:
        frame = fetch_odata_entity(
            "Issues", session, progress_callback=progress, feed_base_url=url,
            max_seconds=args.max_wait,
            max_consecutive_empty_pages=args.max_empty_pages,
        )

    if frame.empty:
        print("A consulta terminou sem registros de Cartas.")
        return
    letters = normalize_letters(frame).to_dict(orient="records")
    if not letters:
        raise ValueError("O feed retornou Issues, mas não exportou a chave das cartas.")

    print(f"\nCartas recebidas: {len(letters)}")
    for letter in letters:
        values = (
            ("Chave", letter["key"]),
            ("Título", letter["title"] if letter["title"] != letter["key"] else None),
            ("Status", letter["status"] if letter["status"] != "Status não informado" else None),
            ("Número da carta", letter["letter_number"]),
            ("Processo / SEI", letter["process"]),
            ("Responsável", letter["owner"]),
            ("Recebimento", letter["received_date"]),
            ("Data de envio", letter["sent_date"]),
        )
        print()
        for label, value in values:
            print(f"{label}: {value if value else '[não exportado]'}")


if __name__ == "__main__":
    try:
        main()
    except requests.RequestException as error:
        # Exceções HTTP podem conter a URL autenticada; não exibi-las.
        print(f"Consulta não concluída: falha de rede ({type(error).__name__}).", file=sys.stderr)
        sys.exit(1)
    except (RuntimeError, TimeoutError, ValueError) as error:
        print(f"Consulta não concluída: {error}", file=sys.stderr)
        if "páginas vazias consecutivas" in str(error):
            print("O Appfire não entregou registros e continuou indicando outras páginas. "
                  "No conector de Cartas, marque 'Do not use cache for next refresh', "
                  "salve e execute a consulta novamente.", file=sys.stderr)
        sys.exit(1)
