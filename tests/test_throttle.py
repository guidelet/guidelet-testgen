from __future__ import annotations

import time
import unittest

from testgen.throttle import EndpointRequestGate


class EndpointRequestGateTests(unittest.TestCase):
    def test_successful_request_leaves_post_completion_quiet_period(self) -> None:
        gate = EndpointRequestGate()
        lease = gate.acquire("http://ollama.test")
        gate.complete(lease, 0.05)

        started = time.monotonic()
        lease = gate.acquire("http://ollama.test")
        elapsed = time.monotonic() - started
        gate.complete(lease, 0)

        self.assertGreaterEqual(elapsed, 0.04)
        self.assertLess(elapsed, 0.5)

    def test_timeout_allows_preferred_endpoint_again_after_cooldown(self) -> None:
        gate = EndpointRequestGate()
        stale_lease = gate.acquire("http://ollama.test")
        gate.penalize(stale_lease, 0.02)

        with self.assertRaisesRegex(RuntimeError, "cooling down"):
            gate.acquire("http://ollama.test")
        time.sleep(0.03)
        current_lease = gate.acquire("http://ollama.test")

        # A late completion from the abandoned request must not release the
        # current request.
        gate.complete(stale_lease, 0)
        with self.assertRaisesRegex(RuntimeError, "in-flight"):
            gate.acquire("http://ollama.test")
        gate.complete(current_lease, 0)


if __name__ == "__main__":
    unittest.main()


class EndpointRequestGateCapacityTests(unittest.TestCase):
    def test_capacity_allows_concurrent_leases_and_waits_when_full(self) -> None:
        import threading

        gate = EndpointRequestGate(capacity=2)
        first = gate.acquire("http://ollama.test")
        second = gate.acquire("http://ollama.test")
        acquired = []
        waiter = threading.Thread(
            target=lambda: acquired.append(gate.acquire("http://ollama.test")))
        waiter.start()
        time.sleep(0.1)
        self.assertEqual(acquired, [])  # third waits for a free slot
        gate.complete(first, 0)
        waiter.join(timeout=1)
        self.assertEqual(len(acquired), 1)
        gate.complete(second, 0)
        gate.complete(acquired[0], 0)

    def test_default_capacity_still_refuses_second_request(self) -> None:
        gate = EndpointRequestGate()
        lease = gate.acquire("http://ollama.test")
        with self.assertRaisesRegex(RuntimeError, "in-flight"):
            gate.acquire("http://ollama.test")
        gate.complete(lease, 0)
