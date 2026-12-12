import unittest
from notebook import male_trend as model, scoring_guide as guide


class GuideTests(unittest.TestCase):
    def test_examples(self):
        for pair in model.PROFILES.values():
            for gender in model.SEX:
                spec = pair[model.SEX[gender]]
                lo, hi, bias = spec["weight"]
                for z, jitter in [(-5,-1),(0,0),(2.5,1),(5,1)]:
                    result = guide.example(pair, gender, (lo+hi)/2+bias, z, jitter)
                    mid, center, mu, sigma, raw, kg, u, e, v, score, low, high, q = result
                    self.assertAlmostEqual(mu, center)
                    self.assertTrue(lo <= kg <= hi)
                    self.assertTrue(0 <= u <= 1 and 0 <= v <= 1)
                    self.assertAlmostEqual(low + .9*(high-low),model.diamond_line(pair))
                    if q is not None:
                        self.assertAlmostEqual(low + q*(high-low),score)
                    else:
                        self.assertEqual(score,0)

    def test_oryx_great_one_table(self):
        self.assertEqual(guide.GREAT["scimitar_horned_oryx"]["male"][:2],[211,231])
        self.assertNotIn("nilgai",guide.GREAT)
