"""Product action contracts, using actual store/diagnostic and injected engine doubles."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import kr_product as p
import kr_trace as trace


class ProductTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name)
        self.path = self.project / "trace.jsonl"
        self.patch = patch.object(trace, "PATH", self.path)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.profile = p.DEFAULT_PROFILE.copy()
        self.settings = dict(K=128, seed=0, threads=4, fetch=False)
        self.day = dt.date(2026,11,5)

    def records(self):
        return [json.loads(x) for x in self.path.read_text(encoding="utf-8").splitlines()]

    def save(self, parent=None):
        return p.save(self.project, "test", p.DEFAULT_FORMULA, self.profile, parent=parent)[0]

    def test_versions_are_immutable_and_load_is_independent(self):
        one = self.save()
        two = self.save(one)
        copy = self.save()
        self.assertEqual((one["version"],two["version"],copy["version"]),(1,2,1))
        self.assertEqual(two["parent"],one["id"])
        self.assertNotEqual(copy["family"],one["family"])
        self.assertEqual(p.load(self.project,one["id"]),one)
        self.assertEqual(len(p.list_versions(self.project)[0]),4)
        self.assertEqual([x["action"] for x in self.records()],["strategy_save"]*3+["strategy_load"])

    def test_pin_persists_and_does_not_change_strategy(self):
        one=self.save(); two=self.save(one)
        original=(p.library_root(self.project)/(one["id"]+".json")).read_bytes()
        p.set_pinned(self.project,one["id"],True)
        rows,_=p.list_versions(self.project)
        self.assertEqual(p.ordered_versions(self.project,rows)[0]["id"],one["id"])
        self.assertEqual(p.pinned_ids(self.project),{one["id"]})
        self.assertEqual((p.library_root(self.project)/(one["id"]+".json")).read_bytes(),original)
        p.set_pinned(self.project,one["id"],False)
        self.assertEqual(p.ordered_versions(self.project,rows)[0]["id"],"default")
        self.assertEqual(self.records()[-1]["action"],"strategy_pin")

    def test_delete_one_version_keeps_history_and_monotonic_version(self):
        one=self.save(); two=self.save(one)
        p.set_pinned(self.project,two["id"],True)
        p.delete(self.project,two["id"])
        rows,_=p.list_versions(self.project)
        self.assertNotIn(two["id"],[x["id"] for x in rows])
        self.assertEqual(p.load(self.project,one["id"]),one)
        self.assertTrue((p.library_root(self.project)/"deleted"/(two["id"]+".json")).is_file())
        three=self.save(one)
        self.assertEqual(three["version"],3)
        self.assertNotIn(two["id"],[x["id"] for x in p.ordered_versions(self.project,rows)])
        self.assertTrue(any(x["action"]=="strategy_delete" and x["status"]=="completed" for x in self.records()))

    def test_delete_active_clears_current_results_and_protects_default(self):
        record=self.save()
        state={"product_active":record,"product_result":{"old":True},"product_result_key":"old",
               "product_job":{"strategy_id":record["id"]}}
        p.delete(self.project,record["id"])
        p.after_delete(state,record["id"])
        self.assertEqual(state["product_active"]["id"],"default")
        self.assertNotIn("product_result",state)
        self.assertNotIn("product_job",state)
        for invalid in ("default","../other",record["id"]):
            with self.assertRaises(ValueError):
                p.delete(self.project,invalid)
        self.assertEqual(p.list_versions(self.project)[0][0]["id"],"default")

    def test_reject_invalid_save_and_tampered_load(self):
        with self.assertRaises(ValueError):
            p.save(self.project,"bad","report.__class__",self.profile)
        self.assertEqual(len(p.list_versions(self.project)[0]),1)
        one=self.save()
        file=p.library_root(self.project)/(one["id"]+".json")
        file.write_text(json.dumps({**one,"formula":"report.__class__"}),encoding="utf-8")
        with self.assertRaises(ValueError):
            p.load(self.project,one["id"])
        self.assertEqual(self.records()[-1]["status"],"rejected")

    def test_corrupt_file_not_overwritten(self):
        root=p.library_root(self.project);root.mkdir(parents=True)
        file=root/"bad.json";file.write_text("{broken")
        self.assertEqual(len(p.list_versions(self.project)[1]),1)
        self.save()
        self.assertEqual(file.read_text(),"{broken")

    def test_selection_and_date_isolate_results(self):
        one=self.save(); two=self.save(one)
        state={"kr_formula":"advanced", "kr_report_portfolio":{"old":True}}
        p.activate(state,one)
        key=p.result_key(one,self.day,self.settings)
        state.update(product_result={"buy_date":str(self.day)},product_result_key=key)
        self.assertIsNotNone(p.matching_result(state,key))
        self.assertIsNone(p.matching_result(state,p.result_key(one,self.day+dt.timedelta(days=1),self.settings)))
        p.activate(state,two)
        self.assertIsNone(p.matching_result(state,key))
        self.assertEqual(state["kr_formula"],"advanced")
        self.assertEqual(state["kr_report_portfolio"],{"old":True})

    def test_portfolio_only_and_explain_does_not_reinfer(self):
        engine=Mock()
        result=dict(buy_date=str(self.day),formula=p.DEFAULT_FORMULA,comparison=[],agent_used="local")
        engine.portfolio_for_buy_date.return_value=result
        engine.regenerate_portfolio_explanation.return_value={**result,"agent_used":"codex"}
        state={}
        p.generate(state,p.DEFAULT,self.day,self.settings,engine,self.project)
        engine.portfolio_for_buy_date.assert_called_once()
        engine.regenerate_portfolio_explanation.assert_not_called()
        p.explain(state,p.DEFAULT,p.result_key(p.DEFAULT,self.day,self.settings),"codex",engine)
        engine.portfolio_for_buy_date.assert_called_once()
        engine.regenerate_portfolio_explanation.assert_called_once()
        self.assertEqual([x["action"] for x in self.records()],["portfolio_generate","portfolio_ai_explain"])

    def test_failed_new_portfolio_clears_old_result(self):
        state={"product_result":{"buy_date":"old"},"product_result_key":"old"}
        engine=Mock()
        engine.portfolio_for_buy_date.side_effect=RuntimeError("failed")
        with self.assertRaises(RuntimeError):
            p.generate(state,p.DEFAULT,self.day,self.settings,engine,self.project)
        self.assertNotIn("product_result",state)
        self.assertNotIn("product_result_key",state)
        self.assertEqual(self.records()[-1]["status"],"error")

    def test_backtest_independent_worker_and_request_identity(self):
        jobs=Mock()
        jobs.submit.return_value=(self.project/"job",True)
        start=dt.date(2026,10,27)
        job=p.research(p.DEFAULT,start,self.day,{**self.settings,"fee_bps_side":20.},jobs,self.project)
        args,kw=jobs.submit.call_args
        self.assertEqual(args[1]["formula"],p.DEFAULT_FORMULA)
        self.assertEqual(kw["trace_envelope"]["input"]["strategy_id"],"default")
        self.assertTrue(p.research_matches(job,p.DEFAULT,start,self.day,{**self.settings,"fee_bps_side":20.}))
        self.assertFalse(p.research_matches(job,p.DEFAULT,start,self.day,{**self.settings,"fee_bps_side":21.}))
        self.assertFalse(self.path.exists()) # only the actual worker writes completed trace

    def test_minimum_weight_saved_loaded_and_passed_to_engines(self):
        record=p.save(self.project,"filtered",p.DEFAULT_FORMULA,self.profile,min_weight_pct=.5)[0]
        self.assertEqual(p.load(self.project,record["id"])["min_weight_pct"],.5)
        engine=Mock()
        engine.portfolio_for_buy_date.return_value=dict(buy_date=str(self.day),formula=p.DEFAULT_FORMULA,
                    comparison=[],agent_used="local",allocation_policy={"min_weight_pct":.5})
        p.generate({},record,self.day,self.settings,engine,self.project)
        self.assertEqual(engine.portfolio_for_buy_date.call_args.kwargs["min_weight_pct"],.5)
        jobs=Mock()
        jobs.submit.return_value=(self.project/"job",True)
        p.research(record,dt.date(2026,10,27),self.day,self.settings,jobs,self.project)
        self.assertEqual(jobs.submit.call_args.args[1]["min_weight_pct"],.5)
        self.assertEqual(self.records()[-1]["output"]["allocation_policy"]["min_weight_pct"],.5)

    def test_smoke_and_full_backtest_are_distinct(self):
        jobs=Mock()
        jobs.submit.return_value=(self.project/"job",True)
        start=dt.date(2026,10,27)
        opts={**self.settings,"fee_bps_side":20.}
        result=p.research(p.DEFAULT,start,self.day,opts,jobs,self.project,max_signals=5)
        self.assertEqual(jobs.submit.call_args.args[1]["max_signals"],5)
        self.assertTrue(p.research_matches(result,p.DEFAULT,start,self.day,opts,max_signals=5))
        self.assertFalse(p.research_matches(result,p.DEFAULT,start,self.day,opts))

    def test_invalid_period_does_not_submit(self):
        jobs=Mock()
        with self.assertRaises(ValueError):
            p.research(p.DEFAULT,self.day,self.day,self.settings,jobs,self.project)
        jobs.submit.assert_not_called()

    def test_rule_proposal_does_not_call_llm(self):
        import kr_formula_agent
        with patch.object(kr_formula_agent,"rule_based",wraps=kr_formula_agent.rule_based) as rule:
            # rule_based internally uses propose with a no-LLM double
            result=p.propose(p.DEFAULT,self.profile,"",None,kr_formula_agent)
            rule.assert_called_once()
        self.assertEqual(result["usage"]["calls"],0)
        self.assertEqual(self.records()[-1]["action"],"formula_rule")


if __name__=="__main__":
    unittest.main()
