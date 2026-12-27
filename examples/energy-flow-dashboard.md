# Energy Flow Dashboard Example

This example provides a central-inverter SVG energy flow card with animated dots showing real-time power flow direction and speed proportional to watts, similar to the Solis app home screen.

All lines connect directly to the central **Solis S6 Inverter** node:

- **PV** (top-left) -> Inverter (orange)
- **AC Coupled / Microinverters** (middle-left) -> Inverter (amber)
- **Battery** (bottom-left) <-> Inverter (green when charging, pink when discharging)
- **Grid** (top-right) <-> Inverter (blue when importing, purple when exporting)
- **Grid Load** (middle-right, e.g., heat pump) <- Inverter (sky blue)
- **Backup Load** (bottom-right, house loads) <- Inverter (teal)

## 1. Install the custom card

1. Copy [`examples/www/solis-energy-flow-card.js`](www/solis-energy-flow-card.js) to `<ha-config>/www/solis-energy-flow-card.js`.
2. In Home Assistant, go to **Settings -> Dashboards -> Resources -> Add Resource**:
   - URL: `/local/solis-energy-flow-card.js?v=2.6.0`
   - Resource type: **JavaScript Module**

## 2. Sign conventions

The card expects the native sign conventions exposed by `solis_ble`:

- `battery_power` (`33149` signed using `33135`): **positive = charging**, **negative = discharging**.
- `grid_power` (`meter_active_power`, `33263`): **negative = importing**, **positive = exporting**.
- `pv_power`, `ac_coupled_power`, `grid_load_power`, `backup_load_power`: **non-negative** (`>= 0`).

Dots are automatically hidden when flow is below `5 W`.

## 3. Dashboard YAML

Replace `solis_inverter` with your integration's entity prefix. If you do not have AC-coupled microinverters, omit `ac_coupled_power` and `ac_coupled_today`.

```yaml
title: Solar & Energy
views:
  - title: Live Flow
    path: live
    icon: mdi:solar-power
    type: sections
    max_columns: 3
    sections:
      - type: grid
        column_span: 3
        cards:
          - type: custom:solis-energy-flow-card
            title: Energy Flow
            labels:
              pv: PV
              ac_coupled: AC Coupled
              battery: Battery
              inverter: Solis S6 Inverter
              grid: Grid
              grid_load: Grid Load
              backup_load: Backup Load
            entities:
              pv_power: sensor.solis_inverter_pv_power
              pv_today: sensor.solis_inverter_pv_yield_today
              pv_total: sensor.solis_inverter_pv_yield_total
              ac_coupled_power: sensor.ac_coupled_power
              ac_coupled_today: sensor.ac_coupled_yield_today
              battery_power: sensor.solis_inverter_battery_power
              battery_direction: sensor.solis_inverter_battery_direction
              battery_soc: sensor.solis_inverter_battery_soc
              battery_charge_today: sensor.solis_inverter_battery_charged_today
              battery_discharge_today: sensor.solis_inverter_battery_discharged_today
              grid_power: sensor.solis_inverter_grid_meter_power
              grid_import_today: sensor.solis_inverter_grid_import_today
              grid_export_today: sensor.solis_inverter_grid_export_today
              grid_load_power: sensor.solis_inverter_grid_load_power
              grid_load_today: sensor.solis_inverter_grid_load_consumption_today
              backup_load_power: sensor.solis_inverter_backup_load_power
              backup_load_today: sensor.solis_inverter_backup_load_consumption_today
              inverter_power: sensor.solis_inverter_inverter_active_power
              inverter_temperature: sensor.solis_inverter_inverter_temperature
```

Clicking any node opens its Home Assistant more-info dialog. Hard-refresh your browser once after registering the resource.
