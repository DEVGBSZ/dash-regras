"""Cobertura da migração das cartas para o conector Jira."""

import unittest
from unittest.mock import patch

import pandas as pd

from letters_data import normalize_letters
from sync_jira import _filter_active_letters


class LettersDataTests(unittest.TestCase):
    def test_current_connector_row_uses_key_without_inventing_missing_fields(self):
        frame = pd.DataFrame([{"chave": "CARTA-1", "data_de_recebimento": "2026-12-08T00:00:00.000Z"}])
        letter = normalize_letters(frame).to_dict(orient="records")[0]
        self.assertEqual(letter["title"], "CARTA-1")
        self.assertEqual(letter["received_date"], "08/12/2026")
        self.assertEqual(letter["status"], "Status não informado")
        self.assertIsNone(letter["process"])
        self.assertEqual(letter["source"], "Jira · Cartas")

    def test_selected_jira_fields_fill_card_and_process_search(self):
        frame = pd.DataFrame([{
            "chave": "CARTA-2", "resumo": "Resposta à Aneel", "current_status": "Enviada",
            "link_do_sei_ou_numero_de_processo": "03020.123456/2026-01",
            "numero_da_carta": "0504447", "reporter_name": "Gabriel Souza Pereira da Silva",
            "data_de_recebimento": "2026-12-09", "envio_previsto": "2026-12-11",
        }])
        letter = normalize_letters(frame).to_dict(orient="records")[0]
        self.assertEqual(letter["title"], "Resposta à Aneel")
        self.assertEqual(letter["process"], "03020.123456/2026-01")
        self.assertEqual(letter["letter_number"], "0504447")
        self.assertEqual(letter["reporter"], "Gabriel Souza Pereira da Silva")
        self.assertIsNone(letter["owner"])
        self.assertNotIn("Relator:", letter["description"])
        self.assertEqual(letter["tone"], "blue")
        self.assertEqual(letter["planned_send"], "11/12/2026")

    def test_renamed_sei_field_and_actual_send_date(self):
        frame = pd.DataFrame([{
            "chave": "CARTA-3", "tipo_de_item": "Carta Enviada",
            "processo_sei": "03020.000027/2025-19",
            "link_do_sei": "https://ccee.sei.gov.br/sei/controlador.php?id_procedimento=168067",
            "envio_da_carta": "2026-12-09T00:00:00.000Z",
        }])
        letter = normalize_letters(frame).to_dict(orient="records")[0]
        self.assertEqual(letter["process"], "03020.000027/2025-19")
        self.assertEqual(letter["sei_url"], "https://ccee.sei.gov.br/sei/controlador.php?id_procedimento=168067")
        self.assertEqual(letter["sent_date"], "09/12/2026")
        self.assertIsNone(letter["received_date"])

    def test_empty_fields_remain_none_with_multiple_letters(self):
        frame = pd.DataFrame([
            {"chave": "CARTA-3", "tipo_de_item": "Carta Enviada", "numero_da_carta": None},
            {"chave": "CARTA-2", "tipo_de_item": "Carta Recebida", "numero_da_carta": "37/2026"},
        ])
        letters = normalize_letters(frame).to_dict(orient="records")
        self.assertIsNone(letters[0]["letter_number"])
        self.assertEqual(letters[1]["letter_number"], "37/2026")

    def test_unsafe_sei_link_is_not_displayed(self):
        frame = pd.DataFrame([{"chave": "CARTA-4", "link_do_sei": "javascript:alert(1)"}])
        self.assertIsNone(normalize_letters(frame).to_dict(orient="records")[0]["sei_url"])

    def test_active_initiative_adds_type_owner_and_links_in_one_jira_search(self):
        raw = pd.DataFrame([{"chave": "CARTA-1", "tipo_de_item": "Carta Recebida"},
                            {"chave": "CARTA-36", "tipo_de_item": "Carta Enviada"}])
        details = {"CARTA-1": {"assignee": {"displayName": "Matheus Prado"},
                               "customfield_10159": {"value": "REGRA"},
                               "issuelinks": [{"outwardIssue": {"key": "REGRA-1", "fields": {"summary": "Demanda vinculada"}}}]}}
        with patch.dict("os.environ", {"ATLASSIAN_EMAIL": "user@example.com", "ATLASSIAN_API_TOKEN": "token"}), \
             patch("sync_jira._active_letter_details", return_value=details):
            letters = normalize_letters(_filter_active_letters(raw))
        self.assertEqual(letters["key"].tolist(), ["CARTA-1"])
        self.assertEqual(letters.iloc[0]["owner"], "Matheus Prado")
        self.assertEqual(letters.iloc[0]["category"], "REGRA")
        self.assertIn("REGRA-1", letters.iloc[0]["linked_issues"])

    def test_epics_are_not_shown_as_letters(self):
        frame = pd.DataFrame([{"chave": "CARTA-24", "tipo_de_item": "Epic"},
                              {"chave": "CARTA-1", "tipo_de_item": "Carta Recebida"},
                              {"chave": "CARTA-27", "tipo_de_item": "Carta Enviada"}])
        self.assertEqual(normalize_letters(frame)["key"].tolist(), ["CARTA-1", "CARTA-27"])

    def test_appfire_custom_type_is_distinct_from_issue_type(self):
        frame = pd.DataFrame([{"chave": "CARTA-1", "tipo_de_item": "Carta Recebida", "tipo": "REGRA"}])
        letter = normalize_letters(frame).iloc[0]
        self.assertEqual(letter["type"], "Carta Recebida")
        self.assertEqual(letter["category"], "REGRA")


if __name__ == "__main__":
    unittest.main()
