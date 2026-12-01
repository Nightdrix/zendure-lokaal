"""Diagnose-download (handig bij hulpvragen)."""

from __future__ import annotations

import dataclasses
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .coordinator import ZendureConfigEntry

TO_REDACT = {"sn", "serial", "host", "ip", "wifiName", "ssid", "mac"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ZendureConfigEntry) -> dict[str, Any]:
    coordinator = entry.runtime_data
    return {
        "settings": async_redact_data(coordinator.settings, TO_REDACT),
        "operation": coordinator.operation,
        "control_speed": coordinator.control_speed,
        "control_quality": coordinator.quality,
        "control_profile": dataclasses.asdict(coordinator.profiel),
        "meter_interval": coordinator.meter_interval,
        "wait_time": coordinator.wachttijd,
        "reversals_per_minute": coordinator.kwaliteit.omkeringen_per_minuut,
        "average_deviation": coordinator.kwaliteit.gemiddelde_afwijking,
        "deviation_average_5min": coordinator.afwijking("gemiddeld"),
        "deviation_max_5min": coordinator.afwijking("grootste"),
        "efficiency": coordinator.rendement.naar_dict(),
        "status": coordinator.status,
        "wish": coordinator.wish,
        "target": coordinator.target,
        "p1": coordinator.p1_value,
        "report": async_redact_data(coordinator.data.raw if coordinator.data else {}, TO_REDACT),
    }
