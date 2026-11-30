"""Recent report selection: exact sessions, target aggregation, legacy fallback."""
import datetime as dt
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import sys
import numpy as np
import pandas as pd

import kr_report_engine as eng
import kr_report_recency as recent
import kr_report_snapshot as snap
import kr_trace as trace


class ReportRecencyTests(unittest.TestCase):
    def setUp(self):
        self.buy=pd.Timestamp("2026-11-10")
        self.days=pd.to_datetime(["2026-11-02","2026-11-03","2026-11-04","2026-11-05","2026-11-06","2026-11-09","2026-11-10"])
        self.start,self.end=recent.observed_window(self.days,self.buy)
        self.names=["000001","000002","000003","000004"]
        self.close=pd.Series([100.,100.,100.,100.],index=self.names)
        self.base=pd.DataFrame([{"stock_code":"000001","date":pd.Timestamp("2026-11-09"),"tp_median":105},
                                {"stock_code":"000002","date":pd.Timestamp("2026-10-21"),"tp_median":115},
                                {"stock_code":"000003","date":pd.Timestamp("2026-06-01"),"tp_median":150}])
        self.records=[
            self.row("1","000001","2026-11-03","A",110),
            self.row("2","000001","2026-11-09","A",120),
            self.row("3","000001","2026-11-09","A",130),
            self.row("4","000001","2026-11-09","B",150),
            self.row("5","000001","2026-11-10","C",900),
            self.row("6","000002","2026-11-02","A",190),
            self.row("7","000002","2026-11-09","A",None),
            self.row("8","000003","2026-11-09","A",0),
            self.row("9","000004","2026-11-09","A",float("inf")),
        ]

    def row(self,nid,code,date,broker,target):
        return dict(nid=nid,stock_code=code,date=date,broker=broker,target_price=target,company=code)

    def view(self,targets):
        # Avoid importing Torch and sklearn in lightweight CI; use the real
        # report selection, neutral imputation, and upside calculation.
        core=SimpleNamespace(rank_z=lambda x:np.array(x))
        with patch.dict(sys.modules,{"kr_pair_core":core}):
            return eng.report_view(self.base,self.names,self.end,self.buy,self.close,
                                   recent_targets=targets,recent_start=self.start)

    def test_observed_window_excludes_buy_and_counts_actual_sessions(self):
        self.assertEqual(str(self.start.date()),"2026-11-03")
        self.assertEqual(str(self.end.date()),"2026-11-09")
        with self.assertRaises(ValueError):
            recent.observed_window(self.days[-3:],self.buy)

    def test_scheduled_window_weekends_and_holidays(self):
        start,end=recent.scheduled_window("2026-11-09")
        self.assertEqual((str(start.date()),str(end.date())),("2026-11-03","2026-11-09"))
        # 2025-05-05 and 05-06 are KRX holidays.
        start,end=recent.scheduled_window("2025-05-07")
        self.assertEqual((str(start.date()),str(end.date())),("2025-04-28","2025-05-07"))
        start,end=recent.collection_window("2026-11-04","2026-11-09")
        self.assertEqual((str(start.date()),str(end.date())),("2026-11-05","2026-11-09"))

    def test_latest_valid_date_same_broker_dedup_and_no_lookahead(self):
        targets=recent.daily_targets(self.records)
        _,details,count=self.view(targets)
        first=details["000001"]
        self.assertEqual(first["report_source"],"recent_5_sessions")
        self.assertEqual(first["report_target_price"],140)
        self.assertEqual(first["report_date"],"2026-11-09")
        self.assertEqual(first["report_nids"],["3","4"])
        self.assertEqual(first["report_brokers"],2)
        self.assertEqual(count,2)

    def test_legacy_and_neutral_fallback_preserved(self):
        _,details,count=self.view(recent.daily_targets(self.records))
        self.assertEqual(details["000002"]["report_source"],"legacy_90d")
        self.assertEqual(details["000002"]["report_target_price"],115)
        self.assertEqual(details["000003"]["report_source"],"neutral_missing")
        self.assertIsNone(details["000004"]["report_date"])
        self.assertEqual(recent.summarize(details.values()),dict(recent_5_sessions=1,legacy_90d=1,neutral_missing=2))

    def test_missing_fresh_targets_equal_original_signal(self):
        values,details,count=self.view(recent.daily_targets([]))
        with patch.dict(sys.modules,{"kr_pair_core":SimpleNamespace(rank_z=lambda x:np.array(x))}):
            old,_,old_count=eng.report_view(self.base,self.names,self.end,self.buy,self.close)
        np.testing.assert_array_equal(values,old)
        self.assertEqual(count,old_count)

    def test_evidence_only_selected_recent_report_ids_and_trace(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"compact.jsonl"
            path.write_bytes(snap.encode_records([x for x in self.records if x["nid"]!="9"]))
            comparison=[{"stock_code":"000001","report_source":"recent_5_sessions","report_nids":["3","4"]}]
            docs=eng.compact_records(folder,self.end,self.buy,["000001"],snapshot={"compact":[path]},comparison=comparison)
            self.assertEqual({r["nid"] for r in docs},{"3","4"})
            result=trace.portfolio({"comparison":[{"stock_code":"000001","report_source":"recent_5_sessions","report_date":"2026-11-09","report_nids":["3","4"]}],"report_policy":{"version":recent.POLICY}})
            self.assertEqual(result["comparison"][0]["report_nids"],["3","4"])
            self.assertEqual(result["report_policy"]["version"],recent.POLICY)

    def test_policy_version_separates_output_directories(self):
        with tempfile.TemporaryDirectory() as folder:
            args=(folder,"portfolio","2026-11-10","2026-11-10",.5,.5,128,0,"report",0.,"snapshot")
            self.assertNotEqual(eng.output_dir(*args),eng.output_dir(*args,report_policy=recent.POLICY))


if __name__=="__main__":
    unittest.main()
