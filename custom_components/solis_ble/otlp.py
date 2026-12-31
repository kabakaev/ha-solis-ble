"""Lightweight OTLP/HTTP JSON metrics exporter for Solis S6 BLE."""

from __future__ import annotations

import logging
import time
from typing import Any

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
_TIMEOUT = aiohttp.ClientTimeout(total=5)


def build_otlp_payload(
    data: dict[str, Any],
    *,
    address: str,
    name: str,
    model_code: str | None = None,
    timestamp_ns: int | None = None,
) -> dict[str, Any]:
    """Build an OTLP/HTTP JSON resourceMetrics payload from coordinator data."""
    from .sensor import SENSORS  # noqa: PLC0415

    ts = str(timestamp_ns if timestamp_ns is not None else time.time_ns())
    metrics: list[dict[str, Any]] = []

    for desc in SENSORS:
        value = data.get(desc.key)
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            continue

        point: dict[str, Any] = {
            "timeUnixNano": ts,
            "asDouble": float(value),
        }
        metric: dict[str, Any] = {
            "name": f"{DOMAIN}_{desc.key}",
            "unit": str(desc.native_unit_of_measurement or ""),
            "gauge": {"dataPoints": [point]},
        }
        metrics.append(metric)

    resource_attrs: list[dict[str, Any]] = [
        {"key": "service.name", "value": {"stringValue": DOMAIN}},
        {"key": "inverter.address", "value": {"stringValue": address}},
        {"key": "inverter.name", "value": {"stringValue": name}},
    ]
    if model_code:
        resource_attrs.append(
            {"key": "inverter.model_code", "value": {"stringValue": model_code}}
        )

    return {
        "resourceMetrics": [
            {
                "resource": {"attributes": resource_attrs},
                "scopeMetrics": [
                    {
                        "scope": {"name": DOMAIN},
                        "metrics": metrics,
                    }
                ],
            }
        ]
    }


async def async_export_otlp(
    hass: HomeAssistant,
    endpoint: str,
    authorization: str,
    data: dict[str, Any],
    *,
    address: str,
    name: str,
) -> None:
    """POST one poll readout as OTLP/HTTP JSON metrics without raising on transient errors."""
    if not endpoint:
        return

    payload = build_otlp_payload(
        data,
        address=address,
        name=name,
        model_code=data.get("model_code"),
    )
    if not payload["resourceMetrics"][0]["scopeMetrics"][0]["metrics"]:
        return

    headers = {"Content-Type": "application/json"}
    if authorization:
        headers["Authorization"] = authorization

    session = async_get_clientsession(hass)
    try:
        async with session.post(
            endpoint,
            json=payload,
            headers=headers,
            timeout=_TIMEOUT,
        ) as resp:
            if resp.status >= 400:
                body = (await resp.text())[:200]
                _LOGGER.warning(
                    "OTLP export to %s failed with HTTP %s: %s",
                    endpoint,
                    resp.status,
                    body,
                )
    except (aiohttp.ClientError, TimeoutError, OSError) as err:
        _LOGGER.warning("OTLP export to %s failed: %s", endpoint, err)
