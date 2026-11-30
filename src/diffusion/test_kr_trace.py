import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import kr_trace as trace


class TraceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "trace.jsonl"

    def records(self):
        return [json.loads(x) for x in self.path.read_text(encoding="utf-8").splitlines()]

    def test_single_record_and_stages(self):
        with trace.Trace("formula_check", {"formula": "mom"}, path=self.path) as tr:
            tr.step("diagnosis", {"share": 1.0})
            tr.finish("completed", {"accepted": True})
            tr.finish("completed")
        self.assertEqual(len(self.records()), 1)
        r = self.records()[0]
        self.assertEqual(r["output"], {"accepted": True})
        self.assertEqual(r["stages"][0]["stage"], "diagnosis")
        self.assertIsNone(r["error"])
        self.assertIn("commit", r)
        self.assertIn("latency_ms", r)

    def test_exception_and_append(self):
        with patch.dict(os.environ, {"AI_CAPSTONE_TRACE_TEXT": "0"}):
            with self.assertRaises(ValueError):
                with trace.Trace("portfolio", {}, path=self.path):
                    raise ValueError("user@example.com")
        with trace.Trace("formula", {}, path=self.path):
            pass
        a, b = self.records()
        self.assertEqual(a["status"], "error")
        self.assertEqual(a["error"]["type"], "ValueError")
        self.assertNotIn("user@example.com", self.path.read_text(encoding="utf-8"))
        self.assertNotEqual(a["request_id"], b["request_id"])

    def test_privacy_modes(self):
        with patch.dict(os.environ, {"AI_CAPSTONE_TRACE_TEXT": "0"}):
            self.assertEqual(trace.text("private input"), "[TEXT OMITTED]")
            self.assertEqual(trace.formula("0.5*mom+0.5*pair"), "0.5*mom+0.5*pair")
            self.assertEqual(trace.formula("unknown('private')"), "[TEXT OMITTED]")
        with patch.dict(os.environ, {"AI_CAPSTONE_TRACE_TEXT": "1"}):
            s = trace.text("sample@example.com 010-1234-5678 api_key=example-secret")
            for secret in ("sample@example.com", "010-1234-5678", "example-secret"):
                self.assertNotIn(secret, s)

    def test_worker_handoff(self):
        with trace.Trace("backtest", {"start": "2026-11-01"}, path=self.path) as tr:
            envelope = json.loads(json.dumps(tr.record))
            tr.defer()
        self.assertFalse(self.path.exists())
        worker = trace.Trace.resume(envelope)
        worker.path = self.path
        worker.step("signal", {"index": 1})
        worker.finish("completed", {"decisions": 1})
        self.assertEqual(len(self.records()), 1)
        self.assertEqual(self.records()[0]["request_id"], envelope["request_id"])

    def test_logging_failure_does_not_raise(self):
        with patch.object(trace, "append", side_effect=OSError("disk error")):
            with trace.Trace("formula", {}, path=self.path) as tr:
                tr.finish("completed", {"accepted": True})
        self.assertFalse(self.path.exists())


    def test_portfolio_comparison_engine_fields_round_trip(self):
        # Engine rows expose before_rank/after_rank and report_date, not
        # the projected rank_before/rank_after/report_available field names.
        rows = [
            dict(stock_code="000100", before_rank=17, after_rank=20,
                 before_weight=0.0195, after_weight=0.0060,
                 report_date="2026-11-04", report_company="private source"),
            dict(stock_code="000270", before_rank=4, after_rank=7,
                 before_weight=0.0274, after_weight=0.0213, report_date=None),
            dict(stock_code="000660", before_rank=35, after_rank=25,
                 before_weight=0.0, after_weight=0.0926, report_date="2026-11-03"),
        ]
        expected = [
            dict(stock_code="000100", rank_before=17, rank_after=20,
                 before_weight=0.0195, after_weight=0.0060, report_available=True),
            dict(stock_code="000270", rank_before=4, rank_after=7,
                 before_weight=0.0274, after_weight=0.0213, report_available=False),
            dict(stock_code="000660", rank_before=35, rank_after=25,
                 before_weight=0.0, after_weight=0.0926, report_available=True),
        ]
        for action in ("portfolio_generate", "portfolio_ai_explain"):
            with trace.Trace(action, {}, path=self.path) as tr:
                tr.finish("completed", trace.portfolio({"comparison": rows}))
        self.assertEqual(len(self.records()), 2)
        for record in self.records():
            self.assertEqual(record["output"]["comparison"], expected)
        self.assertNotIn("private source", self.path.read_text(encoding="utf-8"))

    def test_portfolio_comparison_missing_and_legacy_fields(self):
        # Old projected rows can still be read; unknown source stays null.
        result = trace.portfolio({"comparison": [
            dict(stock_code="000100", rank_before=1, rank_after=2, report_available=False),
            dict(stock_code="000270"),
        ]})["comparison"]
        self.assertEqual(result[0]["rank_before"], 1)
        self.assertEqual(result[0]["rank_after"], 2)
        self.assertIs(result[0]["report_available"], False)
        for key in ("rank_before", "rank_after", "report_available"):
            self.assertIsNone(result[1][key])


if __name__ == "__main__":
    unittest.main()
