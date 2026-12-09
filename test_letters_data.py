"""Cobertura da migração das cartas para o conector Jira."""

import unittest

import pandas as pd

from letters_data import normalize_letters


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
        self.assertIn("Relator: Gabriel", letter["description"])
        self.assertEqual(letter["tone"], "blue")
        self.assertEqual(letter["planned_send"], "11/12/2026")


if __name__ == "__main__":
    unittest.main()
