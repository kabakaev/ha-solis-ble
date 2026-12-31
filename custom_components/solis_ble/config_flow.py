"""Config flow and options flow for the Solis S6 BLE integration."""

from __future__ import annotations

import re
from typing import Any

import voluptuous as vol

from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import callback

from .const import (
    BATTERY_ENERGY_SCALES,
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
    DEFAULT_NAME,
    DEFAULT_OTLP_AUTHORIZATION,
    DEFAULT_OTLP_ENDPOINT,
    DEFAULT_REVERSE_GRID_METER,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_SLAVE_ID,
    DOMAIN,
)


_MAC_RE = re.compile(r"^[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}$")


def _normalize_mac(address: str) -> str | None:
    cleaned = address.strip().replace("-", ":").upper()
    if _MAC_RE.match(cleaned):
        return cleaned
    return None


def _options_schema(defaults: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Optional(
                CONF_SLAVE_ID, default=defaults.get(CONF_SLAVE_ID, DEFAULT_SLAVE_ID)
            ): vol.All(vol.Coerce(int), vol.Range(min=1, max=247)),
            vol.Optional(
                CONF_SCAN_INTERVAL,
                default=defaults.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            ): vol.All(vol.Coerce(int), vol.Range(min=10, max=600)),
            vol.Optional(
                CONF_BATTERY_ENERGY_SCALE,
                default=defaults.get(
                    CONF_BATTERY_ENERGY_SCALE, DEFAULT_BATTERY_ENERGY_SCALE
                ),
            ): vol.In(list(BATTERY_ENERGY_SCALES.keys())),
            vol.Optional(
                CONF_REVERSE_GRID_METER,
                default=defaults.get(
                    CONF_REVERSE_GRID_METER, DEFAULT_REVERSE_GRID_METER
                ),
            ): bool,
            vol.Optional(
                CONF_CONNECT_TIMEOUT,
                default=defaults.get(CONF_CONNECT_TIMEOUT, DEFAULT_CONNECT_TIMEOUT),
            ): vol.All(vol.Coerce(int), vol.Range(min=10, max=120)),
            vol.Optional(
                CONF_CONNECT_MAX_ATTEMPTS,
                default=defaults.get(
                    CONF_CONNECT_MAX_ATTEMPTS, DEFAULT_CONNECT_MAX_ATTEMPTS
                ),
            ): vol.All(vol.Coerce(int), vol.Range(min=1, max=10)),
            vol.Optional(
                CONF_CMD_TIMEOUT,
                default=defaults.get(CONF_CMD_TIMEOUT, DEFAULT_CMD_TIMEOUT),
            ): vol.All(vol.Coerce(int), vol.Range(min=2, max=60)),
            vol.Optional(
                CONF_CMD_RETRIES,
                default=defaults.get(CONF_CMD_RETRIES, DEFAULT_CMD_RETRIES),
            ): vol.All(vol.Coerce(int), vol.Range(min=0, max=5)),
            vol.Optional(
                CONF_OTLP_ENDPOINT,
                default=defaults.get(CONF_OTLP_ENDPOINT, DEFAULT_OTLP_ENDPOINT),
            ): str,
            vol.Optional(
                CONF_OTLP_AUTHORIZATION,
                default=defaults.get(
                    CONF_OTLP_AUTHORIZATION, DEFAULT_OTLP_AUTHORIZATION
                ),
            ): str,
        }
    )


class SolisBleConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Solis S6 BLE."""

    VERSION = 1

    def __init__(self) -> None:
        self._discovery_info: BluetoothServiceInfoBleak | None = None

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow handler."""
        return SolisBleOptionsFlow(config_entry)

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        """Handle Bluetooth auto-discovery."""
        await self.async_set_unique_id(discovery_info.address.upper())
        self._abort_if_unique_id_configured()
        self._discovery_info = discovery_info
        self.context["title_placeholders"] = {
            "name": discovery_info.name or discovery_info.address
        }
        return await self.async_step_bluetooth_confirm()

    async def async_step_bluetooth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm Bluetooth discovery."""
        assert self._discovery_info is not None
        if user_input is not None:
            name = user_input.get(CONF_NAME) or self._discovery_info.name or DEFAULT_NAME
            return self.async_create_entry(
                title=name,
                data={
                    CONF_NAME: name,
                    CONF_ADDRESS: self._discovery_info.address.upper(),
                    **{k: v for k, v in user_input.items() if k != CONF_NAME},
                },
            )

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_NAME,
                    default=self._discovery_info.name or DEFAULT_NAME,
                ): str,
            }
        ).extend(_options_schema({}).schema)
        return self.async_show_form(
            step_id="bluetooth_confirm",
            data_schema=schema,
            description_placeholders={
                "name": self._discovery_info.name or self._discovery_info.address
            },
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle manual setup."""
        errors: dict[str, str] = {}
        if user_input is not None:
            address = _normalize_mac(user_input[CONF_ADDRESS])
            if address is None:
                errors[CONF_ADDRESS] = "invalid_address"
            else:
                await self.async_set_unique_id(address)
                self._abort_if_unique_id_configured()
                name = user_input.get(CONF_NAME, DEFAULT_NAME)
                return self.async_create_entry(
                    title=name,
                    data={
                        CONF_NAME: name,
                        CONF_ADDRESS: address,
                        **{
                            k: v
                            for k, v in user_input.items()
                            if k not in (CONF_NAME, CONF_ADDRESS)
                        },
                    },
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=DEFAULT_NAME): str,
                vol.Required(CONF_ADDRESS): str,
            }
        ).extend(_options_schema({}).schema)
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)


class SolisBleOptionsFlow(OptionsFlow):
    """Handle options flow for Solis S6 BLE."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._config_entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage integration options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        merged = {**self._config_entry.data, **self._config_entry.options}
        return self.async_show_form(
            step_id="init",
            data_schema=_options_schema(merged),
        )
