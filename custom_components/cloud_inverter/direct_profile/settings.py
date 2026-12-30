"""The only inverter settings this integration can change. Pure Python, no Home Assistant."""

from __future__ import annotations

from dataclasses import dataclass
import time

from .modbus import ModbusClient, ModbusError

# Two requests: an inverter without Smart Load may refuse the second.
SETTINGS_BLOCKS = ((0x2100, 34), (0x212C, 2))


@dataclass(frozen=True, slots=True)
class Setting:
    key: str
    name: str
    address: int
    kind: str  # select, time, switch, percent, watts
    minimum: int = 0
    maximum: int = 1
    options: tuple[str, ...] = ()

    def check(self, raw: int) -> None:
        """Raise ValueError unless this raw register value is safe to send."""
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
        # Only one other project lists these two; compare them with the SolarTouch app before a first change.
        Setting("smart_load_on", "Smart Load switches on at", 0x212C, "percent", 10, 100),
        Setting("smart_load_off", "Smart Load switches off at", 0x212D, "percent", 10, 100),
    )
}


class SettingError(Exception):
    """The inverter did not take a setting."""


def check_change(key: str, raw: int, current: dict[str, int]) -> None:
    """Raise ValueError when this change is not allowed next to the other settings."""
    SETTINGS[key].check(raw)
    after = {**current, key: raw}
    if key in ("smart_load_on", "smart_load_off") and after.get("smart_load_on", 101) <= after.get("smart_load_off", 0):
        raise ValueError("Smart Load must switch on at a higher battery level than it switches off")


def _read(client: ModbusClient, unit_id: int, interval: float) -> dict[str, int]:
    words: dict[int, int] = {}
    for index, (start, count) in enumerate(SETTINGS_BLOCKS):
        if index:
            time.sleep(interval)
        result = client.read_holding_registers(start, count, unit_id)
        words.update(enumerate(result.registers or [], start))
    return {key: words[s.address] for key, s in SETTINGS.items() if s.address in words}


def read_settings(host: str, port: int, unit_id: int, timeout: float = 4, interval: float = 1.0) -> dict[str, int]:
    """Read every setting, or nothing when the inverter does not answer."""
    try:
        with ModbusClient(host, port=port, timeout=timeout) as client:
            return _read(client, unit_id, interval)
    except (OSError, ModbusError):
        return {}


def write_setting(
    host: str, port: int, unit_id: int, key: str, raw: int, timeout: float = 4, interval: float = 1.0
) -> dict[str, int]:
    """Change one listed setting and return what the inverter holds afterwards."""
    setting = SETTINGS[key]
    setting.check(raw)
    with ModbusClient(host, port=port, timeout=timeout) as client:
        before = _read(client, unit_id, interval)
        if key not in before:
            raise SettingError(f"{setting.name}: the inverter did not answer, nothing was changed")
        check_change(key, raw, before)
        if before[key] == raw:
            return before
        time.sleep(interval)
        problem = client.write_register(setting.address, raw, unit_id)
    # A fresh connection: a lost answer says nothing about whether the change was taken.
    time.sleep(interval)
    after = read_settings(host, port, unit_id, timeout, interval)
    if key not in after:
        raise SettingError(f"{setting.name}: sent, but the inverter did not confirm it; check it before trying again")
    if after[key] != raw:
        raise SettingError(f"{setting.name}: the inverter kept its old value ({problem or 'no reason given'})")
    return after
