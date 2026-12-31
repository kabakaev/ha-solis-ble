# Solis S6 BLE for Home Assistant

Local Home Assistant integration that reads live telemetry and energy counters from **Solis S6 hybrid inverters** over **Bluetooth Low Energy (BLE)** using Modbus RTU (`0xFFE0` / `0xFFE1` / `0xFFE2`).

Works directly with a local Bluetooth adapter or through any **ESPHome Bluetooth Proxy** (`active: true`).

## Features

- Local polling over BLE with no cloud dependency and no installer password required for reading telemetry
- Automatic Bluetooth discovery for `INV_*` devices and `0xFFE0` services
- Configurable options in the Home Assistant UI:
  - Modbus slave ID (default `1`)
  - Poll interval (default `30` seconds)
  - Battery energy scaling profile (`hv` or `lv`)
  - Connection timeout, connection attempts, command timeout, and command retries
- Reads PV (MPPT1-4, total power, daily/yesterday/total yield), Grid (active power, voltages, frequency, CT meter, daily/total import & export), Battery (SOC, SOH, power, voltage, current, direction, daily/yesterday/total charge & discharge), Loads (grid load, calculated grid load, backup load, daily/total consumption), and BMS diagnostics (min/max cell voltage, min/max temperature, cycle count)
- Generous default timeouts (`30s` connect, `10s` per block) and retry logic to tolerate intermittent Solis BLE timeouts

## Installation

### HACS (custom repository)

1. Open HACS in Home Assistant.
2. Add `https://github.com/kabakaev/ha-solis-ble` as a custom **Integration** repository.
3. Install **Solis S6 BLE** and restart Home Assistant.

### Manual

1. Copy `custom_components/solis_ble` into `<ha-config>/custom_components/solis_ble`.
2. Restart Home Assistant.

## Configuration

1. Go to **Settings -> Devices & Services -> Add Integration**.
2. Select **Solis S6 BLE** (or accept the auto-discovered `INV_*` device).
3. Enter your inverter's BLE MAC address and adjust options as needed:

| Option | Default | Description |
| --- | --- | --- |
| `slave_id` | `1` | Modbus RTU slave ID (`1-247`). |
| `scan_interval` | `30` | Polling interval in seconds (`10-600`). |
| `battery_energy_scale` | `hv` | `hv` (total `1 kWh`, daily `0.1 kWh`, tested on S6-EH3P + high-voltage battery) or `lv` (`0.01 kWh` for total and daily). |
| `reverse_grid_meter` | `false` | Normalize `meter_active_power` so negative = import and positive = export. Default `false` matches inverters with reverse CT readings enabled (negative raw = import). Enable if your inverter reports positive = import / negative = export. |
| `connect_timeout` | `30` | BLE connection timeout in seconds (`10-120`). |
| `connect_max_attempts` | `5` | Number of BLE connection attempts (`1-10`). |
| `cmd_timeout` | `10` | Per-register-block read timeout in seconds (`2-60`). |
| `cmd_retries` | `2` | Retries per failed register block (`0-5`). |
| `otlp_endpoint` | `""` | Optional OTLP/HTTP JSON metrics endpoint (e.g., `http://openobserve:5080/api/default/v1/metrics`). |
| `otlp_authorization` | `""` | Optional HTTP `Authorization` header value (e.g., `Basic ...` or `Bearer ...`). |

## ESPHome Bluetooth Proxy

If your Home Assistant host is out of BLE range, place an ESP32 near the inverter with:

```yaml
bluetooth_proxy:
  active: true
```

## Dashboard example

See [examples/energy-flow-dashboard.md](examples/energy-flow-dashboard.md) for a central-inverter SVG energy flow card with animated dots showing import/export direction and daily totals.

## Notes

- Tested with **Solis S6-EH3P20K-H-EU** + **Pylontech Force H3** via an ESP32-S3 Ethernet ESPHome BLE proxy.
- Choose `battery_energy_scale` carefully before accumulating long-term energy statistics: switching between `hv` and `lv` changes total values by 100x and daily values by 10x. Compare the reported daily battery charge/discharge values against the Solis app to verify.
- ESPHome Bluetooth proxies have limited connection slots (typically 3). Ensure at least one slot is free and avoid leaving the Solis mobile app connected to the inverter while polling.
- On some Solis S6 modules, the BLE advertisement payload may only contain minimal flags (`020102`) without the `INV_*` name; you can always add the integration manually using the MAC address.
- Register map reference inspired by [cryptocake/btle-solis](https://github.com/cryptocake/btle-solis).

## License

MIT
