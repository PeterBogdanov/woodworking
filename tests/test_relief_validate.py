import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from boardcam.relief.validate import validate


class TestValidate(unittest.TestCase):
    def _moves(self, extra=None):
        moves = [
            (0, 0, 9, 50, 0, 9, False),         # rapid (холостой)
            (50, 0, 9, 50, 0, -2, True),        # врезание до -2
            (50, 0, -2, 50, 100, -2, True),     # рез
            (50, 100, -2, 50, 100, 9, False),   # отвод
        ]
        return moves + (extra or [])

    def test_ok(self):
        r = validate(self._moves(), 100, 100, 5, {"dia": 6.0, "stepdown": 1.0})
        self.assertEqual(r["errors"], [])
        self.assertEqual(r["warnings"], [])

    def test_out_of_stock(self):
        r = validate(self._moves([(50, 0, 9, 150, 0, 9, False)]), 100, 100, 5)
        self.assertTrue(any(e["code"] == "relief.out_of_stock" for e in r["errors"]))

    def test_too_deep(self):
        r = validate(self._moves([(50, 0, -2, 50, 50, -6, True)]), 100, 100, 5)
        self.assertTrue(any(e["code"] == "relief.too_deep" for e in r["errors"]))

    def test_stepdown_warn(self):
        r = validate(self._moves(), 100, 100, 5, {"dia": 3.0, "stepdown": 2.0})
        self.assertTrue(any(w["code"] == "relief.stepdown_too_big" for w in r["warnings"]))

    def test_stepdown_ok(self):
        r = validate(self._moves(), 100, 100, 5, {"dia": 6.0, "stepdown": 1.0})
        self.assertEqual(r["warnings"], [])


if __name__ == "__main__":
    unittest.main()
