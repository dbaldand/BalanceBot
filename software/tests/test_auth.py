import unittest
from datetime import datetime, timezone

from tests import _path
from auth import (
    ADMIN_USER_ID,
    ADMINISTRATOR,
    DELIVERY,
    DELIVERY_USER_ID,
    authenticate,
    end_session,
    ensure_auth_schema,
    hash_password,
    start_session,
    user_for_token,
    verify_password,
)
from tests.support import open_database


class TestPasswords(unittest.TestCase):
    def test_hash_round_trip_uses_the_given_salt(self):
        salt = bytes.fromhex("00112233445566778899aabbccddeeff")
        stored = hash_password("delivery", salt)
        self.assertTrue(stored.startswith("pbkdf2_sha256$" + salt.hex() + "$"))
        self.assertTrue(verify_password("delivery", stored))
        self.assertFalse(verify_password("admin", stored))

    def test_verify_rejects_malformed_and_unknown_schemes(self):
        self.assertFalse(verify_password("secret", "not-a-hash"))
        self.assertFalse(verify_password("secret", "sha256$00$00"))


class TestSessions(unittest.TestCase):
    def setUp(self):
        self.connection = open_database(self)

    def test_empty_database_seeds_the_two_default_accounts(self):
        delivery = authenticate(self.connection, " delivery ", "delivery")
        admin = authenticate(self.connection, "admin", "admin")
        self.assertEqual(delivery["id"], DELIVERY_USER_ID)
        self.assertEqual(delivery["role"], DELIVERY)
        self.assertEqual(delivery["name"], "Ada")
        self.assertEqual(admin["id"], ADMIN_USER_ID)
        self.assertEqual(admin["role"], ADMINISTRATOR)
        self.assertNotIn("password_hash", delivery)

    def test_second_connect_does_not_duplicate_users(self):
        ensure_auth_schema(self.connection)
        count = self.connection.execute("SELECT COUNT(*) AS count FROM users").fetchone()["count"]
        self.assertEqual(count, 2)

    def test_unknown_username_or_password_returns_none(self):
        self.assertIsNone(authenticate(self.connection, "admin", "wrong"))
        self.assertIsNone(authenticate(self.connection, "missing", "admin"))
        self.assertIsNone(authenticate(self.connection, None, "admin"))
        self.assertIsNone(authenticate(self.connection, "admin", None))

    def test_session_token_resolves_until_it_is_ended(self):
        user = authenticate(self.connection, "admin", "admin")
        at = datetime(2027, 1, 2, 12, 0, tzinfo=timezone.utc)
        token = start_session(self.connection, user["id"], at)
        found = user_for_token(self.connection, token)
        self.assertEqual(found["username"], "admin")
        end_session(self.connection, token)
        self.assertIsNone(user_for_token(self.connection, token))
        end_session(self.connection, None)
        self.assertIsNone(user_for_token(self.connection, None))
        self.assertIsNone(user_for_token(self.connection, ""))


if __name__ == "__main__":
    unittest.main()
