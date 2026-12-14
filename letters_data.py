"""Converte issues do projeto Cartas em registros para o painel lateral."""

from datetime import date, datetime
import math
import unicodedata
from urllib.parse import urlsplit

import pandas as pd


FIELDS = ("id", "key", "title", "status", "description", "tone", "icon", "process",
          "sei_url", "letter_number", "reporter", "front", "owner", "participants", "type", "received_date", "sent_date", "planned_send",
          "regulatory_deadline", "linked_issues", "category", "source")


def _text(value):
    if value is None or isinstance(value, float) and math.isnan(value):
        return ""
    result = str(value).strip()
    return "" if result.casefold() in {"nan", "none", "null", "nat"} else result


def _field(row, *names):
    return next((text for name in names if (text := _text(row.get(name)))), "")


def _https_url(value):
    url = _text(value)
    parsed = urlsplit(url)
    return url if parsed.scheme == "https" and parsed.netloc else None


def _date_label(value):
    if isinstance(value, (datetime, date)):
        return value.strftime("%d/%m/%Y")
    raw = _text(value)
    if not raw:
        return None
    for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(raw[:10], pattern).strftime("%d/%m/%Y")
        except ValueError:
            continue
    return raw


def _tone(status):
    normalized = "".join(char for char in unicodedata.normalize("NFKD", status.casefold())
                         if not unicodedata.combining(char))
    if any(part in normalized for part in ("aguard", "desenvolvimento", "recebid")):
        return "orange"
    if any(part in normalized for part in ("enviada", "conhecimento", "conclu")):
        return "blue"
    return "purple"


def normalize_letters(frame):
    """Usa somente campos realmente exportados; não completa dados por suposição."""
    unique = frame.loc[:, ~frame.columns.duplicated()]
    letters = []
    for row in unique.to_dict(orient="records"):
        key = _field(row, "chave", "issue_key", "key")
        if not key:
            continue
        title = _field(row, "resumo", "assunto", "titulo") or key
        status = _field(row, "current_status", "status", "status_name", "status_atual", "status_carta", "situacao") or "Status não informado"
        process = _field(row, "processo_sei", "link_do_sei_ou_numero_de_processo", "link_do_sei_ou_numero_do_processo",
                         "numero_do_processo", "numero_de_processo", "numero_processo", "processo")
        letter_number = _field(row, "numero_da_carta", "numero_de_carta", "nº_da_carta")
        reporter = _field(row, "relator_name", "relator", "reporter_name", "reporter")
        owner = _field(row, "ponto_focal", "responsavel_name", "assignee_name", "responsavel")
        letter_type = _field(row, "tipo_de_item", "tipo_de_carta", "issuetype")
        if letter_type and letter_type not in {"Carta Recebida", "Carta Enviada"}:
            continue
        category = _field(row, "tipo_carta", "tipo", "categoria_carta")
        details = [part for part in (letter_type, f"Carta {letter_number}" if letter_number else "",
                                    f"Responsável: {owner}" if owner else "", process) if part]
        letters.append(dict(
            id=key, key=key, title=title, status=status,
            description=" · ".join(details), tone=_tone(status), icon="fa-envelope-open-text",
            process=process or None, sei_url=_https_url(_field(row, "link_do_sei")),
            letter_number=letter_number or None, reporter=reporter or None,
            front=_field(row, "frente") or None,
            owner=owner or None, participants=_field(row, "participantes") or None,
            type=letter_type or None,
            received_date=_date_label(_field(row, "data_de_recebimento", "recebimento")),
            sent_date=_date_label(_field(row, "envio_da_carta", "data_de_envio", "data_do_envio")),
            planned_send=_date_label(_field(row, "envio_previsto", "data_prevista_de_envio", "previsao_de_envio")),
            regulatory_deadline=_date_label(_field(row, "prazo_regulatorio", "prazo_regulatório")),
            linked_issues=_field(row, "linked_issues") or None,
            category=category or None,
            source="Jira · Cartas",
        ))
    normalized = pd.DataFrame(letters, columns=FIELDS)
    return normalized.astype(object).where(pd.notna(normalized), None)
