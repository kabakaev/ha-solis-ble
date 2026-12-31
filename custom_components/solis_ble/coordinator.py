"""BLE Modbus RTU coordinator for Solis S6 inverters."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import logging
import struct
from typing import Any

from bleak import BleakClient
from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    BATTERY_ENERGY_SCALES,
    CHAR_UUID_FFE1,
    CHAR_UUID_FFE2,
    DEFAULT_BATTERY_ENERGY_SCALE,
    DEFAULT_CMD_RETRIES,
    DEFAULT_CMD_TIMEOUT,
    DEFAULT_CONNECT_MAX_ATTEMPTS,
    DEFAULT_CONNECT_TIMEOUT,
    DEFAULT_OTLP_AUTHORIZATION,
    DEFAULT_OTLP_ENDPOINT,
    DEFAULT_REVERSE_GRID_METER,
    DOMAIN,
    REGISTER_BLOCKS,
)
from .otlp import async_export_otlp

_LOGGER = logging.getLogger(__name__)


class ModbusExceptionError(Exception):
    """Raised when the inverter returns a Modbus exception frame."""


def _crc16_modbus(data: bytes) -> bytes:
    """Calculate little-endian Modbus RTU CRC-16."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return bytes((crc & 0xFF, (crc >> 8) & 0xFF))


def _u16(regs: dict[int, int], addr: int) -> int | None:
    return regs.get(addr)


def _s16(regs: dict[int, int], addr: int) -> int | None:
    val = regs.get(addr)
    if val is None:
        return None
    return val - 0x10000 if val >= 0x8000 else val


def _u32(regs: dict[int, int], addr: int) -> int | None:
    hi = regs.get(addr)
    lo = regs.get(addr + 1)
    if hi is None or lo is None:
        return None
    return (hi << 16) | lo


def _s32(regs: dict[int, int], addr: int) -> int | None:
    val = _u32(regs, addr)
    if val is None:
        return None
    return val - 0x100000000 if val >= 0x80000000 else val


def _scale(val: int | None, factor: float, decimals: int = 2) -> float | None:
    if val is None:
        return None
    return round(val * factor, decimals)


