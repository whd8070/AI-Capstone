"""No live network/CLI: decision, immutable snapshot, worker and trace contracts."""
import datetime as dt
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import pandas as pd
import kr_report_auto as auto
import kr_report_auto_worker as worker
import kr_report_snapshot as snap
import kr_report_engine as eng
import kr_product as product
import kr_trace as trace


class ReportAutoTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo=Path(self.tmp.name)
        self.project=self.repo/"src"/"diffusion"
        self.project.mkdir(parents=True)
        base=self.repo/"agents"/"collection"/"data"/"handoff"
        base.mkdir(parents=True)
        self.frame=pd.DataFrame([{"stock_code":"005930","date":"2026-11-04","tp_median":100}])
        self.records=[{"nid":"1","date":"2026-11-04","stock_code":"005930"}]
        self.frame.to_csv(base/"daily_consensus.csv",index=False,encoding="utf-8-sig")
        (base/"reports_compact.jsonl").write_bytes(snap.encode_records(self.records))
        self.log=self.repo/"trace.jsonl"
        self.p=patch.object(trace,"PATH",self.log)
        self.p.start()
        self.addCleanup(self.p.stop)
        self.strategy=product.DEFAULT.copy()
        self.cfg={**auto.DEFAULT,"mode":"ai"}
        self.plan=dict(start="2026-11-05",end="2026-11-10",can_fetch=True,
                       already_downloaded=3,already_extracted=1,pending_extraction=2)

    def records_logged(self):
        return [json.loads(x) for x in self.log.read_text(encoding="utf-8").splitlines()]

    def test_default_off_and_invalid_optin(self):
        self.assertEqual(auto.config(self.project)["mode"],"off")
        with self.assertRaises(ValueError):
            auto.save_config(self.project,{**self.cfg,"limit":0})
        auto.save_config(self.project,self.cfg)
        self.assertEqual(auto.config(self.project),self.cfg)
        (auto.root(self.project)/"settings.json").write_text("bad")
        self.assertEqual(auto.config(self.project)["mode"],"off")

    def test_decisions(self):
        end="2026-11-10";base="2026-11-04"
        for cfg,formula,until,kwargs,expected in [
            (auto.DEFAULT,"report",end,{},"disabled"),
            (self.cfg,"mom+pair",end,{},"report_not_used"),
            (self.cfg,"report",base,{},"base_covers_request"),
            (self.cfg,"report",end,{"fetch":False},"remote_fetch_disabled"),
            (self.cfg,"report",end,{"smoke":True},"quick_check"),
            (self.cfg,"report",end,{},"needed")]:
            self.assertEqual(auto.decision(cfg,formula,until,base,{},**kwargs),expected)
        prior=dict(job_id="test",status="completed",started=time.time())
        self.assertEqual(auto.decision(self.cfg,"report",end,base,prior),"daily_budget_cooldown")
        prior["status"]="running"
        self.assertEqual(auto.decision(self.cfg,"report",end,base,prior),"already_running")

    def test_snapshot_isolation_and_invalid_publish(self):
        old=snap.capture(self.project,eng.report_files(self.project))
        newer=snap.publish(self.project,self.frame.assign(tp_median=200),self.records+[{"nid":"2","date":"2026-11-05","stock_code":"005930"}])
        self.assertNotEqual(old["version"],newer["version"])
        self.assertEqual(eng.load_consensus(self.project,snapshot=old).tp_median.iloc[0],100)
        self.assertEqual(eng.load_consensus(self.project).tp_median.iloc[0],200)
        self.assertEqual(len(snap.resolve(self.project,old["version"])["compact"][0].read_text().splitlines()),1)
        with self.assertRaises(ValueError):
            snap.publish(self.project,pd.concat([self.frame,self.frame]),self.records)
        self.assertEqual(snap.current(self.project)["version"],newer["version"])

    def test_disabled_request_still_traces_snapshot_without_launch(self):
        with patch.object(auto,"spawn") as pop:
            context=auto.prepare(self.project,self.strategy,dt.date(2026,11,10),"portfolio")
        pop.assert_not_called()
        self.assertEqual(context["reason"],"disabled")
        row=self.records_logged()[-1]
        self.assertEqual(row["action"],"report_auto_check")
        self.assertEqual(row["status"],"skipped")
        self.assertEqual(row["output"]["report_snapshot_id"],context["report_snapshot_id"])

    def test_prepare_once_and_pins_version(self):
        auto.save_config(self.project,self.cfg)
        with patch.object(auto,"spawn",return_value=Mock(pid=123)) as pop:
            first=auto.prepare(self.project,self.strategy,dt.date(2026,11,10),"portfolio")
            second=auto.prepare(self.project,self.strategy,dt.date(2026,11,11),"backtest")
        pop.assert_called_once()
        self.assertEqual(first["reason"],"queued")
        self.assertEqual(second["reason"],"already_running")
        self.assertEqual(second["job_id"],first["job_id"])
        self.assertEqual(auto.latest(self.project)["check_id"],first["check_id"])
        self.assertEqual(auto.latest(self.project)["requested_snapshot"]["version"],first["report_snapshot_id"])

    def make_request(self):
        auto.save_config(self.project,self.cfg)
        with patch.object(auto,"spawn",return_value=Mock(pid=123)):
            context=auto.prepare(self.project,self.strategy,dt.date(2026,11,10),"portfolio")
        folder=auto.root(self.project)/"jobs"/context["job_id"]
        return folder,json.loads((folder/"request.json").read_text(encoding="utf-8"))

    def test_worker_no_login_pdf_only_preserves_version(self):
        folder,req=self.make_request()
        with patch.object(worker,"collection_plan",return_value=self.plan), \
             patch.object(worker,"codex_status",return_value={"ready":False,"state":"not_logged_in"}), \
             patch.object(eng,"_refresh_collection_to",return_value="pdf") as refresh:
            out=worker.run(self.project,folder,req)
        self.assertTrue(refresh.call_args.kwargs["download_only"])
        self.assertEqual(out["reason"],"pdf_only_no_ai")
        self.assertFalse(out["snapshot_changed"])
        self.assertTrue(out["previous_snapshot_retained"])
        row=self.records_logged()[-1]
        self.assertEqual(row["action"],"report_auto_refresh")
        self.assertEqual(row["input"]["check_id"],req["check_id"])
        started=next(x for x in self.records_logged() if x["action"]=="report_auto_started")
        self.assertEqual(started["input"]["refresh_request_id"],row["request_id"])
        self.assertEqual(row["output"]["pending_after"],2)

    def test_worker_failure_retains_previous(self):
        folder,req=self.make_request()
        with patch.object(worker,"collection_plan",return_value=self.plan), \
             patch.object(worker,"codex_status",return_value={"ready":True,"state":"ready"}), \
             patch.object(eng,"_refresh_collection_to",side_effect=RuntimeError("partial extraction")):
            out=worker.run(self.project,folder,req)
        self.assertEqual(out["status"],"failed")
        self.assertFalse(out["snapshot_changed"])
        self.assertTrue(out["previous_snapshot_retained"])
        self.assertEqual(self.records_logged()[-1]["status"],"error")

    def test_worker_publish_and_pinned_calculation(self):
        folder,req=self.make_request()
        def update(project,until,**kwargs):
            kwargs["progress"]("PDF 다운로드","downloaded")
            snap.publish(project,self.frame.assign(tp_median=200),self.records)
        with patch.object(worker,"collection_plan",return_value=self.plan), \
             patch.object(worker,"codex_status",return_value={"ready":True,"state":"ready"}), \
             patch.object(eng,"_refresh_collection_to",side_effect=update):
            out=worker.run(self.project,folder,req)
        self.assertTrue(out["snapshot_changed"])
        self.assertTrue(out["previous_snapshot_retained"])
        old=snap.resolve(self.project,req["requested_snapshot"]["version"])
        self.assertEqual(eng.load_consensus(self.project,snapshot=old).tp_median.iloc[0],100)
        self.assertEqual(eng.load_consensus(self.project).tp_median.iloc[0],200)

    def test_worker_rechecks_consent(self):
        folder,req=self.make_request()
        auto.save_config(self.project,auto.DEFAULT)
        with patch.object(worker,"collection_plan",return_value=self.plan), \
             patch.object(worker,"codex_status") as auth, \
             patch.object(eng,"_refresh_collection_to") as refresh:
            out=worker.run(self.project,folder,req)
        auth.assert_not_called()
        refresh.assert_not_called()
        self.assertEqual(out["reason"],"settings_changed")

    def test_collection_lock_prevents_concurrent_writer(self):
        lockfile=snap.root(self.project)/"collection.lock"
        with snap.lock(lockfile):
            with self.assertRaises(BlockingIOError):
                with snap.lock(lockfile):
                    pass

    def test_product_passes_pinned_snapshot_and_trace_link(self):
        context=auto.prepare(self.project,self.strategy,dt.date(2026,11,10),"portfolio")
        engine=Mock()
        engine.portfolio_for_buy_date.return_value=dict(buy_date="2026-11-10",formula=self.strategy["formula"],comparison=[],
            report_snapshot=snap.metadata(snap.resolve(self.project,context["report_snapshot_id"])))
        settings=dict(K=128,seed=0,threads=4,fetch=False)
        product.generate({},self.strategy,dt.date(2026,11,10),settings,engine,self.project,report_context=context)
        self.assertEqual(engine.portfolio_for_buy_date.call_args.kwargs["report_snapshot_id"],context["report_snapshot_id"])
        row=self.records_logged()[-1]
        self.assertEqual(row["input"]["report_auto"]["check_id"],context["check_id"])
        self.assertEqual(row["output"]["report_snapshot"]["version"],context["report_snapshot_id"])
        jobs=Mock()
        jobs.submit.return_value=(self.project/"job",True)
        product.research(self.strategy,dt.date(2026,11,4),dt.date(2026,11,10),{**settings,"fee_bps_side":20.},jobs,self.project,report_context=context)
        self.assertEqual(jobs.submit.call_args.args[1]["report_snapshot_id"],context["report_snapshot_id"])


if __name__=="__main__":
    unittest.main()
