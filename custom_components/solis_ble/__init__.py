"""The Solis S6 BLE integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import (
    CONF_ADDRESS,
    CONF_BATTERY_ENERGY_SCALE,
    CONF_CMD_RETRIES,
    CONF_CMD_TIMEOUT,
    CONF_CONNECT_MAX_ATTEMPTS,
    CONF_CONNECT_TIMEOUT,
    CONF_OTLP_AUTHORIZATION,
    CONF_OTLP_ENDPOINT,
    CONF_REVERSE_GRID_METER,
    CONF_SCAN_INTERVAL,
    CONF_SLAVE_ID,
    DEFAULT_BATTERY_ENERGY_SCALE,
    DEFAULT_CMD_RETRIES,
    DEFAULT_CMD_TIMEOUT,
    DEFAULT_CONNECT_MAX_ATTEMPTS,
    DEFAULT_CONNECT_TIMEOUT,
    DEFAULT_OTLP_AUTHORIZATION,
    DEFAULT_OTLP_ENDPOINT,
    DEFAULT_REVERSE_GRID_METER,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_SLAVE_ID,
    DOMAIN,
)
from .coordinator import SolisBleCoordinator

PLATFORMS: list[Platform] = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Solis S6 BLE from a config entry."""
    cfg = {**entry.data, **entry.options}
    coordinator = SolisBleCoordinator(
        hass=hass,
        address=cfg[CONF_ADDRESS],
        slave_id=cfg.get(CONF_SLAVE_ID, DEFAULT_SLAVE_ID),
        scan_interval=cfg.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        battery_energy_scale=cfg.get(
            CONF_BATTERY_ENERGY_SCALE, DEFAULT_BATTERY_ENERGY_SCALE
        ),
        reverse_grid_meter=cfg.get(
            CONF_REVERSE_GRID_METER, DEFAULT_REVERSE_GRID_METER
        ),
        connect_timeout=cfg.get(CONF_CONNECT_TIMEOUT, DEFAULT_CONNECT_TIMEOUT),
        connect_max_attempts=cfg.get(
            CONF_CONNECT_MAX_ATTEMPTS, DEFAULT_CONNECT_MAX_ATTEMPTS
        ),
        cmd_timeout=cfg.get(CONF_CMD_TIMEOUT, DEFAULT_CMD_TIMEOUT),
        cmd_retries=cfg.get(CONF_CMD_RETRIES, DEFAULT_CMD_RETRIES),
        otlp_endpoint=cfg.get(CONF_OTLP_ENDPOINT, DEFAULT_OTLP_ENDPOINT),
        otlp_authorization=cfg.get(
            CONF_OTLP_AUTHORIZATION, DEFAULT_OTLP_AUTHORIZATION
        ),
        inverter_name=entry.title,
    )
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coordinator: SolisBleCoordinator = hass.data[DOMAIN].pop(entry.entry_id)
        await coordinator.async_disconnect()
    return unload_ok
