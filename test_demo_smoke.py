"""Smoke tests for the demo report: the thing the README tells people to run.

Run with: python3 -m unittest -v
"""

from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout

import demo
import sample_data

SECTIONS = (
    "Distance (odometer audit)",
    "Rejected readings",
    "Fuel",
    "Fuel intervals outside the plausible band",
    "Running cost per kilometre",
    "Maintenance due",
    "Permits and insurance",
)


class DemoSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            demo.main()
        cls.output = buffer.getvalue()

    def test_every_section_is_printed(self):
        for section in SECTIONS:
            self.assertIn(section, self.output)

    def test_every_vehicle_appears(self):
        for vehicle in sample_data.VEHICLES:
            self.assertIn(vehicle, self.output)

    def test_the_planted_typo_stays_visible(self):
        # The README promises this contrast, so the demo has to keep showing it.
        self.assertIn("317,523", self.output)
        self.assertIn("17,523", self.output)


if __name__ == "__main__":
    unittest.main()
