import os, tempfile, time, unittest
from helpers import CFG
from voiceaudit.generator import generate
from voiceaudit.pipeline import audit_file


class TestBudget(unittest.TestCase):
    def test_throughput_floor(self):
        d = tempfile.mkdtemp(); c = os.path.join(d, "c"); l = os.path.join(d, "l")
        generate(c, l, 5000, seed=3)
        t = time.perf_counter(); audit_file(c, CFG, workers=1); dt = time.perf_counter() - t
        self.assertLess(dt, 15.0, "5k calls must audit in <15s on one core (>=333 calls/s floor)")


if __name__ == "__main__":
    unittest.main()
