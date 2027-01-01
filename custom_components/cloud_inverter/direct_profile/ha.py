"""Pure helpers for PV9000 captures inside Home Assistant."""

_CLOUD_CYCLE_SECONDS = 300
_QUIET_WINDOW_SECONDS = 45
_CAPTURE_BUDGET_SECONDS = 15  # A reading takes about 6 seconds; the longest of 2,200 took 11.
CHANGE_BUDGET_SECONDS = 10  # Changing one setting takes about 5 seconds.


def seconds_until_safe_window(
    now: float, budget: float = _CAPTURE_BUDGET_SECONDS, quiet: float = _QUIET_WINDOW_SECONDS
) -> float:
    """Keep `quiet` seconds free on each side of the vendor's five-minute upload, for something that takes `budget`."""
    if quiet <= 0:
        return 0
    phase = now % _CLOUD_CYCLE_SECONDS
    if phase < quiet:
        return quiet - phase + 1
    if phase >= _CLOUD_CYCLE_SECONDS - quiet - budget:
        return _CLOUD_CYCLE_SECONDS - phase + quiet + 1
    return 0


def active_alerts(sensors: dict) -> list[str]:
    """The warnings and faults the inverter reports right now; a bit without a name shows as its code."""
    alerts = []
    for key in ("error_1", "error_2", "error_3", "error_4"):
        sensor = sensors.get(key, {})
        raw = sensor.get("value") or 0
        alerts += sensor.get("active_flags") or ([f"{key}: {raw:#06x}"] if raw else [])
    return alerts


def snapshot_payload(snapshot: dict) -> dict:
    """Shape a direct capture for Home Assistant sensor entities."""
    sensors = snapshot.get("sensors", {})
    if not sensors:
        raise ValueError("Inverter returned no readable telemetry")
    return {
        "available": bool(snapshot.get("ok")),
        "captured_at": snapshot.get("captured_at"),
        "age_seconds": 0,
        "model": snapshot.get("model"),
        "phase_count": snapshot.get("phase_count"),
        "mppt_count": snapshot.get("mppt_count"),
        "sensors": sensors,
    }
