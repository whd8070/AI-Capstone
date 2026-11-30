"""Streamlit product navigation tests with no live market, subprocess or LLM."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest
import kr_product_web as ui

SCRIPT = """
from pathlib import Path
from types import SimpleNamespace
import datetime as dt
import streamlit as st
import kr_product_web as ui
project = Path(PROJECT_PATH)
ui.remember_inputs()
page = st.sidebar.radio("menu", list(ui.PAGES), format_func=ui.PAGES.get, key="app_page")
eng = SimpleNamespace(FIXED_K=128, FIXED_SEED=0)
if page == "connection":
    ui.connection_page(project, lambda: {
        "codex":{"ready":True,"state":"ready"},
        "claude":{"ready":False,"state":"not_installed","message":"not installed"}})
else:
    ui.render(project, dt.date(2025,11,4), dt.date(2026,11,4), eng, None,
              lambda: ["codex"], lambda x: x, threads=4, fee=20., fetch=False, page=page)
"""


class ProductUITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = AppTest.from_string("PROJECT_PATH = " + repr(self.tmp.name) + "\n" + SCRIPT).run()
        self.assertFalse(self.app.exception)

    def navigate(self, key):
        self.app.radio(key="app_page").set_value(key).run()
        self.assertFalse(self.app.exception)

    def test_home_cards_and_portfolio_ai_visible_without_result(self):
        self.assertTrue(self.app.button(key="product_home_design"))
        self.app.button(key="product_home_portfolio").click().run()
        self.assertFalse(self.app.exception)
        self.assertEqual(self.app.session_state["app_page"], "portfolio")
        self.assertTrue(self.app.button(key="product_explain").disabled)
        self.assertFalse(self.app.button(key="product_generate").disabled)
        self.assertEqual(self.app.selectbox(key="product_explain_backend").value, "codex")

    def test_connection_independent_and_research_navigation(self):
        self.app.button(key="product_home_connect").click().run()
        self.assertFalse(self.app.exception)
        self.assertEqual(self.app.session_state["app_page"], "connection")
        self.assertTrue(self.app.button(key="product_connection_recheck"))
        self.navigate("research")
        self.assertTrue(self.app.button(key="product_research_run"))
        self.assertNotIn("product_generate", [x.key for x in self.app.button])

    def test_single_product_menu_and_fixed_chart(self):
        import pandas as pd
        self.assertNotIn("advanced", ui.PAGES)
        self.assertNotIn("reports", ui.PAGES)
        self.assertIn("connection", ui.PAGES)
        chart = ui.performance_chart(pd.DataFrame({"기본 MOM+PAIR":[1.,1.1], "선택 전략":[1.,.9]},
                                     index=pd.to_datetime(["2026-01-01","2026-02-01"]))).to_dict()
        self.assertNotIn("params",chart)
        self.assertNotIn("selection",chart)
        line, hit = chart["layer"]
        self.assertEqual(line["encoding"]["x"]["axis"]["format"],"%m-%d")
        self.assertEqual(line["encoding"]["y"]["axis"]["format"],".0%")
        self.assertEqual(hit["mark"]["type"],"rect")
        self.assertEqual(hit["encoding"]["y"]["value"],0)
        self.assertEqual(hit["encoding"]["y2"]["value"],320)
        self.assertEqual([x["field"] for x in hit["encoding"]["tooltip"]],
                         ["date","baseline","selected","difference"])
        self.assertNotIn("params",hit)
        self.assertNotIn("params",line)
        self.assertEqual(chart["background"],"#FFFFFF")
        self.assertEqual(chart["config"]["view"]["fill"],"#FFFFFF")
        self.assertEqual(chart["config"]["axis"]["labelColor"],"#475569")

    def test_smoke_chart_dates_precision_and_two_strategy_hover(self):
        import pandas as pd
        nav = pd.DataFrame({"기본 MOM+PAIR":[1.,.998,1.0051],
                            "선택 전략":[1.,.9981,1.0047]},
                           index=pd.to_datetime(["2025-11-05","2025-11-06","2025-11-12"]))
        for kind in ("return","drawdown"):
            chart=ui.performance_chart(nav,kind).to_dict()
            line, hit=chart["layer"]
            ticks=line["encoding"]["x"]["axis"]["values"]
            self.assertEqual([x["date"] for x in ticks],[5,6,12])
            self.assertEqual(line["encoding"]["y"]["axis"]["format"],".2%")
            rows=chart["datasets"][hit["data"]["name"]]
            self.assertEqual(len(rows),3)
            self.assertEqual(rows[0]["right"],rows[1]["left"])
            self.assertEqual(rows[1]["right"],rows[2]["left"])
            self.assertAlmostEqual(rows[1]["difference"],.01)
            self.assertEqual(hit["encoding"]["tooltip"][1]["format"],".2%")
            self.assertNotIn("bind",str(hit.get("params",[])))

    def test_library_pin_cancel_and_confirm_delete(self):
        import kr_product as product
        import kr_trace as trace
        root=Path(self.tmp.name)
        with patch.object(trace,"PATH",root/"trace.jsonl"):
            record=product.save(root,"고정 테스트",product.DEFAULT_FORMULA,product.DEFAULT_PROFILE)[0]
            uid=record["id"]
            self.app.run()
            self.app.selectbox(key="product_library_pick").set_value(uid).run()
            self.assertFalse(self.app.exception)
            self.app.button(key="product_pin").click().run()
            self.assertFalse(self.app.exception)
            self.assertEqual(product.pinned_ids(root),{uid})
            self.assertTrue(self.app.selectbox(key="product_library_pick").options[0].startswith("📌"))
            self.assertEqual(self.app.session_state["product_active"]["id"],"default")
            self.app.button(key="product_delete").click().run()
            self.app.button(key="product_delete_cancel").click().run()
            self.assertIn(uid,[x["id"] for x in product.list_versions(root)[0]])
            self.app.button(key="product_load").click().run()
            self.assertEqual(self.app.session_state["product_active"]["id"],uid)
            self.app.button(key="product_delete").click().run()
            self.app.button(key="product_delete_confirm").click().run()
            self.assertFalse(self.app.exception)
            self.assertEqual(self.app.session_state["product_active"]["id"],"default")
            self.assertNotIn(uid,[x["id"] for x in product.list_versions(root)[0]])
            self.assertTrue(self.app.button(key="product_delete").disabled)

    def test_design_draft_survives_page_switch(self):
        self.navigate("design")
        name = "product_design_default_0name"
        self.app.text_input(key=name).set_value("임시 전략").run()
        self.assertFalse(self.app.exception)
        self.navigate("home")
        self.navigate("design")
        self.assertEqual(self.app.text_input(key=name).value, "임시 전략")


if __name__ == "__main__":
    unittest.main()
