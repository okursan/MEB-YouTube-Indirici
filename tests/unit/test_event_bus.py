"""Thread-safe EventBus birim testleri."""

from __future__ import annotations

import threading
import unittest

from meb_ytd.ui.event_bus import EventBus


class TestEventBus(unittest.TestCase):
    def test_concurrent_publish_and_drain(self) -> None:
        bus = EventBus()

        def _producer(worker_id: int) -> None:
            for i in range(25):
                bus.publish("log", f"w{worker_id}-{i}")

        threads = [threading.Thread(target=_producer, args=(n,)) for n in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        events = bus.drain(max_items=200)
        self.assertEqual(len(events), 100)
        self.assertEqual(bus.drain(), [])


if __name__ == "__main__":
    unittest.main()
