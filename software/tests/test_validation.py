import unittest
import uuid
from datetime import datetime, timedelta, timezone

from tests import _path
from validation import MAX_LIQUID_LENGTH, MAX_QUANTITY_ML, canonical_requester_id, validate_delivery

STATIONS = [
    {"id": "recorded:Office 1", "name": "Office 1"},
    {"id": "recorded:Office 2", "name": "Office 2"},
]
NOW = datetime(2027, 1, 2, 12, 0, tzinfo=timezone.utc)


def body(**overrides):
    payload = {
        "pickupId": "recorded:Office 1",
        "destinationId": "recorded:Office 2",
        "liquid": "  Ethanol  ",
        "quantityMl": 250,
        "priority": "High",
        "deadline": (NOW + timedelta(hours=2)).isoformat(),
    }
    payload.update(overrides)
    return payload


class TestValidateDelivery(unittest.TestCase):
    def test_accepts_a_complete_request_and_strips_the_liquid(self):
        accepted, errors = validate_delivery(body(quantityMl="250"), STATIONS, NOW)
        self.assertEqual(errors, {})
        self.assertEqual(accepted["liquid"], "Ethanol")
        self.assertEqual(accepted["quantityMl"], 250)
        self.assertEqual(accepted["pickupName"], "Office 1")
        self.assertEqual(accepted["destinationName"], "Office 2")
        self.assertEqual(accepted["priority"], "High")

    def test_rejects_a_non_object_body(self):
        accepted, errors = validate_delivery(["nope"], STATIONS, NOW)
        self.assertIsNone(accepted)
        self.assertIn("pickupId", errors)

    def test_rejects_unknown_or_identical_offices(self):
        missing, errors = validate_delivery(body(pickupId="missing", destinationId=3), STATIONS, NOW)
        self.assertIsNone(missing)
        self.assertIn("recorded office", errors["pickupId"])
        self.assertIn("recorded office", errors["destinationId"])

        same, same_errors = validate_delivery(
            body(destinationId="recorded:Office 1"), STATIONS, NOW
        )
        self.assertIsNone(same)
        self.assertIn("different offices", same_errors["destinationId"])

    def test_rejects_blank_or_oversized_liquid_names(self):
        blank, errors = validate_delivery(body(liquid="   "), STATIONS, NOW)
        self.assertIn("liquid name", errors["liquid"])
        long_name, long_errors = validate_delivery(body(liquid="x" * (MAX_LIQUID_LENGTH + 1)), STATIONS, NOW)
        self.assertIn(str(MAX_LIQUID_LENGTH), long_errors["liquid"])
        self.assertIsNone(blank)

    def test_rejects_quantities_outside_a_whole_number_of_millilitres(self):
        for quantity in (True, False, 0, MAX_QUANTITY_ML + 1, "12ml", "  ", 1.5, None):
            accepted, errors = validate_delivery(body(quantityMl=quantity), STATIONS, NOW)
            self.assertIsNone(accepted, quantity)
            self.assertIn(str(MAX_QUANTITY_ML), errors["quantity"])

    def test_rejects_an_unknown_priority(self):
        accepted, errors = validate_delivery(body(priority="Critical"), STATIONS, NOW)
        self.assertIsNone(accepted)
        self.assertEqual(errors["priority"], "Choose a priority.")

    def test_rejects_missing_invalid_and_past_deadlines(self):
        for deadline in ("", "tomorrow", None):
            accepted, errors = validate_delivery(body(deadline=deadline), STATIONS, NOW)
            self.assertEqual(errors["deadline"], "Choose a delivery deadline.")
            self.assertIsNone(accepted)
        past, past_errors = validate_delivery(
            body(deadline=(NOW - timedelta(minutes=1)).isoformat()), STATIONS, NOW
        )
        self.assertEqual(past_errors["deadline"], "Choose a deadline in the future.")
        self.assertIsNone(past)

    def test_compares_a_naive_deadline_with_an_aware_clock(self):
        later = (NOW + timedelta(hours=1)).replace(tzinfo=None).isoformat()
        accepted, errors = validate_delivery(body(deadline=later), STATIONS, NOW)
        self.assertEqual(errors, {})
        self.assertEqual(accepted["deadline"], later)

    def test_collects_every_field_error(self):
        accepted, errors = validate_delivery({}, STATIONS, NOW)
        self.assertIsNone(accepted)
        self.assertEqual(
            set(errors),
            {"pickupId", "destinationId", "liquid", "quantity", "priority", "deadline"},
        )


class TestRequesterId(unittest.TestCase):
    def test_canonicalizes_a_uuid_and_rejects_anything_else(self):
        value = uuid.uuid4()
        self.assertEqual(canonical_requester_id(str(value)), str(value))
        self.assertIsNone(canonical_requester_id("not-a-uuid"))
        self.assertIsNone(canonical_requester_id(None))
        self.assertEqual(canonical_requester_id(str(value).upper()), str(value))


if __name__ == "__main__":
    unittest.main()
