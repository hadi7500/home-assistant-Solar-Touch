"""The only inverter settings this integration can change. Pure Python, no Home Assistant."""

from __future__ import annotations

from dataclasses import dataclass
import time

from .modbus import ModbusClient, ModbusError

SETTINGS_BLOCK = (0x2100, 34)


@dataclass(frozen=True, slots=True)
class Setting:
    key: str
    name: str
    address: int
    kind: str  # select, time, switch, percent, watts
    minimum: int = 0
    maximum: int = 1
    options: tuple[str, ...] = ()

    def check(self, raw: int) -> int:
        """Return a raw register value that is safe to send, or raise ValueError."""
        if isinstance(raw, bool) or not isinstance(raw, int):
            raise ValueError(f"{self.name}: a whole number is needed")
        if self.kind == "time":
            valid = 0 <= raw >> 8 <= 23 and 0 <= raw & 0xFF <= 59
        elif self.kind == "select":
            valid = 0 <= raw < len(self.options)
        else:
            valid = self.minimum <= raw <= self.maximum
        if not valid:
            raise ValueError(f"{self.name}: {raw} is outside the allowed range")
        return raw


# Addresses and units are the ones profile.read_device_and_safe_settings documents.
# shortcut: 12000 W suits the 12 kW Onyx; read the rated power (0x1A46) to support other sizes.
SETTINGS = {
    setting.key: setting
    for setting in (
        Setting("work_mode", "Work mode", 0x2100, "select", options=(
            "Self-use", "Feed-in priority", "Time-based control", "Backup",
        )),
        Setting("schedule_repeat", "Schedule repeat", 0x2101, "select", options=("Once", "Every day")),
        Setting("charge_start", "Charge start", 0x2102, "time"),
        Setting("charge_end", "Charge end", 0x2103, "time"),
        Setting("discharge_start", "Discharge start", 0x2104, "time"),
        Setting("discharge_end", "Discharge end", 0x2105, "time"),
        Setting("grid_charging", "Grid charging", 0x2115, "switch"),
        Setting("grid_charge_power", "Grid charging max power", 0x2116, "watts", 0, 12000),
        Setting("grid_charge_stop", "Grid charging stops at", 0x2117, "percent", 10, 100),
        Setting("charge_power", "Battery charging max power", 0x2118, "watts", 0, 12000),
        Setting("charge_stop", "Battery charging stops at", 0x2119, "percent", 10, 100),
        Setting("discharge_power", "Battery discharging max power", 0x211A, "watts", 0, 12000),
        Setting("discharge_stop", "Battery discharging stops at", 0x211B, "percent", 10, 100),
    )
}


class SettingError(Exception):
    """The inverter did not take a setting."""


def _read(client: ModbusClient, unit_id: int) -> dict[str, int]:
    start, count = SETTINGS_BLOCK
    result = client.read_holding_registers(start, count, unit_id)
    if not result.ok or not result.registers:
        return {}
    return {key: result.registers[s.address - start] for key, s in SETTINGS.items()}


def read_settings(host: str, port: int, unit_id: int, timeout: float = 4) -> dict[str, int]:
    """Read every setting, or nothing when the inverter does not answer."""
    try:
        with ModbusClient(host, port=port, timeout=timeout) as client:
            return _read(client, unit_id)
    except (OSError, ModbusError):
        return {}


def write_setting(
    host: str, port: int, unit_id: int, key: str, raw: int, timeout: float = 4, interval: float = 1.0
) -> dict[str, int]:
    """Change one listed setting and return what the inverter holds afterwards."""
    setting = SETTINGS[key]
    raw = setting.check(raw)
    with ModbusClient(host, port=port, timeout=timeout) as client:
        before = _read(client, unit_id)
        if not before:
            raise SettingError(f"{setting.name}: the inverter did not answer, nothing was changed")
        if before[key] == raw:
            return before
        time.sleep(interval)
        problem = client.write_register(setting.address, raw, unit_id)
    # A fresh connection: a lost answer says nothing about whether the change was taken.
    time.sleep(interval)
    after = read_settings(host, port, unit_id, timeout)
    if not after:
        raise SettingError(f"{setting.name}: sent, but the inverter did not confirm it; check it before trying again")
    if after[key] != raw:
        raise SettingError(f"{setting.name}: the inverter kept its old value ({problem or 'no reason given'})")
    return after
