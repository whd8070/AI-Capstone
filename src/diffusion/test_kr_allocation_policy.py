import unittest
import tempfile
from pathlib import Path
import numpy as np
from kr_allocation_policy import apply_min_weight, validate_min_weight
from kr_report_engine import output_dir
from kr_product_progress import phase, run


class AllocationTests(unittest.TestCase):
    def test_strict_threshold_and_proportional(self):
        w = np.array([.49,.501,.004,.005,0.])
        out, meta = apply_min_weight(w,.5)
        np.testing.assert_allclose(out, np.array([.49,.501,0,.005,0])/.996)
        self.assertEqual(meta["removed_count"],1)
        self.assertAlmostEqual(meta["removed_weight_pct"],.4)
        self.assertAlmostEqual(out.sum(),1.)
        self.assertTrue(np.all(out[out>0]>=.005))

    def test_zero_is_exact_legacy(self):
        w=np.array([.999,.001,0.])
        out, meta=apply_min_weight(w,0)
        np.testing.assert_array_equal(out,w)
        self.assertIsNone(meta)

    def test_invalid_and_all_removed(self):
        for bad in [-1,11,float("nan"),float("inf"),"0.5",True]:
            with self.assertRaises(ValueError):
                validate_min_weight(bad)
        with self.assertRaises(ValueError):
            apply_min_weight(np.ones(44)/44,10)
        with self.assertRaises(ValueError):
            apply_min_weight([.2,.2],.5)

    def test_output_folders_do_not_mix_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            args=(Path(tmp),"portfolio","2026-11-05","2026-11-05",.5,.5,128,0,"mom")
            self.assertEqual(output_dir(*args),output_dir(*args,0.))
            self.assertNotEqual(output_dir(*args),output_dir(*args,.5))

    def test_progress_actual_phases(self):
        self.assertEqual(phase("portfolio","시세 준비 완료 · 1.00초")[1:],(1,5))
        self.assertEqual(phase("portfolio","결과 저장 완료")[1:],(5,5))
        self.assertEqual(phase("ai","독립 검증 에이전트 호출 2/3")[1:],(3,6))
        seen=[]
        def work(report):
            report("시세 준비 완료")
            return 3
        self.assertEqual(run(work,lambda *args:seen.append(args),"portfolio",interval=.01),3)
        self.assertTrue(seen)


if __name__=="__main__":
    unittest.main()
