import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from notebook import male_trend as trend


class MaleTrendTests(unittest.TestCase):
    def test_bias_in_kg_before_normalization(self):
        self.assertAlmostEqual(trend.normalized(120, (100, 200, 5)), .90)
        self.assertAlmostEqual(trend.sampling_mu(120, (100, 200, 5)), 190)
        self.assertAlmostEqual(trend.sampling_mu(120, (100, 200, 5), 0), 155)
        self.assertAlmostEqual(trend.sampling_mu(205.63154, (109, 308, 0)), 211.36846)
        self.assertAlmostEqual(trend.normalized(208.5, (109, 308, 0)), .50)
        self.assertLess(trend.normalized(220, (109, 308, 0)), .50)
        self.assertEqual(trend.profile(22, "NILGAI")["male"]["weight"], [109, 308, 0])

    def test_separate_sexes(self):
        animals = [{"Gender": g, "Weight": w} for g,w in
                   [(1, 150), (2, 120), (1, 250), (1, float("nan")), (1, 0)]]
        doc = {"Populations":[{"NameHashId":0x6AFEE60D, "Groups":[{"Animals":animals}]}]}
        self.assertEqual(trend.summarize(doc, 22), {(1,"NILGAI"): (2,200), (2,"NILGAI"): (1,120)})

    def test_calendar(self):
        date = datetime(2024, 2, 29)
        self.assertEqual(trend.period(date, "月")[1], datetime(2024, 3, 1))
        self.assertEqual(trend.period(date, "年", -1)[0], datetime(2023, 1, 1))
        self.assertEqual(trend.period(datetime(2025, 1, 1), "月", -1)[0], datetime(2024, 12, 1))

    def test_aggregation_and_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp)/"trend.db"
            ctx = Path(tmp), 22
            with patch.object(trend.drink_zones, "_stamp",return_value=(0,0,0,1)), \
                 patch.object(trend.drink_zones, "_document",return_value={}), \
                 patch.object(trend,"summarize",return_value={(1,"NILGAI"):(20,200)}):
                previous = trend.capture(db,ctx,None)
                self.assertEqual(previous,trend.capture(db,ctx,previous))
            with sqlite3.connect(db) as con:
                for i,(m,d,h) in enumerate([(1,1,1),(1,1,2),(1,2,1),(2,1,1)]):
                    ns = int(datetime(2024,m,d,h).timestamp())*10**9
                    con.execute("INSERT INTO samples VALUES(?,?,?,?,?,?)",(tmp,22,"NILGAI",ns,20,200+i))
            con.close()
            for mode,expected in zip("日月年",[[200,201],[201,202],[202,203]]):
                dates = trend.period(datetime(2024,1,1),mode)
                points = trend.series(db,ctx,"NILGAI",*dates,mode)
                self.assertEqual([p[2] for p in points],expected)
                self.assertFalse(trend.series(db,(Path(tmp),1),"NILGAI",*dates,mode))


    def test_scoring_profiles(self):
        from notebook import species_db
        for reserve, populations in trend.POPULATIONS.items():
            self.assertEqual(set(populations.values()), {sp.code for sp in species_db.species_for_reserve(reserve)})
        for pair in trend.PROFILES.values():
            for gender in (1, 2):
                previous = (0, 0)
                for mu in (0, .25, .5, .75, 1):
                    a, b = trend.diamond_range(mu, pair, gender)
                    self.assertTrue(0 <= a <= b <= 1)
                    self.assertTrue(a >= previous[0] and b >= previous[1])
                    previous = a,b

    def test_sex_specific_thresholds(self):
        from statistics import NormalDist
        oryx = trend.profile(22, "SCIMITAR_HORNED_ORYX")
        self.assertAlmostEqual(trend.diamond_line(oryx), 153.496614, places=5)
        self.assertEqual(trend.diamond_range(.99, oryx, 2), (0,0))
        self.assertEqual(trend.diamond_range(.99, trend.profile(22, "NILGAI"), 2), (0,0))
        self.assertEqual(trend.diamond_range(.99, trend.PROFILES["eu_hare"], 1), (0,0))
        self.assertGreater(trend.diamond_range(.5, trend.PROFILES["eu_hare"], 2)[0], 0)
        self.assertEqual(trend.diamond_range(.5, trend.PROFILES["chamois"], 2)[0], 0)
        normal = NormalDist(.5,.15)
        for gender, target in [(1,(337.6-196)/146), (2,.90)]:
            lower,upper = trend.diamond_range(.5, trend.PROFILES["gemsbok"], gender)
            self.assertAlmostEqual(lower,1-normal.cdf(target+.02))
            self.assertAlmostEqual(upper,1-normal.cdf(target-.02))

    def test_old_history_and_dual_capture(self):
        from contextlib import closing
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/"trend.db"
            ctx=Path(tmp),22
            start,end=trend.period(datetime(2026,12,11),"日")
            ns=int(start.timestamp())*10**9
            with closing(sqlite3.connect(db)) as con, con:
                con.execute("CREATE TABLE samples(account,reserve,species,modified,count,kg,PRIMARY KEY(account,reserve,species,modified))")
                con.execute("INSERT INTO samples VALUES(?,?,?,?,?,?)",(tmp,22,"NILGAI",ns,8,194))
            def read(g):
                return trend.series(db,ctx,"NILGAI",start,end,"日",g)
            self.assertFalse(read(2))
            with patch.object(trend.drink_zones, "_stamp",return_value=(0,0,0,ns+120*10**9)), \
                 patch.object(trend.drink_zones, "_document",return_value={}), \
                 patch.object(trend,"summarize",return_value={(1,"NILGAI"):(21,204),(2,"NILGAI"):(42,151)}):
                trend.capture(db,ctx,None)
            self.assertEqual([x[2] for x in read(1)],[194,204])
            self.assertEqual([x[2] for x in read(2)],[151])
            self.assertAlmostEqual(read(2)[0][-1],(213-151)/113)

    def test_uniform_probability(self):
        pair = trend.profile(22, "SCIMITAR_HORNED_ORYX")
        mu = .4873079913
        self.assertAlmostEqual(trend.diamond_probability(mu, pair, 1), .004220871)
        self.assertEqual(trend.diamond_probability(mu, pair, 2), 0)
        for settings in trend.PROFILES.values():
            for sex in (1, 2):
                lo, hi = trend.diamond_range(mu, settings, sex)
                self.assertTrue(lo <= trend.diamond_probability(mu, settings, sex) <= hi)

    def test_estimated_counts(self):
        pair = trend.profile(1, "BLACK_BEAR")
        self.assertEqual(trend.estimated_levels([10, 40, 165, 290, 330], pair, 9),
                         [2,0,0,0,1,0,0,0,2])
