"""These tests use a fictional corpus and temporary rooms, including a complete 40-profile trial."""

import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from history_model import MATRIX
from stream_model import Conflict, Models, Studio, result, LIVE_N


class StreamTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.models = Models(False)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "lab.db"
        self.room = Studio(self.models, self.path)

    def send(self, op, value=None, stars=None, v="1", now=0):
        return self.room.change(v, self.room.read(v, now)["rev"], op, value, stars, now)

    def test_what_if_keeps_the_candidate_set_and_changes_only_stars(self):
        s = self.send("rate", MATRIX, 5)
        neutral = self.send("rate", MATRIX, 3)
        for arm in "AB":
            for i, key in enumerate(s["lists"][arm]):
                rank = s["probes"][arm][i][-1]
                if rank <= 6:
                    self.assertEqual(key, neutral["lists"][arm][rank - 1])
                else:
                    self.assertNotIn(key, neutral["lists"][arm])
                self.assertEqual(neutral["probes"][arm][i][-1], i + 1)

    def test_isolation_rerank_persistence_and_undo(self):
        before = self.room.read()
        other = self.room.read("2")
        after = self.send("rate", MATRIX, 5)
        self.assertNotEqual(before["lists"]["A"], after["lists"]["A"])
        self.assertEqual(after["previous"]["ids"], before["lists"]["A"])
        self.assertGreater(after["mix"]["Sci-Fi"], 0)
        self.assertEqual(Studio(self.models, self.path).read()["lists"], after["lists"])
        self.assertEqual(other["lists"], self.room.read("2")["lists"])
        changed = self.send("rate", MATRIX, 1)
        self.assertEqual(len(changed["history"]), 7)
        for ids in changed["lists"].values():
            self.assertTrue(set(ids).isdisjoint(dict(changed["history"])))
        self.assertEqual(self.send("undo")["lists"], after["lists"])
        self.assertEqual(self.send("undo")["lists"], before["lists"])

    def test_stale_or_invalid_commands_do_not_record_events(self):
        for value, stars in (
            (MATRIX, 6),
            (False, 5),
            (MATRIX, 0),
            (MATRIX, True),
            (99, 4),
        ):
            with self.assertRaises(ValueError):
                self.send("rate", value, stars)
        self.send("create", "Sky")
        with self.assertRaises(ValueError):
            self.send("create", " sky ")
        with self.assertRaises(Conflict):
            self.room.change("1", 0, "rate", MATRIX, 5)
        with self.room.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0], 1)

    def test_simultaneous_edits_cannot_overwrite_one_another(self):
        def save(n):
            try:
                return self.room.change("1", 0, "rate", MATRIX, n)["rev"]
            except Conflict:
                return 0

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(save, [1, 5])), [0, 1])

    def test_cold_start_and_empty_catalog(self):
        v = self.send("create", "Sky")["viewer"]
        self.send("start", "live")
        with self.assertRaises(ValueError):
            self.send("join", v=v)
        for i, key in enumerate(self.models.films, 1):
            s = self.send("rate", key, 4, v)
            self.assertEqual(s["eligible"], 6 <= i <= 26)
            if i < 6:
                self.assertEqual(s["lists"]["A"], s["lists"]["B"])
        self.assertEqual(s["lists"], {"A": [], "B": []})

    def test_frozen_exposure_one_outcome_per_viewer(self):
        self.send("start", "live")
        s = self.send("join")
        self.assertEqual(s["entry"]["ids"], s["lists"][s["arm"]])
        self.assertTrue(self.room.read()["locked"])
        for op, val in (
            ("pick", 9008),
            ("join", None),
            ("rate", MATRIX),
            ("promote", None),
        ):
            with self.assertRaises(ValueError):
                self.send(op, val, 5)
        self.assertFalse(self.send("pick", 0)["locked"])
        with self.assertRaises(ValueError):
            self.send("pick", s["entry"]["ids"][0])
        self.assertEqual(self.send("rate", MATRIX, 3)["arm"], s["arm"])
        self.assertEqual(self.send("stop")["arm"], "A")

    def test_fixed_horizon_full_live_flow_and_rollback(self):
        self.send("start", "live")
        for i in range(1, LIVE_N + 1):
            v = str(i)
            if i > 3:
                self.send("create", "Viewer " + v)
                for m in range(9001, 9007):
                    self.send("rate", m, 5, v)
            s = self.send("join", v=v)
            self.assertEqual(s["trial"]["decision"], "collect")
            pick = s["entry"]["ids"][0] if s["arm"] == "B" else 0
            s = self.send("pick", pick, v=v)
        self.assertEqual(s["trial"]["points"][-1], [20, 20, 0, 20])
        self.assertEqual(self.send("promote")["arm"], "B")
        self.assertEqual(self.room.read("2")["arm"], "B")
        self.assertEqual(self.send("rollback")["arm"], "A")

    def test_simulation_cannot_contaminate_live_counts(self):
        self.send("start", "win")
        with self.assertRaises(ValueError):
            self.send("promote", now=8)
        with self.assertRaises(ValueError):
            self.send("join")
        s = self.send("promote", now=16)
        self.assertEqual(s["active"], "B")
        self.assertGreater(s["trial"]["changed"], 0)
        with self.assertRaises(ValueError):
            self.send("start", "live")
        self.send("rollback", now=17)
        for scenario in ("tie", "loss"):
            self.send("start", scenario)
            self.assertEqual(self.room.read(now=16)["trial"]["decision"], "keep")
            with self.assertRaises(ValueError):
                self.send("promote", now=16)
            self.send("stop", now=16)
        self.assertEqual(self.send("start", "live")["trial"]["points"], [])

    def test_gate_rejects_invalid_uncertain_and_trivial_lifts(self):
        self.assertEqual(result([[20, 20, 9, 11]], 40)["decision"], "keep")
        self.assertEqual(result([[20, 20, 0, 20]], 40, 1)["decision"], "keep")
        self.assertEqual(
            result([[100000, 100000, 30000, 32000]], 200000)["decision"], "keep"
        )
        self.assertEqual(result([[20, 20, 20, 20]], 40)["decision"], "keep")
