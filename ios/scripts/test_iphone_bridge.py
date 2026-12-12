"""Regulile punții: python3 -m unittest discover -s ios/scripts"""

import importlib.util
import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location("iphone_bridge", HERE / "iphone-bridge.py")
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)

MAP = json.loads((HERE.parents[1] / "map/demo-map.geojson").read_text())
ZONES = bridge.Zones(
    {"features": [f for f in MAP["features"] if f["properties"]["kind"] in ("perimeter", "zone")]}
)
START = datetime(2025, 7, 12, 18, tzinfo=timezone.utc)


def center(zone_id):
    ring = next(ring for name, _, ring in ZONES.zones if name == zone_id)
    corners = ring[:-1]
    return sum(y for _, y in corners) / len(corners), sum(x for x, _ in corners) / len(corners)


BAR, ARENA, AWAY = center("beraria"), center("arena"), (43.9, 28.5)


class TrackerTest(unittest.TestCase):
    def setUp(self):
        self.tracker = bridge.Tracker("3f2b8f2e-6c1d-4e0a-9b57-2f8f0f6f5c10", ZONES)

    def observe(self, place, seconds, wall=None):
        events = self.tracker.observe(*place, START + timedelta(seconds=seconds), wall if wall is not None else seconds)
        return [(e["type"], e.get("zone_id"), e["occurred_at"][11:19]) for e in events]

    def test_zones(self):
        self.assertEqual(ZONES.at(*BAR), {"perimetru", "beraria"})
        self.assertEqual(ZONES.at(*AWAY), set())
        self.assertEqual(ZONES.name(ZONES.at(*ARENA)), "Nibiru Arena")

    def test_entry_waits_two_minutes_and_keeps_the_first_moment(self):
        self.assertEqual(self.observe(BAR, 0), [])
        self.assertEqual(self.observe(BAR, 119), [])
        self.assertEqual(
            self.observe(BAR, 120),
            [
                ("zone_enter", "perimetru", "18:00:00"),
                ("zone_enter", "beraria", "18:00:00"),
                ("location", None, "18:02:00"),
            ],
        )

    def test_moving_between_zones(self):
        self.observe(BAR, 0)
        self.observe(BAR, 120)
        # Punctul pleacă pe loc, ca harta să se miște; ieșirea, la al doilea punct din afară.
        self.assertEqual(self.observe(ARENA, 300), [("location", None, "18:05:00")])
        self.assertEqual(self.observe(ARENA, 310), [("zone_exit", "beraria", "18:05:00")])
        self.assertEqual(
            self.observe(ARENA, 420),
            [("zone_enter", "arena", "18:05:00"), ("location", None, "18:07:00")],
        )

    def test_leaving_the_venue_closes_the_zone_first(self):
        self.observe(BAR, 0)
        self.observe(BAR, 120)
        self.assertEqual(self.observe(AWAY, 200), [])
        self.assertEqual(
            self.observe(AWAY, 210),
            [("zone_exit", "beraria", "18:03:20"), ("zone_exit", "perimetru", "18:03:20")],
        )
        self.assertEqual(self.observe(AWAY, 900), [])

    def test_one_point_outside_is_not_an_exit(self):
        self.observe(BAR, 0)
        self.observe(BAR, 120)
        self.observe(AWAY, 130)
        self.assertEqual([kind for kind, *_ in self.observe(BAR, 140)], [])
        self.assertEqual(self.observe(AWAY, 150), [])

    def test_points_are_rare_on_both_clocks(self):
        self.observe(BAR, 0)
        self.observe(BAR, 120, wall=10)
        self.assertEqual(self.observe(BAR, 170, wall=20), [])  # sub un minut al serii
        self.assertEqual(self.observe(BAR, 190, wall=11), [])  # sub 2 secunde reale
        self.assertEqual(self.observe(BAR, 200, wall=12.5), [("location", None, "18:03:20")])

    def test_restarted_evening_starts_over(self):
        self.observe(BAR, 1000)
        self.observe(BAR, 1120)
        self.assertEqual(self.observe(BAR, 0), [])
        self.assertEqual(len(self.observe(BAR, 120)), 3)


if __name__ == "__main__":
    unittest.main()