def decode_registers(
    regs: dict[int, int],
    battery_energy_scale: str = DEFAULT_BATTERY_ENERGY_SCALE,
    reverse_grid_meter: bool = DEFAULT_REVERSE_GRID_METER,
) -> dict[str, Any]:
    """Decode raw Solis S6 input registers into named sensor values."""
    batt_total_scale, batt_daily_scale = BATTERY_ENERGY_SCALES.get(
        battery_energy_scale, BATTERY_ENERGY_SCALES[DEFAULT_BATTERY_ENERGY_SCALE]
    )
    data: dict[str, Any] = {}

    model_code = _u16(regs, 33000)
    if model_code is not None:
        data["model_code"] = f"0x{model_code:04X}"

    # PV yields & MPPT strings
    data["pv_energy_total"] = _u32(regs, 33029)
    data["pv_energy_today"] = _scale(_u16(regs, 33035), 0.1, 1)
    data["pv_energy_yesterday"] = _scale(_u16(regs, 33036), 0.1, 1)
    data["pv_power"] = _u32(regs, 33057)

    for idx in range(4):
        voltage = _scale(_u16(regs, 33049 + idx * 2), 0.1, 1)
        current = _scale(_u16(regs, 33050 + idx * 2), 0.1, 1)
        data[f"pv{idx + 1}_voltage"] = voltage
        data[f"pv{idx + 1}_current"] = current
        if voltage is not None and current is not None:
            data[f"pv{idx + 1}_power"] = round(voltage * current, 1)

    # Inverter & grid port
    data["dc_bus_voltage"] = _scale(_u16(regs, 33071), 0.1, 1)
    data["grid_voltage_l1"] = _scale(_u16(regs, 33073), 0.1, 1)
    data["grid_voltage_l2"] = _scale(_u16(regs, 33074), 0.1, 1)
    data["grid_voltage_l3"] = _scale(_u16(regs, 33075), 0.1, 1)
    data["inverter_active_power"] = _s32(regs, 33079)
    data["inverter_temperature"] = _scale(_s16(regs, 33093), 0.1, 1)
    data["grid_frequency"] = _scale(_u16(regs, 33094), 0.01, 2)

    # Battery
    data["battery_voltage"] = _scale(_u16(regs, 33133), 0.1, 1)
    data["battery_current"] = _scale(_s16(regs, 33134), 0.1, 1)
    direction_raw = _u16(regs, 33135)
    if direction_raw == 0:
        data["battery_direction"] = "Charging"
    elif direction_raw == 1:
        data["battery_direction"] = "Discharging"
    data["battery_soc"] = _u16(regs, 33139)
    data["battery_soh"] = _u16(regs, 33140)
    raw_battery_power = _s32(regs, 33149)
    if raw_battery_power is not None:
        # On S6-EH3P, register 33149 is often an unsigned magnitude; apply sign from 33135.
        # Convention: positive = charging, negative = discharging.
        magnitude = abs(raw_battery_power)
        if direction_raw == 1:
            data["battery_power"] = -magnitude
        elif direction_raw == 0:
            data["battery_power"] = magnitude
        else:
            data["battery_power"] = raw_battery_power

    # Battery energies (scaled by selected profile: "hv" or "lv")
    data["battery_charge_total"] = _scale(_u32(regs, 33161), batt_total_scale, 2)
    data["battery_charge_today"] = _scale(_u16(regs, 33163), batt_daily_scale, 2)
    data["battery_charge_yesterday"] = _scale(_u16(regs, 33164), batt_daily_scale, 2)
    data["battery_discharge_total"] = _scale(_u32(regs, 33165), batt_total_scale, 2)
    data["battery_discharge_today"] = _scale(_u16(regs, 33167), batt_daily_scale, 2)
    data["battery_discharge_yesterday"] = _scale(_u16(regs, 33168), batt_daily_scale, 2)

    # Grid & total load energies
    data["grid_import_total"] = _u32(regs, 33169)
    data["grid_import_today"] = _scale(_u16(regs, 33171), 0.1, 1)
    data["grid_export_total"] = _u32(regs, 33173)
    data["grid_export_today"] = _scale(_u16(regs, 33175), 0.1, 1)
    data["total_load_energy_total"] = _u32(regs, 33177)
    data["total_load_energy_today"] = _scale(_u16(regs, 33179), 0.1, 1)
    data["total_load_energy_yesterday"] = _scale(_u16(regs, 33180), 0.1, 1)

    # Live loads
    data["grid_load_power"] = _u16(regs, 33147)
    data["backup_load_power"] = _u16(regs, 33148)

    # External CT meter (normalized convention: negative = import, positive = export)
    grid_sign = -1 if reverse_grid_meter else 1
    data["meter_voltage_l1"] = _scale(_u16(regs, 33251), 0.1, 1)
    data["meter_voltage_l2"] = _scale(_u16(regs, 33253), 0.1, 1)
    data["meter_voltage_l3"] = _scale(_u16(regs, 33255), 0.1, 1)
    for phase, addr in (("l1", 33257), ("l2", 33259), ("l3", 33261)):
        raw_p = _s32(regs, addr)
        if raw_p is not None:
            data[f"meter_active_power_{phase}"] = raw_p * grid_sign
    raw_meter_p = _s32(regs, 33263)
    if raw_meter_p is not None:
        data["meter_active_power"] = raw_meter_p * grid_sign
    data["meter_import_total"] = _scale(_u32(regs, 33283), 0.01, 2)
    data["meter_export_total"] = _scale(_u32(regs, 33285), 0.01, 2)

    # Calculated grid load: inverter grid-port output minus CT grid meter export.
    # Register 33079 is total inverter AC output (grid-port + backup load), so subtract
    # backup load (33148) before subtracting meter_active_power (positive=export, negative=import).
    inv_power = data.get("inverter_active_power")
    backup_power = data.get("backup_load_power")
    meter_power = data.get("meter_active_power")
    if inv_power is not None and backup_power is not None and meter_power is not None:
        data["grid_load_calculated_power"] = max(0, inv_power - backup_power - meter_power)

    # Daily & total split load energies (32-bit total counters at 33580-33581 and 33590-33591)
    data["grid_load_energy_total"] = _u32(regs, 33580)
    data["grid_load_energy_today"] = _scale(_u16(regs, 33586), 0.1, 1)
    data["backup_load_energy_total"] = _u32(regs, 33590)
    data["backup_load_energy_today"] = _scale(_u16(regs, 33596), 0.1, 1)

    # Smart Port / GEN port telemetry (AC-coupled PV or Smart Load)
    for idx in range(3):
        data[f"smart_port_voltage_l{idx + 1}"] = _scale(_u16(regs, 34328 + idx), 0.1, 1)
        data[f"smart_port_current_l{idx + 1}"] = _scale(_u16(regs, 34331 + idx), 0.1, 1)

    smart_port_powers: list[int] = []
    for idx in range(3):
        raw_sp = _s16(regs, 34391 + idx)
        if raw_sp is not None:
            watts = raw_sp * 10
            data[f"smart_port_active_power_l{idx + 1}"] = watts
            smart_port_powers.append(watts)
    if len(smart_port_powers) == 3:
        total_sp = sum(smart_port_powers)
        data["smart_port_active_power"] = total_sp
        # AC-coupled PV generation appears negative on 34391-34393.
        data["ac_coupled_power"] = max(0, -total_sp)

    # AC Coupling energy counters
    data["ac_coupling_energy_total"] = _u32(regs, 34445)
    data["ac_coupling_energy_year"] = _u32(regs, 34447)
    data["ac_coupling_energy_month"] = _u32(regs, 34449)
    data["ac_coupling_energy_today"] = _scale(_u16(regs, 34451), 0.1, 1)
    data["ac_coupling_energy_yesterday"] = _scale(_u16(regs, 34452), 0.1, 1)

    # BMS diagnostics
    min_cell_v = _scale(_u16(regs, 34348), 0.001, 3)
    max_cell_v = _scale(_u16(regs, 34349), 0.001, 3)
    if min_cell_v:
        data["bms_min_cell_voltage"] = min_cell_v
    if max_cell_v:
        data["bms_max_cell_voltage"] = max_cell_v
    min_temp = _scale(_s16(regs, 34350), 0.1, 1)
    max_temp = _scale(_s16(regs, 34351), 0.1, 1)
    if min_temp is not None:
        data["bms_min_temperature"] = min_temp
    if max_temp is not None:
        data["bms_max_temperature"] = max_temp
    cycles = _u16(regs, 34362)
    if cycles is not None:
        data["bms_cycle_count"] = cycles

    return {k: v for k, v in data.items() if v is not None}


class SolisBleCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator that polls a Solis S6 inverter via BLE Modbus RTU."""

    def __init__(
        self,
        hass: HomeAssistant,
        address: str,
        slave_id: int,
        scan_interval: int,
        battery_energy_scale: str = DEFAULT_BATTERY_ENERGY_SCALE,
        reverse_grid_meter: bool = DEFAULT_REVERSE_GRID_METER,
        connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
        connect_max_attempts: int = DEFAULT_CONNECT_MAX_ATTEMPTS,
        cmd_timeout: float = DEFAULT_CMD_TIMEOUT,
        cmd_retries: int = DEFAULT_CMD_RETRIES,
        otlp_endpoint: str = DEFAULT_OTLP_ENDPOINT,
        otlp_authorization: str = DEFAULT_OTLP_AUTHORIZATION,
        inverter_name: str = DOMAIN,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{address}",
            update_interval=timedelta(seconds=scan_interval),
        )
        self.address = address.upper()
        self.slave_id = slave_id
        self.battery_energy_scale = battery_energy_scale
        self.reverse_grid_meter = reverse_grid_meter
        self.connect_timeout = connect_timeout
        self.connect_max_attempts = connect_max_attempts
        self.cmd_timeout = cmd_timeout
        self.cmd_retries = cmd_retries
        self.otlp_endpoint = otlp_endpoint.strip()
        self.otlp_authorization = otlp_authorization.strip()
        self.inverter_name = inverter_name
        self._client: BleakClient | None = None
        self._lock = asyncio.Lock()
        self._accepting_notify = False
        self._expected_len = 0
        self._notify_buf = bytearray()
        self._notify_frame: bytes | None = None
        self._notify_event = asyncio.Event()
        self._consecutive_update_failures = 0

    def _on_disconnect(self, client: BleakClient) -> None:
        """Handle unexpected BLE disconnects immediately."""
        _LOGGER.warning("Disconnected from Solis BLE device %s", self.address)
        if self._client is client:
            self._client = None
        self._accepting_notify = False
        self._notify_event.set()

    def _on_notify(self, _sender: Any, data: bytearray) -> None:
        if not self._accepting_notify or self._notify_frame is not None:
            return
        max_len = max(5, self._expected_len)
        if len(self._notify_buf) + len(data) > max_len:
            self._notify_buf.clear()
            return
        self._notify_buf.extend(data)
        if len(self._notify_buf) == 5 and (self._notify_buf[1] & 0x80):
            candidate = bytes(self._notify_buf)
            if _crc16_modbus(candidate[:-2]) == candidate[-2:]:
                self._notify_frame = candidate
                self._notify_event.set()
        elif len(self._notify_buf) == self._expected_len:
            candidate = bytes(self._notify_buf)
            if _crc16_modbus(candidate[:-2]) == candidate[-2:]:
                self._notify_frame = candidate
                self._notify_event.set()

    async def _ensure_connected(self) -> BleakClient:
        if self._client is not None and self._client.is_connected:
            return self._client

        ble_device = bluetooth.async_ble_device_from_address(
            self.hass, self.address, connectable=True
        )
        if ble_device is None:
            raise UpdateFailed(
                f"Solis BLE device {self.address} not seen by any Bluetooth proxy/adapter"
            )

        # Alternate away from service cache after repeated failures in case the
        # proxy/peripheral GATT cache became stale.
        client_cls = (
            BleakClientWithServiceCache
            if self._consecutive_update_failures % 2 == 0
            else BleakClient
        )
        _LOGGER.debug(
            "Connecting to Solis BLE device %s (cache=%s)",
            self.address,
            client_cls is BleakClientWithServiceCache,
        )
        client = await establish_connection(
            client_cls,
            ble_device,
            name=f"solis_{self.address}",
            disconnected_callback=self._on_disconnect,
            max_attempts=self.connect_max_attempts,
            timeout=self.connect_timeout,
        )

        try:
            # Bleak automatically writes the CCCD (0x2902) descriptor inside start_notify().
            await client.start_notify(CHAR_UUID_FFE2, self._on_notify)
        except BaseException:
            try:
                if client.is_connected:
                    await client.disconnect()
            except (BleakError, OSError, TimeoutError):
                pass
            raise

        self._client = client
        _LOGGER.info("Connected to Solis BLE device %s", self.address)
        return client

    async def async_disconnect(self) -> None:
        """Close the BLE connection cleanly."""
        if self._client is not None:
            try:
                if self._client.is_connected:
                    await self._client.disconnect()
            except (BleakError, OSError, TimeoutError):
                pass
            finally:
                self._client = None

    def _validate_frame(self, raw: bytes, count: int) -> list[int]:
        if len(raw) < 5 or _crc16_modbus(raw[:-2]) != raw[-2:]:
            raise ValueError(f"Invalid Modbus CRC/length: {raw.hex()}")
        if raw[0] != self.slave_id:
            raise ValueError(
                f"Unexpected slave ID {raw[0]}, expected {self.slave_id}"
            )
        if raw[1] == 0x84:
            code = raw[2] if len(raw) >= 3 else -1
            raise ModbusExceptionError(f"Modbus exception code 0x{code:02X}")
        if raw[1] != 0x04:
            raise ValueError(f"Unexpected function code 0x{raw[1]:02X}, expected 0x04")
        expected_bytes = count * 2
        if len(raw) != 5 + expected_bytes or raw[2] != expected_bytes:
            raise ValueError(
                f"Unexpected frame length {len(raw)} / byte count {raw[2]}, expected {5 + expected_bytes}"
            )
        return list(struct.unpack(f">{count}H", raw[3 : 3 + expected_bytes]))

    async def _read_block(
        self, client: BleakClient, start: int, count: int
    ) -> list[int]:
        pkt = struct.pack(">BBHH", self.slave_id, 0x04, start, count)
        frame = pkt + _crc16_modbus(pkt)
        total_attempts = self.cmd_retries + 1

        last_err: Exception | None = None
        for attempt in range(1, total_attempts + 1):
            self._notify_buf.clear()
            self._notify_frame = None
            self._expected_len = 5 + count * 2
            self._notify_event.clear()
            self._accepting_notify = True
            try:
                async with asyncio.timeout(self.cmd_timeout):
                    await client.write_gatt_char(CHAR_UUID_FFE1, frame, response=False)
                    await self._notify_event.wait()
                raw = self._notify_frame
                if raw is None:
                    raise TimeoutError("Empty Modbus response")
                return self._validate_frame(raw, count)
            except ModbusExceptionError:
                raise
            except (TimeoutError, ValueError, BleakError, OSError) as err:
                last_err = err
                _LOGGER.debug(
                    "Block %d..%d attempt %d failed: %s",
                    start,
                    start + count - 1,
                    attempt,
                    err,
                )
                if attempt < total_attempts:
                    await asyncio.sleep(0.5)
            finally:
                self._accepting_notify = False
        raise TimeoutError(
            f"Failed reading registers {start}..{start + count - 1}: {last_err}"
        )

    async def _async_update_data(self) -> dict[str, Any]:
        async with self._lock:
            try:
                client = await self._ensure_connected()
            except (BleakError, OSError, TimeoutError, UpdateFailed) as err:
                self._consecutive_update_failures += 1
                await self.async_disconnect()
                raise UpdateFailed(f"Connection failed: {err}") from err

            regs: dict[int, int] = {}
            telemetry_succeeded = 0
            consecutive_failures = 0
            for start, count in REGISTER_BLOCKS:
                try:
                    values = await self._read_block(client, start, count)
                    for offset, value in enumerate(values):
                        regs[start + offset] = value
                    consecutive_failures = 0
                    if start != 33000:
                        telemetry_succeeded += 1
                except ModbusExceptionError as err:
                    _LOGGER.warning(
                        "Solis BLE block %d..%d rejected by inverter: %s",
                        start,
                        start + count - 1,
                        err,
                    )
                except (TimeoutError, ValueError, BleakError, OSError) as err:
                    consecutive_failures += 1
                    _LOGGER.warning(
                        "Solis BLE block %d..%d failed: %s",
                        start,
                        start + count - 1,
                        err,
                    )
                    if (
                        self._client is None
                        or not client.is_connected
                        or consecutive_failures >= 2
                    ):
                        await self.async_disconnect()
                        break

            if telemetry_succeeded == 0:
                self._consecutive_update_failures += 1
                await self.async_disconnect()
                raise UpdateFailed("No Solis BLE telemetry blocks succeeded")

            self._consecutive_update_failures = 0
            decoded = decode_registers(
                regs, self.battery_energy_scale, self.reverse_grid_meter
            )
            if self.otlp_endpoint:
                self.hass.async_create_task(
                    async_export_otlp(
                        self.hass,
                        self.otlp_endpoint,
                        self.otlp_authorization,
                        decoded,
                        address=self.address,
                        name=self.inverter_name,
                    )
                )
            return decoded
