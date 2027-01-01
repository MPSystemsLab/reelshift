"""Break-it tests: try to push the release rule and the profile store past their edges.

These tests add no behaviour. They pin down what the existing code already does at the
boundaries, so a reviewer can change one threshold and see exactly which test fails.
All data is fictional (the 32-title invented catalog and temporary SQLite rooms).
"""

import tempfile
import unittest
from pathlib import Path

from history_model import MATRIX
from release_model import route, valid
from stream_model import Conflict, Models, Studio


class ReleaseRuleEdges(unittest.TestCase):
    """route(share, wins, losses, delta, invalid) -> (share, wins, losses, action)."""

    # Canary phase (share below 100): B needs a lead of at least 5 points to continue.
    def test_canary_lead_of_exactly_five_points_expands(self):
        self.assertEqual(route(10, 0, 0, 5.0, False), (50, 1, 0, "expand"))

    def test_canary_lead_just_under_five_points_rolls_back(self):
        self.assertEqual(route(10, 0, 0, 4.999, False)[3], "rollback")

    def test_second_canary_win_promotes_to_full_traffic(self):
        self.assertEqual(route(50, 1, 0, 5.0, False), (100, 2, 0, "promote"))

    def test_canary_tie_rolls_back_rather_than_guessing(self):
        self.assertEqual(route(10, 0, 0, 0.0, False)[3], "rollback")

    # Full traffic: two consecutive windows where B trails by 8+ points restore A.
    def test_deficit_of_exactly_eight_points_counts_as_a_loss(self):
        self.assertEqual(route(100, 2, 0, -8.0, False), (100, 2, 1, "warning"))

    def test_deficit_just_under_eight_points_is_not_a_loss(self):
        self.assertEqual(route(100, 2, 0, -7.999, False), (100, 2, 0, "monitor"))

    def test_one_bad_window_warns_but_does_not_roll_back(self):
        self.assertEqual(route(100, 2, 0, -22.6, False)[3], "warning")

    def test_two_consecutive_bad_windows_roll_back(self):
        share, wins, losses, action = route(100, 2, 0, -22.6, False)
        self.assertEqual(route(share, wins, losses, -17.8, False), (0, 0, 0, "rollback"))

    def test_a_healthy_window_between_two_losses_resets_the_counter(self):
        state = route(100, 2, 0, -20.0, False)
        state = route(*state[:3], 1.0, False)
        self.assertEqual(state, (100, 2, 0, "monitor"))
        self.assertEqual(route(*state[:3], -20.0, False)[3], "warning")

    def test_invalid_lists_roll_back_immediately_at_any_share(self):
        for share in (10, 50, 100):
            self.assertEqual(route(share, 2, 0, 50.0, True), (0, 0, 0, "rollback"))

    def test_huge_lead_at_full_traffic_only_monitors(self):
        self.assertEqual(route(100, 2, 1, 99.0, False), (100, 2, 0, "monitor"))


class ListGuardrail(unittest.TestCase):
    def test_accepts_six_distinct_titles_without_the_seed(self):
        self.assertTrue(valid(1, [2, 3, 4, 5, 6, 7]))

    def test_rejects_duplicates(self):
        self.assertFalse(valid(1, [2, 2, 4, 5, 6, 7]))

    def test_rejects_short_and_long_lists(self):
        self.assertFalse(valid(1, [2, 3, 4, 5, 6]))
        self.assertFalse(valid(1, [2, 3, 4, 5, 6, 7, 8]))

    def test_rejects_recommending_the_title_just_rated(self):
        self.assertFalse(valid(1, [1, 3, 4, 5, 6, 7]))

    def test_rejects_empty_list(self):
        self.assertFalse(valid(1, []))


class HostileProfileInput(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.models = Models(False)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.room = Studio(self.models, Path(tmp.name) / "lab.db")

    def send(self, op, value=None, stars=None, v="1"):
        return self.room.change(v, self.room.read(v, 0)["rev"], op, value, stars, 0)

    def assertRejected(self, op, value=None, stars=None, v="1"):
        before = self.room.read(v, 0)
        with self.assertRaises(ValueError):
            self.send(op, value, stars, v)
        after = self.room.read(v, 0)
        self.assertEqual(before["rev"], after["rev"], "a rejected command must not save")
        self.assertEqual(before["history"], after["history"])

    def test_star_values_outside_one_to_five_are_rejected(self):
        for stars in (0, 6, -1, 100):
            self.assertRejected("rate", MATRIX, stars)

    def test_non_integer_stars_are_rejected(self):
        for stars in (3.5, "5", None, True):
            self.assertRejected("rate", MATRIX, stars)

    def test_unknown_or_malformed_film_ids_are_rejected(self):
        for film in (-1, 10**9, "1", None, 1.0):
            self.assertRejected("rate", film, 5)

    def test_saving_the_same_rating_twice_is_rejected(self):
        self.send("rate", MATRIX, 5)
        self.assertRejected("rate", MATRIX, 5)

    def test_undo_with_nothing_to_undo_is_rejected(self):
        fresh = self.send("create", "Empty Test")["viewer"]
        self.assertRejected("undo", v=fresh)

    def test_unknown_operation_is_rejected(self):
        self.assertRejected("drop_tables")

    def test_unknown_profile_is_rejected(self):
        with self.assertRaises(ValueError):
            self.room.read("999", 0)

    def test_display_names_must_be_short_printable_and_unique(self):
        for name in ("", "   ", "x" * 21, "bad\nname", 7, None):
            self.assertRejected("create", name)
        self.send("create", "Rowan")
        self.assertRejected("create", "rowan")

    def test_profile_limit_is_enforced(self):
        count = len(self.room.read("1", 0)["profiles"])
        for i in range(120 - count):
            self.send("create", f"Viewer {i}")
        self.assertRejected("create", "One Too Many")

    def test_stale_revision_is_refused_and_nothing_is_saved(self):
        rev = self.room.read("1", 0)["rev"]
        self.send("rate", MATRIX, 5)
        with self.assertRaises(Conflict):
            self.room.change("1", rev, "rate", MATRIX, 1, 0)
        saved = dict(self.room.read("1", 0)["history"])
        self.assertEqual(saved[MATRIX], 5, "the stale one-star write must not land")

    def test_release_actions_are_refused_when_unavailable(self):
        for op in ("promote", "stop", "rollback"):
            self.assertRejected(op)


if __name__ == "__main__":
    unittest.main()
