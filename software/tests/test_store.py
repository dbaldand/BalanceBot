import unittest

from tests import _path
from mission import (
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
)
from store import (
    ALREADY_DISPATCHED,
    FAILURE_REASON_REQUIRED,
    FAILURE_REASON_TOO_LONG,
    ILLEGAL_TRANSITION,
    MAX_REASON_LENGTH,
    MISSION_ALREADY_ACTIVE,
    PICKUP_ALREADY_CONFIRMED,
    QUEUED_CANCEL_ONLY,
    RESTART_PAUSE_REASON,
    RESTART_RESUME_REASON,
    active_request_ids,
    cancel_delivery,
    confirm_delivery,
    confirm_pickup,
    dispatch_delivery,
    fail_delivery,
    insert_delivery,
    list_deliveries,
    pause_delivery,
    recover_interrupted_missions,
    resume_delivery,
    transition_delivery,
)
from tests.support import NOW, delivery, open_database


def advance(connection, delivery_id, target):
    record, status, message = transition_delivery(
        connection, delivery_id, "user-1", target, NOW, enforce_owner=False
    )
    if status != 200:
        raise AssertionError((status, message))
    return record
def find_transition(record, from_status, to_status):
    return next(
        transition
        for transition in record["transitions"]
        if transition["from"] == from_status
        and transition["to"] == to_status
    )

