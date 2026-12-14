"""Garante persistência dos dados e independência das fontes na sincronização."""

import os
import tempfile
import unittest
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

import duckdb
import pandas as pd

import data_paths
import etl
import jira_data
import jira_refresh
import sync_jira
from refresh_status import read_status, save_status


class RefreshTests(unittest.TestCase):
    def setUp(self):
        # Estes testes exercitam persistencia e concorrencia; a hierarquia
        # de Cartas e verificada separadamente sem consultar o Jira real.
        patcher = patch.object(sync_jira, "_filter_active_letters", side_effect=lambda frame: frame)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_railway_volume_is_default_for_generated_data(self):
        with patch.dict(os.environ, {"RAILWAY_VOLUME_MOUNT_PATH": "/data"}, clear=True):
            self.assertEqual(data_paths.snapshot_path(), Path("/data/jira_snapshot.duckdb"))

    def test_executable_uses_persistent_windows_user_directory(self):
        with patch.dict(os.environ, {"LOCALAPPDATA": "C:/Users/Test/AppData/Local"}, clear=True), \
             patch.object(data_paths.sys, "frozen", True, create=True):
            self.assertEqual(data_paths.snapshot_path(),
                             Path("C:/Users/Test/AppData/Local/Dashboard GRPC/jira_snapshot.duckdb"))

    def test_last_success_survives_failed_attempt(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"DASHBOARD_REFRESH_STATUS_PATH": str(Path(directory) / "status.json")}):
                save_status({"cartas": True}, "2026-12-01T10:00:00+00:00")
                save_status({"cartas": False}, "2026-12-02T10:00:00+00:00")
                entry = read_status()["cartas"]
                self.assertFalse(entry["ok"])
                self.assertEqual(entry["last_success"], "2026-12-01T10:00:00+00:00")

    def test_jira_feed_failure_keeps_its_old_rows_while_other_feed_updates(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.duckdb"
            with patch.object(sync_jira, "SNAPSHOT_PATH", path), \
                 patch.object(sync_jira, "get_feed_configuration", side_effect=lambda feed: (feed, None)):
                with patch.object(sync_jira, "_fetch_entity", side_effect=lambda entity, url, callback, max_empty_pages: pd.DataFrame({"value": [f"{url}-old"]})):
                    sync_jira.sync_snapshot()

                def second_fetch(entity, url, callback, max_empty_pages):
                    if url == "procedimentos" and entity == "Issues":
                        raise RuntimeError("source unavailable")
                    return pd.DataFrame({"value": [f"{url}-new"]})

                with patch.object(sync_jira, "_fetch_entity", side_effect=second_fetch):
                    report = sync_jira.sync_snapshot()
            self.assertEqual(report["procedimentos"]["state"], "stale")
            with duckdb.connect(str(path), read_only=True) as con:
                self.assertEqual(con.execute("SELECT value FROM regras_issues").fetchone()[0], "regras-new")
                self.assertEqual(con.execute("SELECT value FROM procedimentos_issues").fetchone()[0], "procedimentos-old")

    def test_letters_feed_is_loaded_from_jira_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.duckdb"

            def configuration(feed):
                if feed == "cartas":
                    return "cartas", None
                raise RuntimeError("feed unavailable in isolated test")

            with patch.object(sync_jira, "SNAPSHOT_PATH", path), \
                 patch.object(sync_jira, "get_feed_configuration", side_effect=configuration), \
                 patch.object(sync_jira, "_fetch_entity", return_value=pd.DataFrame([{
                     "chave": "CARTA-1", "resumo": "Carta de teste", "tipo_de_item": "Carta Recebida",
                     "numero_do_processo": "03020.123456/2026-01",
                 }])):
                report = sync_jira.sync_snapshot()

            with patch.object(jira_data, "snapshot_path", return_value=path), \
                 patch.object(jira_data, "load_team_scope", return_value=None):
                jira_data.invalidate_cache()
                data = jira_data.get_data()

            self.assertEqual(report["cartas"]["state"], "ok")
            self.assertEqual(len(data["letters"]), 1)
            self.assertEqual(data["letters"][0]["title"], "Carta de teste")
            self.assertEqual(data["letters"][0]["process"], "03020.123456/2026-01")
            self.assertEqual(data["raw_count"], 0)

    def test_first_issues_requests_for_all_feeds_start_concurrently(self):
        barrier = Barrier(3, timeout=2)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.duckdb"

            def fetch(entity, url, callback, max_empty_pages):
                if entity == "Issues":
                    barrier.wait()
                return pd.DataFrame([{"chave": f"{url}-1"}])

            with patch.object(sync_jira, "SNAPSHOT_PATH", path), \
                 patch.object(sync_jira, "get_feed_configuration", side_effect=lambda feed: (feed, None)), \
                 patch.object(sync_jira, "_fetch_entity", side_effect=fetch):
                report = sync_jira.sync_snapshot()

            self.assertEqual(report["cartas"]["state"], "ok")
            self.assertEqual(report["regras"]["state"], "ok")
            self.assertEqual(report["procedimentos"]["state"], "ok")

    def test_failed_issues_does_not_query_other_entities_of_same_feed(self):
        with tempfile.TemporaryDirectory() as directory:
            calls = []

            def fetch(entity, url, callback, max_empty_pages):
                calls.append((url, entity))
                if url == "regras" and entity == "Issues":
                    raise RuntimeError("Paginação de 'Issues' retornou páginas vazias consecutivas.")
                return pd.DataFrame([{"chave": f"{url}-1"}])

            with patch.object(sync_jira, "SNAPSHOT_PATH", Path(directory) / "snapshot.duckdb"), \
                 patch.object(sync_jira, "get_feed_configuration", side_effect=lambda feed: (feed, None)), \
                 patch.object(sync_jira, "_fetch_entity", side_effect=fetch):
                report = sync_jira.sync_snapshot()
            self.assertEqual(report["regras"]["state"], "stale")
            self.assertEqual([entity for feed, entity in calls if feed == "regras"], ["Issues"])

    def test_all_feeds_empty_keep_snapshot_and_report_each_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.duckdb"
            with patch.object(sync_jira, "SNAPSHOT_PATH", path), \
                 patch.object(sync_jira, "get_feed_configuration", side_effect=lambda feed: (feed, None)):
                with patch.object(sync_jira, "_fetch_entity", return_value=pd.DataFrame([{"chave": "CARTA-1"}])):
                    sync_jira.sync_snapshot()
                before = path.read_bytes()
                with patch.object(sync_jira, "_fetch_entity", side_effect=RuntimeError("Paginação de 'Issues' retornou páginas vazias consecutivas.")):
                    report = sync_jira.sync_snapshot()
            self.assertEqual(before, path.read_bytes())
            self.assertTrue(all(report[feed]["state"] == "stale" for feed in ("regras", "procedimentos", "cartas")))

    def test_empty_letters_feed_clears_previous_cards(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.duckdb"

            def configuration(feed):
                if feed == "cartas":
                    return "cartas", None
                raise RuntimeError("feed unavailable in isolated test")

            with patch.object(sync_jira, "SNAPSHOT_PATH", path), \
                 patch.object(sync_jira, "get_feed_configuration", side_effect=configuration):
                with patch.object(sync_jira, "_fetch_entity",
                                  return_value=pd.DataFrame([{"chave": "CARTA-1"}])):
                    sync_jira.sync_snapshot()
                with patch.object(sync_jira, "_fetch_entity", return_value=pd.DataFrame()):
                    report = sync_jira.sync_snapshot()

            with duckdb.connect(str(path), read_only=True) as con:
                self.assertEqual(con.execute("SELECT COUNT(*) FROM cartas_issues").fetchone()[0], 0)
            self.assertEqual(report["cartas"]["state"], "ok")

    def test_jira_and_team_start_concurrently(self):
        barrier = Barrier(2, timeout=2)

        def jira(progress_callback=None):
            barrier.wait()
            progress_callback("Jira: 3 de 9 entidades concluídas", 3, 9)
            return {"regras": {"state": "ok"}, "procedimentos": {"state": "ok"},
                    "cartas": {"state": "ok"}}

        def team():
            barrier.wait()

        with patch.object(jira_refresh, "sync_snapshot", side_effect=jira), \
             patch.object(jira_refresh, "sync_team_scope", side_effect=team), \
             patch.object(jira_refresh, "save_status"), \
             patch.object(jira_refresh, "get_data", return_value={}):
            jira_refresh._refresh()
        self.assertIsNone(jira_refresh.refresh_state()["error"])

    def test_jira_progress_tracks_completed_entities(self):
        with patch.object(jira_refresh, "_state", {"progress": 0, "message": ""}):
            jira_refresh._progress("Jira: página 1", 0.2, 9)
            self.assertLess(jira_refresh.refresh_state()["progress"], 10)
            jira_refresh._progress("Jira: 3 entidades", 3, 9)
            self.assertEqual(jira_refresh.refresh_state()["progress"], 30)

    def test_appfire_empty_pagination_stops_without_replacing_snapshot(self):
        class EmptyResponse:
            def raise_for_status(self):
                pass

            def json(self):
                return {"value": [], "@odata.nextLink": "https://example.test/next"}

        class EmptySession:
            def get(self, *args, **kwargs):
                return EmptyResponse()

        with self.assertRaisesRegex(RuntimeError, "páginas vazias consecutivas"):
            etl.fetch_odata_entity("Issues", EmptySession(),
                                   feed_base_url="https://example.test/feed",
                                   max_consecutive_empty_pages=3)


class LetterInitiativeTests(unittest.TestCase):
    def test_history_letters_are_excluded(self):
        frame = pd.DataFrame([
            {"chave": "CARTA-1", "resumo": "Carta ativa"},
            {"chave": "CARTA-36", "resumo": "Carta historica"},
        ])
        with patch.dict(os.environ, {"ATLASSIAN_EMAIL": "test@example.com", "ATLASSIAN_API_TOKEN": "test"}), \
             patch.object(sync_jira, "_active_letter_details", return_value={"CARTA-1": {}}):
            result = sync_jira._filter_active_letters(frame)
        self.assertEqual(result["chave"].tolist(), ["CARTA-1"])

    def test_without_jira_credentials_uses_appfire_source_filter(self):
        with patch.dict(os.environ, {"ATLASSIAN_EMAIL": "", "ATLASSIAN_API_TOKEN": ""}):
            frame = pd.DataFrame({"chave": ["CARTA-1"]})
            self.assertEqual(sync_jira._filter_active_letters(frame)["chave"].tolist(), ["CARTA-1"])


if __name__ == "__main__":
    unittest.main()
