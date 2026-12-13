import datetime as dt
import os
import unittest

from spendguard import core
from spendguard.core import (CUT, HOLD, LEARNING, PAUSE, RAISE, RECENT, TOP_UP, TRIM, Config,
                             load, plan, read_csv, summary)

EX = os.path.join(os.path.dirname(__file__), "..", "examples")
TODAY = dt.date(2026, 12, 13)


def rows_for(name, budget, convs, channel="Meta", spend=None):
    out = []
    for i, c in enumerate(convs):
        day = TODAY - dt.timedelta(days=len(convs) - i)
        out.append({"date": day.isoformat(), "channel": channel, "ad_set": name,
                    "spend": budget if spend is None else spend, "conversions": c,
                    "budget": budget})
    return out


def run(rows, edits=(), **kw):
    cfg = Config(**kw)
    moves = plan(load(rows, list(edits), TODAY, cfg), TODAY, cfg)
    return {m.ad_set: m for m in moves}, moves


class PlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import subprocess, sys
        subprocess.run([sys.executable, os.path.join(EX, "make_examples.py")], check=True)

    def example(self, **kw):
        return run(read_csv(f"{EX}/daily.csv"), read_csv(f"{EX}/edits.csv"), **kw)

    def test_total_kept_by_default(self):
        _, moves = self.example()
        s = summary(moves)
        self.assertAlmostEqual(s["budget_now"], s["budget_after"], places=2)

    def test_winner_raised_within_step(self):
        by, _ = self.example()
        m = by["meta-lookalike"]
        self.assertEqual(m.action, RAISE)
        self.assertAlmostEqual(m.proposed, 48.0)
        self.assertGreater(m.p_better, 0.9)

    def test_loser_cut(self):
        by, _ = self.example()
        self.assertEqual(by["google-generic"].action, CUT)
        self.assertLess(by["google-generic"].proposed, 30)
        self.assertGreaterEqual(by["google-generic"].proposed, 24)

    def test_learning_ad_set_untouched(self):
        by, _ = self.example()
        m = by["google-brand"]
        self.assertEqual(m.action, LEARNING)
        self.assertEqual(m.proposed, m.budget)

    def test_no_results_paused(self):
        by, _ = self.example()
        self.assertEqual((by["tiktok-test"].action, by["tiktok-test"].proposed), (PAUSE, 0.0))

    def test_tired_creative_flagged_and_not_topped_up(self):
        by, _ = self.example()
        m = by["youtube-shorts"]
        self.assertTrue(m.creative_tired)
        self.assertLessEqual(m.proposed, m.budget)

    def test_no_move_exceeds_step(self):
        _, moves = self.example(max_step=0.15)
        for m in moves:
            if m.action != PAUSE and m.budget:
                self.assertLessEqual(abs(m.change_pct), 15.0 + 0.01, m.ad_set)

    def test_new_total_in_steps(self):
        _, moves = self.example(total_budget=90)
        s = summary(moves, 90)
        self.assertGreater(s["over_total"], 0)
        self.assertTrue(all(m.proposed <= m.budget for m in moves))
        self.assertFalse(any(m.action == RAISE for m in moves))

    def test_small_numbers_stay_on_hold(self):
        rows = rows_for("a", 20, [1, 0, 0, 1, 0]) + rows_for("b", 20, [0, 1, 0, 0, 1])
        by, _ = run(rows)
        self.assertEqual({by["a"].action, by["b"].action}, {HOLD})

    def test_recent_edit_holds(self):
        rows = rows_for("a", 20, [5] * 14) + rows_for("b", 20, [1] * 14)
        edits = [{"ad_set": "a", "date": (TODAY - dt.timedelta(days=1)).isoformat()}]
        by, _ = run(rows, edits, learning_events=3)
        self.assertEqual(by["a"].action, RECENT)

    def test_future_rows_and_old_rows_ignored(self):
        rows = rows_for("a", 20, [2] * 30)
        rows.append({"date": (TODAY + dt.timedelta(days=2)).isoformat(), "channel": "Meta",
                     "ad_set": "a", "spend": 999, "conversions": 0, "budget": 20})
        sets = load(rows, [], TODAY, Config())
        self.assertEqual(sets[0].spend, 20 * 14)

    def test_no_spend(self):
        by, _ = run(rows_for("a", 0, [0, 0], spend=0))
        self.assertEqual(by["a"].action, HOLD)

    def test_hold_moved_is_relabelled(self):
        rows = (rows_for("good", 40, [6] * 14) + rows_for("mid", 30, [3] * 14)
                + rows_for("bad", 30, [0, 1] * 7))
        by, moves = run(rows)
        self.assertIn(by["mid"].action, (HOLD, TOP_UP, TRIM))
        self.assertAlmostEqual(sum(m.proposed for m in moves), 100, places=1)

    def test_deterministic(self):
        a = [m.p_better for m in self.example()[1]]
        b = [m.p_better for m in self.example()[1]]
        self.assertEqual(a, b)

    def test_pct_text(self):
        self.assertEqual(core._pct(0.001), "under 1%")
        self.assertEqual(core._pct(0.999), "over 99%")
        self.assertEqual(core._pct(0.42), "42%")


if __name__ == "__main__":
    unittest.main()
