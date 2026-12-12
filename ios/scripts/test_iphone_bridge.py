"""Regulile punții: python3 -m unittest discover -s ios/scripts"""

import contextlib
import importlib.util
import io
import json
import unittest
import unittest.mock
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


class FakeApi:
    """Ce ține serverul minte despre o marionetă."""

    def __init__(self):
        self.puppet = None
        self.target = {}
        # Nil pe un server care nu trimite încă `notify_sequence`.
        self.notify = None

    def call(self, method, path, body=None):
        if path.endswith("/zones"):
            return {"features": [f for f in MAP["features"] if f["properties"]["kind"] in ("perimeter", "zone")]}
        if path.endswith("/preferences"):
            return {"favorite_artist_ids": ["nav"]}
        if path == "/v1/simulation/devices":
            self.puppet = body["devices"][0]
            return {"devices": 1}
        if path == "/v1/simulation/puppets":
            if not self.puppet:
                return {"puppets": []}
            pressed = {} if self.notify is None else {"notify_sequence": self.notify}
            return {"puppets": [{"device_id": self.puppet["device_id"], "sequence": 0, **self.target, **pressed}]}
        raise AssertionError(path)

    def move(self, place, sequence):
        self.target = {"target": {"lat": place[0], "lon": place[1]}, "sequence": sequence}


class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.api = FakeApi()
        self.phone = unittest.mock.Mock()
        self.bridge = bridge.Bridge(self.api, self.phone, "3f2b8f2e-6c1d-4e0a-9b57-2f8f0f6f5c10", "iPhone 1", True)
        self.bridge.tracker = bridge.Tracker(self.bridge.device_id, self.bridge.zones)

    def follow(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.bridge.follow()

    def test_registers_keeping_the_favorites_and_moves_once(self):
        self.follow()
        self.assertEqual(self.api.puppet["favorite_artist_ids"], ["nav"])
        self.assertTrue(self.api.puppet["puppet"] and self.api.puppet["has_ticket"])
        self.phone.move.assert_not_called()
        self.api.move(BAR, 1)
        self.follow()
        self.follow()
        self.phone.move.assert_called_once_with(*BAR)

    def test_a_failed_move_is_tried_again(self):
        self.api.move(BAR, 1)
        self.phone.move.side_effect = [RuntimeError("cablul a căzut"), None]
        with self.assertRaises(RuntimeError):
            self.follow()
        self.follow()
        self.assertEqual((self.phone.move.call_count, self.bridge.target), (2, BAR))

    def test_the_app_starting_again_does_not_lose_the_visit(self):
        self.api.move(BAR, 3)
        self.follow()
        tracker = self.bridge.tracker
        self.api.puppet = None
        self.follow()
        self.assertIs(self.bridge.tracker, tracker)
        self.assertEqual(self.phone.move.call_count, 1)

    def test_an_emptied_evening_starts_over(self):
        self.api.move(BAR, 3)
        self.follow()
        tracker = self.bridge.tracker
        self.api.puppet, self.api.target = None, {}
        self.follow()
        self.assertIsNot(self.bridge.tracker, tracker)
        self.assertIsNone(self.bridge.target)
        self.api.move(ARENA, 1)
        self.follow()
        self.phone.move.assert_called_with(*ARENA)

    def press(self, count):
        self.api.notify = count
        self.follow()
        return self.phone.notify.call_count

    def test_the_first_notify_sequence_seen_is_only_remembered(self):
        self.assertEqual(self.press(4), 0)
        self.assertEqual(self.press(4), 0)

    def test_each_increase_posts_once(self):
        self.press(0)
        self.assertEqual(self.press(1), 1)
        self.phone.notify.assert_called_with("com.andreinita.festflow.demo.activare")
        self.assertEqual(self.press(1), 1)
        self.assertEqual(self.press(2), 2)
        self.assertEqual(self.press(2), 2)

    def test_a_jump_of_several_posts_once(self):
        self.press(1)
        self.assertEqual(self.press(5), 1)
        self.assertEqual(self.press(5), 1)

    def test_after_a_reset_to_zero_an_increase_posts_again(self):
        self.press(3)
        self.assertEqual(self.press(4), 1)
        self.assertEqual(self.press(0), 1)
        self.assertEqual(self.press(1), 2)

    def test_a_server_without_notify_sequence_posts_nothing(self):
        self.assertEqual(self.press(None), 0)
        self.api.move(BAR, 1)
        self.assertEqual(self.press(None), 0)
        self.phone.move.assert_called_once_with(*BAR)
        # Câmpul apare mai târziu: prima valoare se ține doar minte, iar lipsa lui nu o șterge.
        self.assertEqual(self.press(2), 0)
        self.assertEqual(self.press(None), 0)
        self.assertEqual(self.press(3), 1)

    def test_a_failed_post_is_tried_again(self):
        self.press(0)
        self.phone.notify.side_effect = [RuntimeError("cablul a căzut"), None]
        with self.assertRaises(RuntimeError):
            self.press(1)
        self.assertEqual(self.press(1), 2)

    def test_the_simulator_gets_the_signal_through_notifyutil(self):
        with unittest.mock.patch.object(bridge.Phone, "_run") as run:
            bridge.Phone("SIM", simulator=True).notify(bridge.DEMO_NOTIFICATION)
            bridge.Phone("FIZIC", simulator=False).notify(bridge.DEMO_NOTIFICATION)
        name = "com.andreinita.festflow.demo.activare"
        self.assertEqual(
            [call.args for call in run.call_args_list],
            [
                ("simctl", "spawn", "SIM", "notifyutil", "-p", name),
                ("devicectl", "device", "notification", "post", "--device", "FIZIC", "--name", name),
            ],
        )


if __name__ == "__main__":
    unittest.main()


def load_launcher():
    import importlib.util

    spec = importlib.util.spec_from_file_location("demo_iphones", Path(__file__).with_name("demo-iphones.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LauncherTests(unittest.TestCase):
    def test_reads_the_server_from_the_app_configuration(self):
        launcher = load_launcher()
        text = "// API_TOKEN = vechi\nAPI_BASE_URL = https:/$()/api.example.test\nAPI_TOKEN = abc\nDEVELOPMENT_TEAM =\n"
        self.assertEqual(
            launcher.settings(text), {"API_BASE_URL": "https://api.example.test", "API_TOKEN": "abc"}
        )

    def test_keeps_only_physical_paired_iphones(self):
        launcher = load_launcher()

        def device(udid, reality="physical", kind="iPhone", tunnel="connected", pairing="paired"):
            return {
                "hardwareProperties": {"udid": udid, "reality": reality, "deviceType": kind, "marketingName": "iPhone 17"},
                "connectionProperties": {"tunnelState": tunnel, "pairingState": pairing},
            }

        listing = {"result": {"devices": [
            device("B"), device("A"), device("S", reality="simulated"), device("P", kind="iPad"),
            device("U", tunnel="unavailable"), device("N", pairing="unpaired"),
        ]}}  # fmt: skip
        self.assertEqual(launcher.connected(listing), [("A", "iPhone 17"), ("B", "iPhone 17")])
