"""Clock, consent-free automatic gates, intervention and clean recovery."""

import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from stream_model import Models, Conflict
from stream_release import ReleaseStudio, update_policy


class LocalRegistry:
    """Exercise failure paths without network or artifact writes. CI also runs real MLflow."""

    versions = {"A": 1, "B": 2}
    identity = "same"
    exp = "1"
    version = 1

    def __init__(self):
        self.records = []

    def begin(self, plan):
        return plan

    def record(self, r, measures=None, terminal=False):
        self.records.append((r["status"], measures, terminal))

    def alias(self):
        return self.version

    def switch(self, arm):
        self.version = self.versions[arm]
        return self.version


class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.models = Models(False)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "local.db"
        self.reg = LocalRegistry()
        self.s = ReleaseStudio(self.models, self.path, None, self.reg)

    def act(self, op, value=None, stars=None, v="1"):
        return self.s.change(v, self.s.read(v, now=0)["rev"], op, value, stars, now=0)

    def test_early_deployment_rejected_and_stop_cancels_clock(self):
        self.act("start", "win")
        with self.assertRaises(ValueError):
            self.act("promote")
        self.s.tick(13)
        self.assertEqual(self.s.read()["deployment"]["status"], "testing")
        self.s.tick(15)
        self.assertEqual(self.s.read()["deployment"]["share"], 10)
        self.act("stop")
        self.s.tick(22)
        self.assertEqual(self.s.read()["deployment"]["status"], "stopped")
        self.assertEqual(self.reg.alias(), 1)

    def test_restart_and_manual_intervention(self):
        self.act("start", "steady")
        self.s.tick(15)
        self.s.tick(18)
        earlier = self.s.read()
        self.s = ReleaseStudio(self.models, self.path, None, self.reg)
        self.s.tick(21)
        with self.assertRaises(Conflict):
            self.s.change("1", earlier["rev"], "rollback")
        self.assertEqual(self.s.read()["active"], "B")
        self.act("rollback")
        self.s.tick(32)
        self.assertEqual(self.s.read()["deployment"]["status"], "manual")
        self.assertEqual(self.reg.alias(), 1)

    def test_drift_of_alias_stops_before_promotion(self):
        self.act("start", "win")
        self.reg.version = 99
        with self.assertLogs("stream_release", level="ERROR"):
            self.s.tick(15)
        self.assertEqual(self.s.read()["deployment"]["status"], "error")
        self.assertEqual(self.reg.alias(), 1)

    def test_registry_switch_failure_restores_a(self):
        self.act("start", "win")
        self.s.tick(15)
        self.s.tick(18)

        def fault(arm):
            if arm == "B":
                raise RuntimeError("cannot publish")
            self.reg.version = 1
            return 1

        with (
            patch.object(self.reg, "switch", side_effect=fault),
            self.assertLogs("stream_release", level="ERROR"),
        ):
            self.s.tick(21)
        self.assertEqual(self.s.read()["active"], "A")
        self.assertEqual(self.s.read()["deployment"]["status"], "error")

    def test_insufficient_canary_and_invalid_output(self):
        for share, b, fault in [(10, 34, 0), (50, 65, 1), (100, 65, 1)]:
            row = update_policy(
                dict(share=share, wins=0, losses=0),
                dict(n=100, a=30, b=b, invalid=fault),
            )
            self.assertEqual(row["decision"], "rollback")

    def test_recovery_resets_consecutive_loss_counter(self):
        r = dict(share=100, wins=2, losses=0)
        for hits, expected in [
            (22, "warning"),
            (23, "monitor"),
            (22, "warning"),
            (20, "rollback"),
        ]:
            self.assertEqual(
                update_policy(r, dict(n=100, a=30, b=hits, invalid=0))["decision"],
                expected,
            )

    def test_live_choice_auto_release_then_two_measured_misses(self):
        self.act("start", "live")
        for i in range(1, 41):
            v = str(i)
            if i > 3:
                self.act("create", f"Guest {i}")
                for film in range(9001, 9007):
                    self.act("rate", film, 4, v)
            slot = self.act("join", v=v)
            entry = slot["entry"]
            self.assertEqual(self.reg.alias(), 1)
            self.act("pick", entry["ids"][0] if entry["arm"] == "B" else 0, v=v)
        self.assertEqual(self.reg.alias(), 2)
        self.assertEqual(self.s.read()["deployment"]["plan"], "live")
        # Find real A-only suggestions across multiple profile histories. No mock hits.
        num = 0
        for i in range(1, 41):
            v = str(i)
            for _ in range(6):
                current = self.s.read(v)
                a, b = current["lists"].values()
                exclusive = [k for k in a if k not in b]
                k = exclusive[0] if exclusive else a[0]
                if not exclusive:
                    self.act("rate", k, 3, v)
                    continue
                last = self.act("rate", k, 5, v)
                num += 1
                if num == 1:
                    self.act("undo", v=v)
                    self.assertEqual(
                        self.act("rate", k, 5, v)["deployment"]["partial"][0], 1
                    )
                if num == 25:
                    self.assertEqual(last["deployment"]["status"], "warning")
                    self.assertEqual(self.reg.alias(), 2)
                if num == 50:
                    break
            if num == 50:
                break
        self.assertEqual(num, 50)
        self.assertEqual(last["deployment"]["status"], "restored")
        self.assertEqual(self.reg.alias(), 1)
        self.assertEqual(last["deployment"]["windows"][-1]["a"], 25)
