import datetime
import unittest

import loyalty as L


class T(unittest.TestCase):
    def test_passport(self):
        p = L.passport(["S0102", "A5857"])
        self.assertEqual(p["stamps"], ["cleanse", "treat"])
        self.assertFalse(p["complete"])
        self.assertTrue(L.passport(["S0102", "A5861", "S0143"])["complete"])

    def test_collectible_edition_and_once_per_customer(self):
        c = L.Collectibles()
        c.add_series("S1", "Atelier Series I", 2)
        self.assertEqual(c.issue("S1", 1), "Atelier Series I 1/2")
        with self.assertRaises(ValueError):
            c.issue("S1", 1)
        c.issue("S1", 2)
        with self.assertRaises(ValueError):
            c.issue("S1", 3)

    def test_find_your_ritual(self):
        r = L.find_your_ritual("Dark spots", "AM")
        self.assertEqual(r["steps"][0], "radiant-glow-facial-wash")
        self.assertEqual(r["steps"][-1], "peptide-ageless-am-pm-cream")
        self.assertIn("sunscreen", r["note"])

    def test_refill_only_with_consent(self):
        box = []
        d = L.refill_date(datetime.date(2027, 1, 1), 30, "serum")
        self.assertEqual(d, datetime.date(2027, 1, 24))
        self.assertIsNone(L.refill_reminder(box, 1, False, "A5857", d))
        self.assertEqual(L.refill_reminder(box, 1, True, "A5857", d)["send_on"], "2027-01-24")
        self.assertEqual(len(box), 1)


if __name__ == "__main__":
    unittest.main()