class TestDeliveries(unittest.TestCase):
    def setUp(self):
        self.connection = open_database(self)

    def test_insert_lists_newest_first_and_marks_ownership(self):
        first = insert_delivery(self.connection, delivery(), NOW)
        second = insert_delivery(
            self.connection,
            delivery(requesterId="user-2", requesterName="Bea"),
            NOW.replace(minute=5),
        )
        self.assertEqual(first["status"], QUEUED)
        self.assertEqual(first["transitions"][0]["from"], None)
        self.assertEqual(first["transitions"][0]["to"], QUEUED)
        listed = list_deliveries(self.connection, "user-1")
        self.assertEqual([item["id"] for item in listed], [second["id"], first["id"]])
        self.assertTrue(listed[1]["mine"])
        self.assertFalse(listed[0]["mine"])

    def test_owner_can_cancel_only_a_queued_request(self):
        record = insert_delivery(self.connection, delivery(), NOW)
        missing, status, _ = cancel_delivery(self.connection, "missing", "user-1", NOW)
        self.assertEqual((missing, status), (None, 404))
        foreign, status, message = cancel_delivery(self.connection, record["id"], "user-2", NOW)
        self.assertEqual((foreign, status, message), (None, 403, None))
        cancelled, status, message = cancel_delivery(self.connection, record["id"], "user-1", NOW)
        self.assertEqual(status, 200)
        self.assertIsNone(message)
        self.assertEqual(cancelled["status"], CANCELLED)
        again, status, message = cancel_delivery(self.connection, record["id"], "user-1", NOW)
        self.assertEqual(status, 409)
        self.assertEqual(message, QUEUED_CANCEL_ONLY)

    def test_dispatch_pause_resume_and_a_second_active_mission(self):
        first = insert_delivery(self.connection, delivery(), NOW)
        second = insert_delivery(self.connection, delivery(requesterId="user-2"), NOW)
        dispatched, status, _ = dispatch_delivery(self.connection, first["id"], "admin", NOW)
        self.assertEqual(status, 200)
        self.assertEqual(dispatched["status"], DISPATCHED)
        self.assertEqual(active_request_ids(self.connection), [first["id"]])

        paused, status, _ = pause_delivery(self.connection, first["id"], "admin", NOW, "  door blocked  ")
        self.assertEqual(status, 200)
        self.assertEqual(paused["status"], PAUSED)
        self.assertEqual(paused["resumesTo"], DISPATCHED)
        pause_transition = find_transition(paused, DISPATCHED, PAUSED)
        self.assertEqual(pause_transition["reason"], "door blocked")

        blank, status, message = pause_delivery(self.connection, first["id"], "admin", NOW, "   ")
        self.assertEqual((blank, status, message), (None, 409, ILLEGAL_TRANSITION))
        long_reason = "x" * (MAX_REASON_LENGTH + 1)
        rejected, status, message = pause_delivery(self.connection, first["id"], "admin", NOW, long_reason)
        self.assertEqual(status, 422)
        self.assertIn("200", message)

        resumed, status, _ = resume_delivery(self.connection, first["id"], "admin", NOW)
        self.assertEqual(resumed["status"], DISPATCHED)
        blocked, status, message = dispatch_delivery(self.connection, second["id"], "admin", NOW)
        self.assertEqual((blocked, status, message), (None, 409, MISSION_ALREADY_ACTIVE))
        again, status, message = dispatch_delivery(self.connection, first["id"], "admin", NOW)
        self.assertEqual(message, ALREADY_DISPATCHED)
        self.assertEqual(again, None)

    def test_pickup_and_delivery_confirmation_follow_the_mission(self):
        record = insert_delivery(self.connection, delivery(), NOW)
        early, status, message = confirm_pickup(self.connection, record["id"], "user-1", NOW)
        self.assertEqual(status, 409)
        self.assertEqual(message, ILLEGAL_TRANSITION)

        advance(self.connection, record["id"], DISPATCHED)
        advance(self.connection, record["id"], MOVING_TO_PICKUP)
        advance(self.connection, record["id"], AWAITING_LOADING)
        loaded, status, _ = confirm_pickup(self.connection, record["id"], "user-1", NOW)
        self.assertEqual(loaded["status"], IN_TRANSIT)
        repeat, status, message = confirm_pickup(self.connection, record["id"], "user-1", NOW)
        self.assertEqual(message, PICKUP_ALREADY_CONFIRMED)
        self.assertEqual(repeat, None)

        advance(self.connection, record["id"], AWAITING_UNLOADING)
        done, status, _ = confirm_delivery(self.connection, record["id"], "user-1", NOW)
        self.assertEqual(done["status"], COMPLETED)
        self.assertEqual(active_request_ids(self.connection), [])

    def test_failure_requires_a_short_reason(self):
        record = insert_delivery(self.connection, delivery(), NOW)
        dispatch_delivery(self.connection, record["id"], "admin", NOW)
        missing, status, message = fail_delivery(self.connection, record["id"], "admin", NOW, "  ")
        self.assertEqual((missing, status, message), (None, 422, FAILURE_REASON_REQUIRED))
        too_long, status, message = fail_delivery(
            self.connection, record["id"], "admin", NOW, "y" * (MAX_REASON_LENGTH + 1)
        )
        self.assertEqual((too_long, status, message), (None, 422, FAILURE_REASON_TOO_LONG))
        failed, status, _ = fail_delivery(self.connection, record["id"], "admin", NOW, "blocked")
        self.assertEqual(failed["status"], FAILED)
        self.assertEqual(status, 200)

    def test_restart_pauses_an_interrupted_mission_until_resume_is_confirmed(self):
        record = insert_delivery(self.connection, delivery(), NOW)
        advance(self.connection, record["id"], DISPATCHED)
        advance(self.connection, record["id"], MOVING_TO_PICKUP)
        recovered = recover_interrupted_missions(self.connection, NOW)
        self.assertEqual(recovered, [record["id"]])
        saved = list_deliveries(self.connection, "user-1")[0]
        self.assertEqual(saved["status"], PAUSED)
        self.assertTrue(saved["resumeConfirmationRequired"])
        self.assertEqual(saved["resumesTo"], MOVING_TO_PICKUP)
        restart_transition = find_transition(saved, MOVING_TO_PICKUP, PAUSED)
        self.assertEqual(restart_transition["reason"], RESTART_PAUSE_REASON)
        resumed, status, _ = resume_delivery(self.connection, record["id"], "admin", NOW)
        self.assertEqual(status, 200)
        self.assertEqual(resumed["status"], MOVING_TO_PICKUP)
        self.assertFalse(resumed["resumeConfirmationRequired"])
        resume_transition = find_transition(resumed, PAUSED, MOVING_TO_PICKUP)
        self.assertEqual(resume_transition["reason"], RESTART_RESUME_REASON)
        recovered_again = recover_interrupted_missions(self.connection, NOW)
        self.assertEqual(recovered_again, [record["id"]])

        saved_again = list_deliveries(self.connection, "user-1")[0]
        self.assertEqual(saved_again["status"], PAUSED)
        self.assertTrue(saved_again["resumeConfirmationRequired"])

    def test_resume_of_a_queued_request_is_rejected(self):
        record = insert_delivery(self.connection, delivery(), NOW)
        saved, status, message = resume_delivery(self.connection, record["id"], "admin", NOW)
        self.assertEqual((saved, status, message), (None, 409, ILLEGAL_TRANSITION))


if __name__ == "__main__":
    unittest.main()
