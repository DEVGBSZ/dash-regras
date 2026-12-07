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
import jira_refresh
import sync_jira
from refresh_status import read_status, save_status


class RefreshTests(unittest.TestCase):
    def test_railway_volume_is_default_for_generated_data(self):
        with patch.dict(os.environ, {"RAILWAY_VOLUME_MOUNT_PATH": "/data"}, clear=True):
            self.assertEqual(data_paths.snapshot_path(), Path("/data/jira_snapshot.duckdb"))
            self.assertEqual(data_paths.letters_cache_path(), Path("/data/sharepoint_cards_cache.json"))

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
                with patch.object(sync_jira, "_fetch_entity", side_effect=lambda entity, url: pd.DataFrame({"value": [f"{url}-old"]})):
                    sync_jira.sync_snapshot()

                def second_fetch(entity, url):
                    if url == "procedimentos" and entity == "Issues":
                        raise RuntimeError("source unavailable")
                    return pd.DataFrame({"value": [f"{url}-new"]})

                with patch.object(sync_jira, "_fetch_entity", side_effect=second_fetch):
                    report = sync_jira.sync_snapshot()
            self.assertEqual(report["procedimentos"]["state"], "stale")
            with duckdb.connect(str(path), read_only=True) as con:
                self.assertEqual(con.execute("SELECT value FROM regras_issues").fetchone()[0], "regras-new")
                self.assertEqual(con.execute("SELECT value FROM procedimentos_issues").fetchone()[0], "procedimentos-old")

    def test_jira_team_and_letters_start_concurrently(self):
        barrier = Barrier(3, timeout=2)

        def jira():
            barrier.wait()
            return {"regras": {"state": "ok"}, "procedimentos": {"state": "ok"}}

        def team():
            barrier.wait()

        def letters():
            barrier.wait()

        with patch.object(jira_refresh, "sync_snapshot", side_effect=jira), \
             patch.object(jira_refresh, "sync_team_scope", side_effect=team), \
             patch.object(jira_refresh, "sync_sharepoint_letters", side_effect=letters), \
             patch.object(jira_refresh, "save_status"), \
             patch.object(jira_refresh, "get_data", return_value={}):
            jira_refresh._refresh()
        self.assertIsNone(jira_refresh.refresh_state()["error"])


if __name__ == "__main__":
    unittest.main()
