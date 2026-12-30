# Solar Touch (local, with settings)

Home Assistant integration for SolarMax Onyx / Senergy hybrid inverters, over your own network (Modbus TCP).
A modified version of [Solar Touch](https://github.com/usamakkhan/home-assistant-Solar-Touch) by Usama Khan, changed since 30 December 2026:

- **Third solar string:** PV3 voltage, current and power.
- **Settings:** work mode, schedule, grid charging, battery limits, Smart Load. Off until you allow them.
- **No cloud:** the CloudInverter.net part is removed. It talks only to the inverter's IP address.

It keeps the original's internal name (`cloud_inverter`), so sensors set up with the original's local connection keep their names and history.

## Install

1. HACS → ⋮ → **Custom repositories** → this repository, type **Integration** → **Download**.
2. Restart Home Assistant.
3. New setup: **Settings → Devices & services → Add integration → Solar Touch**, then the inverter's IP address, port 502, unit 1.

Reading every 60 seconds works well; much faster can interrupt the inverter's own cloud upload.

## Settings

Turn on **Allow changing inverter settings** in the integration's options (the gear).

- A change is sent about 3 seconds after your last press, so stepping through values sends only the last one.
- Nothing is sent around each 5-minute mark, when the inverter uploads to its cloud. A change can wait up to 1 minute 40 seconds. The pause is an option (45 seconds on each side, 0 for none).
- Every change is read back. If the inverter refuses, the old value returns and you get a notification.
- Each setting has two attributes: `waiting`, and `problem` (why the last change failed).
- Only the registers listed in `direct_profile/settings.py` can be written. Inverter on/off, battery type and grid protection are not among them.

Tried on one inverter, an SM-ONYX 12 kW. Power limits go up to 12000 W. **Use at your own risk:** settings change how your system charges, discharges and exports.

## Tests

`python -m unittest discover -s tests`

## License

[AGPL-3.0](LICENSE). Copyright © 2026 Usama Khan; changes © 2026 the contributors to this fork.
