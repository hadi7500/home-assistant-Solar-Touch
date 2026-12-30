"""Settings: only listed ones, only sane values, and always read back."""

import importlib
from pathlib import Path
import socketserver
import struct
import sys
import threading
import types
import unittest

component = Path(__file__).resolve().parents[1] / "custom_components" / "cloud_inverter"
package = types.ModuleType("cloud_inverter")
package.__path__ = [str(component)]
sys.modules.setdefault("cloud_inverter", package)
settings = importlib.import_module("cloud_inverter.direct_profile.settings")


class Inverter(socketserver.ThreadingTCPServer):
    allow_reuse_address = daemon_threads = True

    def __init__(self, mode="ok"):
        self.mode, self.writes = mode, []
        self.registers = {0x2100: 0, 0x2115: 0, 0x211B: 20, 0x212C: 60, 0x212D: 40}
        super().__init__(("127.0.0.1", 0), Handler)


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        inverter = self.server
        while header := self.request.recv(7):
            transaction, _, length, unit = struct.unpack(">HHHB", header)
            pdu = self.request.recv(length - 1)
            function, address, value = struct.unpack(">BHH", pdu)
            if function == 3:
                words = [inverter.registers.get(address + i, 0) for i in range(value)]
                body = struct.pack(f">BB{value}H", 3, value * 2, *words)
                if inverter.mode == "no smart load" and address == 0x212C:
                    body = b"\x83\x02"
                if inverter.mode == "silent":
                    return
            else:
                inverter.writes.append((function, address, value))
                if inverter.mode == "refuses":
                    body = b"\x86\x03"
                else:
                    body = pdu
                    if inverter.mode != "ignores":
                        inverter.registers[address] = value
                    if inverter.mode == "answer lost":
                        return
            self.request.sendall(struct.pack(">HHHB", transaction, 0, len(body) + 1, unit) + body)


class SettingsTests(unittest.TestCase):
    def write(self, key, raw, mode="ok"):
        self.inverter = Inverter(mode)
        self.addCleanup(self.inverter.server_close)
        self.addCleanup(self.inverter.shutdown)
        threading.Thread(target=self.inverter.serve_forever, args=(0.05,), daemon=True).start()
        return settings.write_setting(*self.inverter.server_address, 1, key, raw, timeout=1, interval=0)

    def test_change_is_sent_once_and_read_back(self):
        self.assertEqual(self.write("discharge_stop", 35)["discharge_stop"], 35)
        self.assertEqual(self.inverter.writes, [(6, 0x211B, 35)])

    def test_same_value_is_not_written_again(self):
        self.write("discharge_stop", 20)
        self.assertEqual(self.inverter.writes, [])

    def test_lost_answer_is_settled_by_reading_back(self):
        self.assertEqual(self.write("grid_charging", 1, "answer lost")["grid_charging"], 1)
        self.assertEqual(len(self.inverter.writes), 1)

    def test_refused_or_ignored_change_is_an_error(self):
        for mode, reason in (("refuses", "illegal_data_value"), ("ignores", "kept its old value")):
            with self.subTest(mode), self.assertRaisesRegex(settings.SettingError, reason):
                self.write("work_mode", 2, mode)

    def test_no_answer_means_nothing_is_sent(self):
        with self.assertRaisesRegex(settings.SettingError, "nothing was changed"):
            self.write("work_mode", 2, "silent")
        self.assertEqual(self.inverter.writes, [])

    def test_bad_values_and_unlisted_settings_never_reach_the_inverter(self):
        bad = [("work_mode", 4), ("work_mode", -1), ("discharge_stop", 5), ("discharge_stop", 101),
               ("charge_power", 12001), ("charge_start", 24 << 8), ("charge_start", 60),
               ("grid_charging", 2), ("grid_charging", True), ("charge_power", 10.5)]
        for key, raw in bad:
            with self.subTest(key=key, raw=raw), self.assertRaises(ValueError):
                self.write(key, raw)
            self.assertEqual(self.inverter.writes, [])
        with self.assertRaises(KeyError):
            self.write("inverter_power", 1)

    def test_smart_load_switches_on_above_where_it_switches_off(self):
        self.assertEqual(self.write("smart_load_off", 55)["smart_load_off"], 55)
        for key, raw in (("smart_load_off", 60), ("smart_load_on", 40)):
            with self.subTest(key), self.assertRaisesRegex(ValueError, "higher battery level"):
                self.write(key, raw)
            self.assertEqual(self.inverter.writes, [])

    def test_an_inverter_without_smart_load_keeps_the_other_settings(self):
        self.assertEqual(self.write("discharge_stop", 35, "no smart load")["discharge_stop"], 35)
        self.assertNotIn("smart_load_on", settings.read_settings(*self.inverter.server_address, 1, 1, 0))

    def test_only_the_reviewed_registers_are_listed(self):
        self.assertEqual(
            sorted(s.address for s in settings.SETTINGS.values()),
            [*range(0x2100, 0x2106), *range(0x2115, 0x211C), 0x212C, 0x212D],
        )


if __name__ == "__main__":
    unittest.main()
