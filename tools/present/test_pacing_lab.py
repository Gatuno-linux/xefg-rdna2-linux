# SPDX-License-Identifier: GPL-3.0-or-later
import unittest
from pacing_lab import render

BASE=b"""[FrameGen]
FGInput = NvngxFG
FGNvngxReplacement = XeMFG XMX
[XeFG]
OverrideInterpolationCount = auto
[DLSSG]
OverrideInterpolationCount = 1
[Framerate]
FramerateLimit = auto ; output
[fakenvapi]
ForceReflex = auto
LowLatencyOutput = auto
""".replace(b'\n',b'\r\n')


class Lab(unittest.TestCase):
    def test_control(self):
        self.assertEqual(BASE,render(BASE,2))

    def test_three(self):
        self.assertEqual(render(BASE,3,'177'),BASE.replace(b'Count = 1',b'Count = 2')
                         .replace(b'Limit = auto',b'Limit = 177'))

    def test_reflex(self):
        self.assertEqual(render(BASE,2,disable_reflex=True),
                         BASE.replace(b'ForceReflex = auto',b'ForceReflex = 1'))
        with self.assertRaises(ValueError):
            render(BASE,3,'177',disable_reflex=True)

    def test_overlap_2x_aftercapture(self):
        with_overlap = BASE.replace(b'FGNvngxReplacement = XeMFG XMX',
                                    b'FGNvngxReplacement = XeMFG XMX\r\nOverlap = auto')
        out = render(with_overlap, 2, overlap='aftercapture')
        self.assertIn(b'Overlap = aftercapture', out)
        self.assertIn(b'Count = 1', out)
        with self.assertRaises(ValueError):
            render(BASE, 2, overlap='aftercapture')
        with self.assertRaises(ValueError):
            render(with_overlap, 3, overlap='aftercapture')

    def test_three_179_and_limits(self):
        self.assertIn(b'Limit = 179', render(BASE, 3, '179'))
        self.assertIn(b'Count = 2', render(BASE, 3, '179'))
        for bad in ('181', '173', 'auto '):
            with self.assertRaises(ValueError):
                render(BASE, 3, bad)
        with self.assertRaises(ValueError):
            render(BASE, 3, '179', overlap='aftercapture')
        with self.assertRaises(ValueError):
            render(BASE, 2, overlap='bogus')

    def test_invalid(self):
        for data in (BASE+BASE,BASE.replace(b'NvngxFG',b'FSR'),BASE[:130]):
            with self.assertRaises(ValueError):
                render(data,2)
        with self.assertRaises(ValueError):
            render(BASE,2,'177')


if __name__=='__main__':
    unittest.main()
