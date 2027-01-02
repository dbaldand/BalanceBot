import unittest

from tests import _path
from mission import (
    ACTIVE_STATES,
    AWAITING_LOADING,
    AWAITING_UNLOADING,
    CANCELLED,
    COMPLETED,
    DISPATCHED,
    FAILED,
    IN_TRANSIT,
    MOVING_TO_PICKUP,
    PAUSED,
    QUEUED,
    TERMINAL_STATES,
    allowed_targets,
)


class TestMission(unittest.TestCase):
    def test_state_sets_do_not_overlap(self):
        self.assertTrue(ACTIVE_STATES.isdisjoint(TERMINAL_STATES))
        self.assertNotIn(QUEUED, ACTIVE_STATES)
        self.assertNotIn(QUEUED, TERMINAL_STATES)
        self.assertEqual(
            ACTIVE_STATES,
            {
                DISPATCHED,
                MOVING_TO_PICKUP,
                AWAITING_LOADING,
                IN_TRANSIT,
                AWAITING_UNLOADING,
                PAUSED,
            },
        )

    def test_execution_edges(self):
        self.assertEqual(allowed_targets(QUEUED), frozenset({DISPATCHED, CANCELLED}))
        self.assertIn(MOVING_TO_PICKUP, allowed_targets(DISPATCHED))
        self.assertIn(AWAITING_LOADING, allowed_targets(MOVING_TO_PICKUP))
        self.assertIn(IN_TRANSIT, allowed_targets(AWAITING_LOADING))
        self.assertIn(AWAITING_UNLOADING, allowed_targets(IN_TRANSIT))
        self.assertIn(COMPLETED, allowed_targets(AWAITING_UNLOADING))
        self.assertIn(PAUSED, allowed_targets(IN_TRANSIT))
        self.assertIn(FAILED, allowed_targets(AWAITING_UNLOADING))
        self.assertIn(CANCELLED, allowed_targets(DISPATCHED))

    def test_paused_resume_targets(self):
        self.assertEqual(allowed_targets(PAUSED), frozenset({FAILED, CANCELLED}))
        self.assertEqual(
            allowed_targets(PAUSED, IN_TRANSIT),
            frozenset({FAILED, CANCELLED, IN_TRANSIT}),
        )
        self.assertNotIn(PAUSED, allowed_targets(PAUSED, PAUSED))
        self.assertNotIn(QUEUED, allowed_targets(PAUSED, QUEUED))

    def test_terminal_and_unknown_statuses_have_no_targets(self):
        for status in (COMPLETED, FAILED, CANCELLED, "Delayed"):
            self.assertEqual(allowed_targets(status), frozenset())


if __name__ == "__main__":
    unittest.main()
