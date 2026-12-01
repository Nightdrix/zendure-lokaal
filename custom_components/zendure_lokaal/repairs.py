"""Reparaties: met één klik de regelsnelheid op Rustig zetten als de batterij pendelt."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant import data_entry_flow
from homeassistant.components.repairs import RepairsFlow
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from .const import SPEED_CALM


class RustigerFlow(RepairsFlow):
    """Zet de regelsnelheid op Rustig."""

    def __init__(self, entry_id: str | None) -> None:
        self.entry_id = entry_id

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> data_entry_flow.FlowResult:
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> data_entry_flow.FlowResult:
        if user_input is not None:
            entry = self.hass.config_entries.async_get_entry(self.entry_id or "")
            if entry is not None and entry.state is ConfigEntryState.LOADED:
                await entry.runtime_data.async_set_control_speed(SPEED_CALM)
            return self.async_create_entry(data={})
        return self.async_show_form(step_id="confirm", data_schema=vol.Schema({}))


async def async_create_fix_flow(
    hass: HomeAssistant,
    issue_id: str,
    data: dict[str, str | int | float | None] | None,
) -> RepairsFlow:
    entry_id = data.get("entry_id") if data else None
    return RustigerFlow(str(entry_id) if entry_id else None)
