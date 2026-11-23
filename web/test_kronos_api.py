"""Kronos tab: page + the GPU forecast endpoint, without ever loading the model."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

PAYLOAD = {
    "days": 5,
    "lookback": 400,
    "symbols": ["AAPL"],
    "results": [
        {
            "symbol": "AAPL",
            "days": 5,
            "lookback": 400,
            "anchor": {"time": "2026-10-14", "value": 250.0},
            "history": [{"time": "2026-10-13", "value": 245.0}],
            "base": [{"time": "2026-10-15", "value": 249.0}],
            "finetuned": [{"time": "2026-10-15", "value": 247.5}],
        },
    ],
}


class WebKronosApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.patches = [patch("web.auth.settings"), patch("web.app.settings")]
        self.auth_s = self.patches[0].start()
        self.app_s = self.patches[1].start()
        for s in (self.auth_s, self.app_s):
            s.web_ui_password = "correct-horse"
            s.web_ui_username = "admin"
            s.web_ui_secret_key = "test-secret-key"
            s.web_ui_https = False
            s.web_ui_session_hours = 12
            s.volume_gate_enabled = False
            s.hermes_dashboard_url = ""
        from web.app import create_app

        self.client = TestClient(create_app())

    def tearDown(self) -> None:
        for p in self.patches:
            p.stop()

    def _login(self) -> None:
        ok = self.client.post(
            "/login",
            data={"username": "admin", "password": "correct-horse", "next": "/"},
            follow_redirects=False,
        )
        self.assertEqual(ok.status_code, 303)
        self.client.cookies.update(ok.cookies)

    def test_page_requires_login(self) -> None:
        r = self.client.get(
            "/kronos", headers={"Accept": "text/html"}, follow_redirects=False,
        )
        self.assertEqual(r.status_code, 303)
        self.assertIn("/login", r.headers["location"])

    def test_page_and_nav_link(self) -> None:
        self._login()
        page = self.client.get("/kronos")
        self.assertEqual(page.status_code, 200)
        self.assertIn('id="kronos-results"', page.text)
        self.assertNotIn('id="kronos-experiment3"', page.text)
        self.assertNotIn('id="kronos-experiment4"', page.text)
        self.assertNotIn('/static/kronos_experiment3.js', page.text)
        self.assertNotIn('/static/arrow_experiment4.js', page.text)
        self.assertIn('href="/kronos"', self.client.get("/").text)

    def test_experiment_artifacts_render_and_require_login(self) -> None:
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory

        self.assertEqual(self.client.get("/api/kronos/experiments").status_code, 401)
        self.assertEqual(self.client.get("/api/kronos/experiments/5").status_code, 401)
        self._login()
        metric = dict(samples=10, accuracy=.4, balanced_accuracy=.35, up_down_precision=.3,
                      actual_flat_fraction=.2, accuracy_ci95=[.2, .6], flat_fraction=.7)
        settled_metric = dict(metric, samples=6, accuracy=1/3, balanced_accuracy=.4,
                              up_down_precision=.25, actual_flat_fraction=.5, accuracy_ci95=[.1, .7])
        record = dict(id=5, title="Kronos directional accuracy", run_date="2026-11-21",
                      verdict="Keep the production direction rule.", confirm_from="2026-10-12",
                      split_counts={"selection": 0}, verdicts={},
                      groups={m: {"ph_1d": metric} for m in ("base", "candidate")})
        forward = dict(rows=10, scored=6, unavailable=1, pending=3, accuracy=1/3, outcomes={},
                       groups={"ph_1d": settled_metric},
                       by_identity={"2026-11-14-9f0af7b54ac0/manifest": {"ph_1d": dict(
                           rows=10, samples=6, pending=3, unavailable=1, accuracy=1/3)}})
        outcome = dict(key='["ph","SM.PS","2026-11-20",1]', market="ph", symbol="SM.PS",
                       as_of="2026-11-20", horizon_sessions=1, target_session="2026-11-23",
                       actual_return=-.012, actual_direction="down",
                       predictions={"live": dict(direction="up", forecast_return=.01)})
        with TemporaryDirectory() as tmp, patch("web.kronos.EXPERIMENT_RUNS", {5: Path(tmp)}):
            self.assertEqual(self.client.get("/api/kronos/experiments").json()["experiments"], [])
            for name, value in {"experiment": record, "verification": {}, "baselines": {},
                                "variants": {"inverse": {}}, "policy": {"rule": "normal"},
                                "prospective-scores": {"live": forward, "pinned": forward}}.items():
                (Path(tmp) / f"{name}.json").write_text(json.dumps(value))
            (Path(tmp) / "prospective-outcomes.jsonl").write_text(json.dumps(outcome) + "\n")
            index = self.client.get("/api/kronos/experiments").json()["experiments"]
            self.assertEqual(index[0]["prospective"]["live"]["rows"], 10)
            self.assertEqual(index[0]["settled_count"], 1)
            self.assertEqual(index[0]["settled"][0]["symbol"], "SM.PS")
            self.assertEqual(index[0]["outcome_ledger"], "prospective-outcomes.jsonl")
            self.assertIn("inverse", self.client.get("/api/kronos/experiments/5").json()["variants"])
            self.assertEqual(self.client.get("/api/kronos/experiments/9").status_code, 404)
            page = self.client.get("/kronos").text
            for text in ("Experiment 5", "40.0%", "10 rows", "33.3% accuracy", "PH 1D",
                         "Settled windows (actuals)", "SM.PS", "holds 1 settled",
                         "2026-11-23", "+1.00%", "-1.20%", "miss",
                         "2026-11-14-9f0af7b54ac0/manifest", "Wilson 95%"):
                self.assertIn(text, page)

    def test_forecast_requires_login(self) -> None:
        r = self.client.post("/api/kronos/forecast", json={"symbols": ["AAPL"], "days": 5})
        self.assertEqual(r.status_code, 401)

    def test_forecast_rejects_bad_symbol(self) -> None:
        self._login()
        r = self.client.post("/api/kronos/forecast", json={"symbol": "a b;rm", "days": 5})
        self.assertEqual(r.status_code, 400)
        self.assertIn("symbol", r.json()["detail"].lower())

    def test_forecast_rejects_bad_symbol_in_list(self) -> None:
        self._login()
        r = self.client.post(
            "/api/kronos/forecast", json={"symbols": "AAPL, A B;RM", "days": 5},
        )
        self.assertEqual(r.status_code, 400)

    def test_forecast_rejects_bad_days(self) -> None:
        self._login()
        for days in (0, 61, "x"):
            r = self.client.post("/api/kronos/forecast", json={"symbols": ["AAPL"], "days": days})
            self.assertEqual(r.status_code, 400, days)

    def test_forecast_rejects_empty_symbols(self) -> None:
        self._login()
        for body in ("", "  , ", [], None):
            r = self.client.post("/api/kronos/forecast", json={"symbols": body, "days": 5})
            self.assertEqual(r.status_code, 400, body)
            self.assertIn("at least one", r.json()["detail"].lower())

    def test_forecast_rejects_too_many_symbols(self) -> None:
        self._login()
        from web import kronos

        many = [f"S{i}" for i in range(kronos.MAX_SYMBOLS + 1)]
        r = self.client.post("/api/kronos/forecast", json={"symbols": many, "days": 5})
        self.assertEqual(r.status_code, 400)
        self.assertIn("at most", r.json()["detail"].lower())

    def test_forecast_returns_payload(self) -> None:
        self._login()
        with patch("web.kronos.forecast", return_value=PAYLOAD) as called:
            r = self.client.post("/api/kronos/forecast", json={"symbol": "aapl", "days": 5})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["results"][0]["symbol"], "AAPL")
        called.assert_called_once_with(["AAPL"], 5)

    def test_forecast_parses_comma_separated_symbols(self) -> None:
        self._login()
        with patch("web.kronos.forecast", return_value=PAYLOAD) as called:
            r = self.client.post(
                "/api/kronos/forecast", json={"symbols": "aapl, nvda ,msft", "days": 5},
            )
        self.assertEqual(r.status_code, 200)
        called.assert_called_once_with(["AAPL", "NVDA", "MSFT"], 5)

    def test_forecast_accepts_list_and_dedupes(self) -> None:
        self._login()
        with patch("web.kronos.forecast", return_value=PAYLOAD) as called:
            r = self.client.post(
                "/api/kronos/forecast",
                json={"symbols": [" aapl ", "AAPL", "nvda"], "days": 5},
            )
        self.assertEqual(r.status_code, 200)
        called.assert_called_once_with(["AAPL", "NVDA"], 5)

    def test_top_resolves_nasdaq_and_forecasts(self) -> None:
        self._login()
        with patch("web.kronos.top_symbols", return_value=["AAPL", "NVDA"]) as top, \
                patch("web.kronos.forecast", return_value=PAYLOAD) as called:
            r = self.client.post("/api/kronos/forecast", json={"top": 2, "days": 5})
        self.assertEqual(r.status_code, 200)
        top.assert_called_once_with(2)
        called.assert_called_once_with(["AAPL", "NVDA"], 5)

    def test_top_rejects_bad_count(self) -> None:
        self._login()
        from web import kronos

        for top in (0, kronos.MAX_SYMBOLS + 1, "x"):
            r = self.client.post("/api/kronos/forecast", json={"top": top, "days": 5})
            self.assertEqual(r.status_code, 400, top)

    def test_top_resolution_failure_is_502(self) -> None:
        self._login()
        with patch("web.kronos.top_symbols", side_effect=RuntimeError("screener down")):
            r = self.client.post("/api/kronos/forecast", json={"top": 5, "days": 5})
        self.assertEqual(r.status_code, 502)
        self.assertIn("NASDAQ", r.json()["detail"])

    def test_explicit_symbols_ignore_top(self) -> None:
        self._login()
        with patch("web.kronos.top_symbols") as top, \
                patch("web.kronos.forecast", return_value=PAYLOAD) as called:
            r = self.client.post(
                "/api/kronos/forecast",
                json={"symbols": "AAPL", "top": 50, "days": 5},
            )
        self.assertEqual(r.status_code, 200)
        top.assert_not_called()
        called.assert_called_once_with(["AAPL"], 5)

    def test_unavailable_is_503(self) -> None:
        self._login()
        from web import kronos

        with patch("web.kronos.forecast", side_effect=kronos.KronosUnavailable("no venv")):
            r = self.client.post("/api/kronos/forecast", json={"symbols": ["AAPL"], "days": 5})
        self.assertEqual(r.status_code, 503)
        self.assertIn("no venv", r.json()["detail"])

    def test_busy_is_409(self) -> None:
        self._login()
        from web import kronos

        with patch("web.kronos.forecast", side_effect=kronos.KronosBusy()):
            r = self.client.post("/api/kronos/forecast", json={"symbols": ["AAPL"], "days": 5})
        self.assertEqual(r.status_code, 409)

    def test_model_failure_is_502(self) -> None:
        self._login()
        from web import kronos

        with patch("web.kronos.forecast", side_effect=kronos.KronosError("boom")):
            r = self.client.post("/api/kronos/forecast", json={"symbols": ["AAPL"], "days": 5})
        self.assertEqual(r.status_code, 502)


if __name__ == "__main__":
    unittest.main()
