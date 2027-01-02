import threading
import unittest

from tests import _path
import updates


class TestUpdates(unittest.TestCase):
    def test_publish_increments_the_shared_version(self):
        before = updates.current_version()
        updates.publish()
        self.assertEqual(updates.current_version(), before + 1)

    def test_wait_returns_immediately_when_the_version_already_moved(self):
        current = updates.current_version()
        updates.publish()
        self.assertEqual(updates.wait_for_change(current, timeout=0.01), current + 1)

    def test_wait_wakes_when_another_thread_publishes(self):
        current = updates.current_version()
        found = {}

        def waiter():
            found["version"] = updates.wait_for_change(current, timeout=2)

        thread = threading.Thread(target=waiter)
        thread.start()
        updates.publish()
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertGreater(found["version"], current)

    def test_wait_returns_the_same_version_on_timeout(self):
        current = updates.current_version()
        self.assertEqual(updates.wait_for_change(current, timeout=0.05), current)


if __name__ == "__main__":
    unittest.main()
