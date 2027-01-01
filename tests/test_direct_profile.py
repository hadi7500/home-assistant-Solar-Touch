"""Check that Home Assistant's bundled profile can capture directly."""

import importlib
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch


COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "cloud_inverter"
package = types.ModuleType("cloud_inverter")
package.__path__ = [str(COMPONENT)]
sys.modules.setdefault("cloud_inverter", package)
profile = importlib.import_module("cloud_inverter.direct_profile.profile")
ha_helpers = importlib.import_module("cloud_inverter.direct_profile.ha")


class FakeResult:
    def __init__(self, count, ok=True):
        self.ok = ok
        self.registers = [0] * count if ok else None

    def to_dict(self):
        return {"ok": self.ok, "interpretation": {"ascii": "PV9000"}}


class FakeModbusClient:
    created = []

    def __init__(self, host, port=502, timeout=1.5):
        self.created.append((host, port, timeout))

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        pass

    def read_holding_registers(self, address, count, unit_id):
        return FakeResult(count)


class PartialModbusClient(FakeModbusClient):
    def read_holding_registers(self, address, count, unit_id):
        return FakeResult(count, ok=address != 0x1300)


class DirectProfileTests(unittest.TestCase):
    def test_capture_uses_configured_port_and_decodes(self):
        FakeModbusClient.created.clear()
        with patch.object(profile, "ModbusClient", FakeModbusClient), patch.object(
            profile.time, "sleep"
        ):
            snapshot = profile.read_profile_snapshot("192.168.50.10", port=1502)
        self.assertTrue(snapshot["ok"])
        self.assertIn("pv_power", snapshot["sensors"])
        self.assertEqual(FakeModbusClient.created, [("192.168.50.10", 1502, 4)])

    def test_host_must_be_an_ip_literal(self):
        with self.assertRaises(ValueError):
            profile.read_profile_snapshot("http://192.168.50.10")

    def test_one_missing_block_does_not_hide_all_other_sensors(self):
        with patch.object(profile, "ModbusClient", PartialModbusClient), patch.object(
            profile.time, "sleep"
        ):
            snapshot = profile.read_profile_snapshot("192.168.50.10")
        self.assertTrue(snapshot["ok"])
        self.assertFalse(snapshot["complete"])
        self.assertIn("pv_power", snapshot["sensors"])

    def test_third_string_is_decoded_only_when_the_inverter_has_one(self):
        registers = {0x1018: 3554, 0x1019: 862, 0x101A: 0, 0x101B: 30034}
        three = profile.decode_register_map(registers, mppt_count=3)
        self.assertEqual(
            [three[f"pv3_{q}"]["value"] for q in ("voltage", "current", "power")],
            [355.4, 8.62, 3003.4],
        )
        self.assertNotIn("pv3_power", profile.decode_register_map(registers, mppt_count=2))

    def test_cloud_quiet_window_delays_boundary_captures(self):
        self.assertEqual(ha_helpers.seconds_until_safe_window(10), 36)
        self.assertEqual(ha_helpers.seconds_until_safe_window(100), 0)
        self.assertEqual(ha_helpers.seconds_until_safe_window(239), 0)
        self.assertEqual(ha_helpers.seconds_until_safe_window(240), 106)
        self.assertEqual(ha_helpers.seconds_until_safe_window(5, quiet=10), 6)
        self.assertEqual(ha_helpers.seconds_until_safe_window(100, quiet=10), 0)
        for phase in (0, 150, 299):
            self.assertEqual(ha_helpers.seconds_until_safe_window(phase, quiet=0), 0)
        change = ha_helpers.CHANGE_BUDGET_SECONDS
        self.assertEqual(ha_helpers.seconds_until_safe_window(244, change), 0)
        self.assertEqual(ha_helpers.seconds_until_safe_window(245, change), 101)
        self.assertEqual(ha_helpers.seconds_until_safe_window(10, change), 36)

    def test_alerts_are_named_and_unknown_codes_stay_visible(self):
        registers = {0x101E: 0, 0x101F: 1 << 0 | 1 << 15, 0x1020: 1 << 5, 0x2013: 1 << 15}
        sensors = profile.decode_register_map(registers)
        self.assertEqual(ha_helpers.active_alerts(sensors), [
            "Grid over voltage", "AC moving average voltage high", "Data logger lost", "error_4: 0x8000",
        ])
        self.assertEqual(ha_helpers.active_alerts(profile.decode_register_map(dict.fromkeys(registers, 0))), [])

    def test_direct_payload_requires_real_telemetry(self):
        with self.assertRaises(ValueError):
            ha_helpers.snapshot_payload({"ok": False, "sensors": {}})
        payload = ha_helpers.snapshot_payload({
            "ok": True,
            "captured_at": "2026-10-09T00:00:00+00:00",
            "sensors": {"pv_power": {"value": 100}},
        })
        self.assertTrue(payload["available"])
        self.assertEqual(payload["sensors"]["pv_power"]["value"], 100)


if __name__ == "__main__":
    unittest.main()
