"""Constants for the Solis S6 BLE integration."""

from __future__ import annotations

DOMAIN = "solis_ble"

CONF_ADDRESS = "address"
CONF_SLAVE_ID = "slave_id"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_BATTERY_ENERGY_SCALE = "battery_energy_scale"
CONF_REVERSE_GRID_METER = "reverse_grid_meter"
CONF_CONNECT_TIMEOUT = "connect_timeout"
CONF_CONNECT_MAX_ATTEMPTS = "connect_max_attempts"
CONF_CMD_TIMEOUT = "cmd_timeout"
CONF_CMD_RETRIES = "cmd_retries"
CONF_OTLP_ENDPOINT = "otlp_endpoint"
CONF_OTLP_AUTHORIZATION = "otlp_authorization"

DEFAULT_NAME = "Solis Inverter"
DEFAULT_MODEL = "S6 Hybrid (BLE)"
DEFAULT_SLAVE_ID = 1
DEFAULT_SCAN_INTERVAL = 30
DEFAULT_BATTERY_ENERGY_SCALE = "hv"
DEFAULT_REVERSE_GRID_METER = False

# Battery energy register scaling profiles:
# - "hv": high-voltage batteries (e.g., S6-EH3P + Pylontech Force H3):
#         total = 1 kWh, daily/yesterday = 0.1 kWh
# - "lv": low-voltage / btle-solis profile:
#         total = 0.01 kWh, daily/yesterday = 0.01 kWh
BATTERY_ENERGY_SCALES: dict[str, tuple[float, float]] = {
    "hv": (1.0, 0.1),
    "lv": (0.01, 0.01),
}

# BLE GATT UUIDs used by Solis S6 built-in BLE module.
SERVICE_UUID_FFE0 = "0000ffe0-0000-1000-8000-00805f9b34fb"
CHAR_UUID_FFE1 = "0000ffe1-0000-1000-8000-00805f9b34fb"  # Write without response
CHAR_UUID_FFE2 = "0000ffe2-0000-1000-8000-00805f9b34fb"  # Notify

# Generous default timeouts because Solis BLE commonly times out (~30%).
DEFAULT_CONNECT_TIMEOUT = 30
DEFAULT_CONNECT_MAX_ATTEMPTS = 5
DEFAULT_CMD_TIMEOUT = 10
DEFAULT_CMD_RETRIES = 2
DEFAULT_OTLP_ENDPOINT = ""
DEFAULT_OTLP_AUTHORIZATION = ""

# Input register (FC 0x04) blocks to read each cycle: (start_register, count).
REGISTER_BLOCKS: tuple[tuple[int, int], ...] = (
    (33000, 1),   # Inverter model code
    (33029, 20),  # PV yield totals & today/yesterday
    (33049, 10),  # PV1-PV4 voltage/current + total PV power
    (33071, 35),  # DC bus, grid voltages, inverter active power, temp, freq
    (33133, 28),  # Battery V/I/dir/SOC/SOH, grid load, backup load, battery P
    (33161, 22),  # Daily & total battery, grid import/export, load energies
    (33251, 36),  # External CT meter voltages, powers, totals
    (33580, 18),  # Daily & total grid load / backup load energies (32-bit totals)
    (34328, 6),   # Smart Port phase A/B/C voltage and current
    (34348, 16),  # BMS cell voltages, temperatures, cycle count
    (34391, 3),   # Smart Port phase A/B/C active power (S16, 10 W units)
    (34445, 8),   # AC Coupling total/year/month/today/yesterday energy
)
