# SPDX-License-Identifier: GPL-3.0-or-later
import unittest
from memory import overlaps


class Ranges(unittest.TestCase):
    def test_ranges(self):
        for a,b,expected in [
                ((1,0,16),(1,16,1),False),
                ((1,0,16),(1,15,1),True),
                ((1,0,16),(2,0,16),False),
                ((1,0,16),(1,8,2),True),
                ((1,0,16),(1,8,0),False)]:
            self.assertEqual(overlaps(a,b),expected)
            self.assertEqual(overlaps(b,a),expected)


if __name__=='__main__':
    unittest.main()
