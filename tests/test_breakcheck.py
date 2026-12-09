import unittest

from cwa.breakcheck import break_check


def cand(name, available=True, accessible=True, w1=None, c=None, w2=None):
    return {
        "id": f"id-{name}",
        "name": name,
        "building": "Block",
        "floor": "Floor",
        "landmark": "Landmark",
        "available": available,
        "accessible": accessible,
        "walk_to_min": w1,
        "collect_min": c,
        "walk_back_min": w2,
    }


class TestBreakCheck(unittest.TestCase):
    def test_normal(self):
        res = break_check(
            "empty",
            8,
            [
                cand("A", True, True, 4, 2, 4),
                cand("B", True, True, 3, 1, 3),
            ],
        )
        self.assertEqual(res["code"], "FITS")
        self.assertEqual(res["best"]["name"], "B")
        self.assertEqual(res["best"]["trip_minutes"], 7.0)

    def test_boundary(self):
        res = break_check("empty", 7, [cand("B", True, True, 3, 1, 3)])
        self.assertEqual(res["code"], "FITS")
        self.assertEqual(res["best"]["name"], "B")
        self.assertEqual(res["best"]["trip_minutes"], 7.0)

    def test_no_action(self):
        res = break_check("empty", 10, [])
        self.assertEqual(res["code"], "NO_VERIFIED_ALTERNATIVE")
        self.assertIsNone(res["best"])

    def test_edge_1(self):
        res = break_check("unknown", 10, [])
        self.assertEqual(res["code"], "UNKNOWN")
        self.assertIsNone(res["best"])

    def test_edge_2(self):
        res = break_check("empty", 6, [cand("B", True, True, 3, 1, 3)])
        self.assertEqual(res["code"], "EXCEEDS")
        self.assertEqual(res["best"]["name"], "B")
        self.assertEqual(res["best"]["trip_minutes"], 7.0)

    def test_round_1(self):
        res = break_check(
            "empty",
            8,
            [
                cand("A", False, True, 1, 2, 1),
                cand("B", True, True, 3, 1, 3),
            ],
        )
        self.assertEqual(res["code"], "FITS")
        self.assertEqual(res["best"]["name"], "B")
        self.assertEqual(res["trace"][0]["reason"], "not_available")

    def test_round_2(self):
        res = break_check("empty", 10, [])
        self.assertEqual(res["code"], "NO_VERIFIED_ALTERNATIVE")

    def test_bucket_present_stops_even_when_candidates_exist(self):
        res = break_check("present", 5, [cand("B", True, True, 1, 1, 1)])
        self.assertEqual(res["code"], "PRESENT")
        self.assertIsNone(res["best"])

    def test_invalid_remaining_rejected(self):
        for bad in (-1, "abc", None, 241):
            with self.assertRaises(ValueError):
                break_check("empty", bad, [])

    def test_unmeasured_time_skipped(self):
        res = break_check(
            "empty",
            10,
            [
                cand("Unmeasured", True, True, 2, None, 2),
                cand("Measured", True, True, 2, 1, 2),
            ],
        )
        self.assertEqual(res["code"], "FITS")
        self.assertEqual(res["best"]["name"], "Measured")
        self.assertEqual(res["trace"][0]["reason"], "time_not_measured")

    def test_tie_goes_to_first_listed(self):
        res = break_check(
            "empty",
            10,
            [
                cand("Alpha", True, True, 2, 1, 2),
                cand("Beta", True, True, 2, 1, 2),
            ],
        )
        self.assertEqual(res["code"], "FITS")
        self.assertEqual(res["best"]["name"], "Alpha")


if __name__ == "__main__":
    unittest.main()
