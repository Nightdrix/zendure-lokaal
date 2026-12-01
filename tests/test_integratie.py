"""Integratietests: Home Assistant + nep-batterij + P1-meter in een gesloten lus."""

from __future__ import annotations

import itertools
import random
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.repairs import repairs_flow_manager
from homeassistant.components.repairs.issue_handler import async_process_repairs_platforms
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    mock_restore_cache,
    mock_restore_cache_with_extra_data,
)

from custom_components.zendure_lokaal.const import (
    CONF_HOST,
    CONF_MAX_CHARGE,
    CONF_MAX_DISCHARGE,
    CONF_P1_SENSOR,
    CONF_START_MODE,
    DOMAIN,
    SECTION_ADVANCED,
)
from custom_components.zendure_lokaal.coordinator import ZendureCoordinator
from custom_components.zendure_lokaal.regelaar import Regelprofiel

from .fake_zendure import FakeZendure

P1 = "sensor.p1_meter_vermogen"
ADVANCED = {
    "discharge_start": 100,
    "charge_start": 300,
    "discharge_margin": 10,
    "charge_margin": 50,
    "standby_minutes": 15,
    "interval": 5,
    "capacity": 0,
}


# Een echte meter schommelt altijd een paar watt; zo ziet de regeling ook hoe vaak hij ververst.
_TRILLING = itertools.cycle([0, 2, -1, 1, -2])


def zet_p1(hass: HomeAssistant, fake: FakeZendure) -> None:
    waarde = round(fake.p1) + next(_TRILLING)
    hass.states.async_set(P1, str(waarde), {"unit_of_measurement": "W", "device_class": "power"})


async def koppel(hass: HomeAssistant, host: str, fake: FakeZendure, start_mode: str = "smart") -> MockConfigEntry:
    zet_p1(hass, fake)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="SolarFlow 3000 Mix AC+",
        unique_id=fake.sn,
        data={CONF_HOST: host, CONF_START_MODE: start_mode},
        options={
            CONF_P1_SENSOR: P1,
            CONF_MAX_CHARGE: 2400,
            CONF_MAX_DISCHARGE: 2400,
            SECTION_ADVANCED: dict(ADVANCED),
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def eid(hass: HomeAssistant, platform: str, key: str, serial: str = FakeZendure().sn) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{serial}_{key}")
    assert entity_id, f"{platform}.{key} niet gevonden"
    return entity_id


async def draai(
    hass: HomeAssistant,
    fake: FakeZendure,
    coordinator: ZendureCoordinator,
    stappen: int,
    freezer: FrozenDateTimeFactory,
) -> list[float]:
    """Laat de wereld `stappen` x 5 seconden lopen. Geeft de P1-waarden terug."""
    meter: list[float] = []
    for _ in range(stappen):
        fake.step(5)
        freezer.tick(timedelta(seconds=5))
        zet_p1(hass, fake)
        await coordinator.async_refresh()
        await hass.async_block_till_done()
        meter.append(fake.p1)
    return meter


async def test_entiteiten(hass: HomeAssistant, fake: FakeZendure, fake_server: str) -> None:
    await koppel(hass, fake_server, fake)

    assert hass.states.get(eid(hass, "select", "operation")).state == "smart"
    assert hass.states.get(eid(hass, "sensor", "electric_level")).state == "50"
    assert hass.states.get(eid(hass, "number", "soc_set")).state == "100.0"
    assert hass.states.get(eid(hass, "number", "min_soc")).state == "10.0"
    assert hass.states.get(eid(hass, "sensor", "capacity")).state == "10.88"  # 8 kWh + AB3000 (2,88)
    assert hass.states.get(eid(hass, "switch", "pv_export")).state == "on"
    assert hass.states.get(eid(hass, "sensor", "temperature")).state == "25.0"
    assert hass.states.get(eid(hass, "sensor", "pack_soc", "BO4HMIXPACK0001")).state == "50"
    assert hass.states.get(eid(hass, "sensor", "pack_cell_delta", "BO4HMIXPACK0001")).state == "20"
    # Keuzes precies zoals de officiële integratie -> Energienerds-planner werkt ermee
    assert hass.states.get(eid(hass, "select", "operation")).attributes["options"] == [
        "off",
        "manual",
        "smart",
        "smart_discharging",
        "smart_charging",
        "store_solar",
    ]
    assert hass.states.get(eid(hass, "select", "ac_mode")).attributes["options"] == ["input", "output"]


async def test_nul_op_de_meter_ontladen(
    hass: HomeAssistant, fake: FakeZendure, fake_server: str, freezer: FrozenDateTimeFactory
) -> None:
    fake.house_load = 650
    entry = await koppel(hass, fake_server, fake)
    meter = await draai(hass, fake, entry.runtime_data, 6, freezer)

    assert fake.ac_mode == 2
    assert 600 <= fake.output_limit <= 650
    assert 0 <= meter[-1] <= 25, meter
    assert hass.states.get(eid(hass, "sensor", "status")).state == "discharging"


async def test_nul_op_de_meter_laden(
    hass: HomeAssistant, fake: FakeZendure, fake_server: str, freezer: FrozenDateTimeFactory
) -> None:
    fake.house_load = 400
    fake.house_solar = 2000  # 1600 W teruglevering
    entry = await koppel(hass, fake_server, fake)
    meter = await draai(hass, fake, entry.runtime_data, 16, freezer)

    assert fake.ac_mode == 1
    assert 1500 <= fake.input_limit <= 1600
    assert -80 <= meter[-1] <= 0, meter
    assert hass.states.get(eid(hass, "sensor", "status")).state == "charging"


async def test_volgt_wisselend_verbruik_zonder_te_pendelen(
    hass: HomeAssistant, fake: FakeZendure, fake_server: str, freezer: FrozenDateTimeFactory
) -> None:
    fake.house_load = 500
    entry = await koppel(hass, fake_server, fake)
    await draai(hass, fake, entry.runtime_data, 4, freezer)

    fake.house_load = 1800  # waterkoker aan
    meter = await draai(hass, fake, entry.runtime_data, 12, freezer)
    assert 0 <= meter[-1] <= 40, meter
    assert min(meter) >= -5, meter  # rustig erheen: niet doorschieten

    fake.house_load = 300  # waterkoker uit
    meter = await draai(hass, fake, entry.runtime_data, 12, freezer)
    assert -40 <= meter[-1] <= 40, meter

    # Stabiel verbruik: daarna geen onnodige schrijfacties meer
    fake.writes.clear()
    await draai(hass, fake, entry.runtime_data, 6, freezer)
    assert fake.writes == []


async def test_zonnepanelen_op_de_batterij(
    hass: HomeAssistant, fake: FakeZendure, fake_server: str, freezer: FrozenDateTimeFactory
) -> None:
    """3000 Mix met eigen panelen: zon dekt het huis, rest gaat de accu in."""
    fake.house_load = 300
    fake.solar = 900
    entry = await koppel(hass, fake_server, fake)
    meter = await draai(hass, fake, entry.runtime_data, 6, freezer)

    assert 0 <= meter[-1] <= 25, meter
    assert fake.pack_out > 500  # overschot van de panelen gaat de accu in
    assert fake.pack_in == 0  # accu hoeft niet te ontladen


async def test_slim_ontladen_laadt_niet(
    hass: HomeAssistant, fake: FakeZendure, fake_server: str, freezer: FrozenDateTimeFactory
) -> None:
    fake.house_solar = 2000
    entry = await koppel(hass, fake_server, fake)
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": eid(hass, "select", "operation"), "option": "smart_discharging"},
        blocking=True,
    )
    await draai(hass, fake, entry.runtime_data, 4, freezer)
    assert fake.input_limit == 0
    assert fake.grid_input == 0


async def test_uit_met_handmatige_knoppen_zoals_de_planner(
    hass: HomeAssistant, fake: FakeZendure, fake_server: str, freezer: FrozenDateTimeFactory
) -> None:
    """Planner 'Laden 500 W': modus uit, AC-modus invoer, laadvermogen 500."""
    fake.house_load = 800
    entry = await koppel(hass, fake_server, fake)
    await draai(hass, fake, entry.runtime_data, 3, freezer)
    assert fake.output_limit > 0

    await hass.services.async_call(
        "select", "select_option", {"entity_id": eid(hass, "select", "operation"), "option": "off"}, blocking=True
    )
    assert fake.output_limit == 0 and fake.input_limit == 0  # uitzetten stopt de batterij

    await hass.services.async_call(
        "select", "select_option", {"entity_id": eid(hass, "select", "ac_mode"), "option": "input"}, blocking=True
    )
    await hass.services.async_call(
        "number", "set_value", {"entity_id": eid(hass, "number", "input_limit"), "value": 500}, blocking=True
    )
    await draai(hass, fake, entry.runtime_data, 4, freezer)

    assert fake.ac_mode == 1
    assert fake.input_limit == 500  # regelaar blijft er in 'Uit' vanaf
    assert hass.states.get(eid(hass, "number", "input_limit")).state == "500.0"
    assert hass.states.get(eid(hass, "select", "ac_mode")).state == "input"

    await hass.services.async_call(
        "number", "set_value", {"entity_id": eid(hass, "number", "soc_set"), "value": 90}, blocking=True
    )
    assert fake.soc_set == 900


async def test_p1_weg_stopt_veilig_en_hervat(
    hass: HomeAssistant, fake: FakeZendure, fake_server: str, freezer: FrozenDateTimeFactory
) -> None:
    fake.house_load = 700
    entry = await koppel(hass, fake_server, fake)
    coordinator = entry.runtime_data
    await draai(hass, fake, coordinator, 3, freezer)
    assert fake.output_limit > 0

    hass.states.async_set(P1, "unavailable")
    for _ in range(14):
        freezer.tick(timedelta(seconds=5))
        await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert fake.output_limit == 0
    assert hass.states.get(eid(hass, "sensor", "status")).state == "p1_missing"
    issue_id = f"p1_missing_{entry.entry_id}"
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is not None

    await draai(hass, fake, coordinator, 3, freezer)
    assert fake.output_limit > 0
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None


async def test_stand_by_na_stilstand(
    hass: HomeAssistant, fake: FakeZendure, fake_server: str, freezer: FrozenDateTimeFactory
) -> None:
    fake.house_load = 50  # te weinig om te ontladen
    fake.smart_mode = 1
    entry = await koppel(hass, fake_server, fake)  # t = 0: stilstand begint
    for _ in range(2):
        freezer.tick(timedelta(minutes=5))
        await draai(hass, fake, entry.runtime_data, 1, freezer)
    freezer.tick(timedelta(minutes=4))
    await draai(hass, fake, entry.runtime_data, 1, freezer)
    assert fake.smart_mode == 1  # 14 minuten: nog niet
    freezer.tick(timedelta(minutes=1))
    await draai(hass, fake, entry.runtime_data, 1, freezer)
    assert fake.smart_mode == 0  # 15 minuten: stand-by
    assert hass.states.get(eid(hass, "sensor", "status")).state == "standby"

    # Verbruik stijgt: batterij wordt weer wakker
    fake.house_load = 600
    await draai(hass, fake, entry.runtime_data, 3, freezer)
    assert fake.smart_mode == 1 and fake.output_limit > 0


async def test_batterij_onbereikbaar(hass: HomeAssistant, fake: FakeZendure, fake_server: str) -> None:
    entry = await koppel(hass, fake_server, fake)
    fake.fail = True
    for _ in range(3):
        await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(eid(hass, "sensor", "electric_level")).state == "unavailable"

    fake.fail = False
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(eid(hass, "sensor", "electric_level")).state == "50"


async def test_modus_blijft_bewaard_na_herstart(hass: HomeAssistant, fake: FakeZendure, fake_server: str) -> None:
    mock_restore_cache(hass, [State("select.solarflow_3000_mix_ac_operation_mode", "smart_charging")])
    entry = await koppel(hass, fake_server, fake)
    assert entry.runtime_data.operation == "smart_charging"


async def test_uitschakelen_stopt_batterij(
    hass: HomeAssistant, fake: FakeZendure, fake_server: str, freezer: FrozenDateTimeFactory
) -> None:
    fake.house_load = 700
    entry = await koppel(hass, fake_server, fake)
    await draai(hass, fake, entry.runtime_data, 3, freezer)
    assert fake.output_limit > 0
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert fake.output_limit == 0


async def test_energietellers(
    hass: HomeAssistant, fake: FakeZendure, fake_server: str, freezer: FrozenDateTimeFactory
) -> None:
    fake.house_load = 1000
    entry = await koppel(hass, fake_server, fake)
    await draai(hass, fake, entry.runtime_data, 3, freezer)
    # 1 uur lang ~990 W naar huis
    await draai(hass, fake, entry.runtime_data, 720, freezer)
    value = float(hass.states.get(eid(hass, "sensor", "energy_home")).state)
    assert 0.95 <= value <= 1.05, value


async def test_nederlandse_namen_uit_handleiding(hass: HomeAssistant, fake: FakeZendure, fake_server: str) -> None:
    """De entity-id's die in README.md staan moeten echt zo heten in een Nederlandse HA."""
    hass.config.language = "nl"
    await koppel(hass, fake_server, fake)
    verwacht = {
        ("select", "operation"): "select.solarflow_3000_mix_ac_bedrijfsmodus",
        ("select", "ac_mode"): "select.solarflow_3000_mix_ac_ac_modus",
        ("select", "control_speed"): "select.solarflow_3000_mix_ac_regelsnelheid",
        ("number", "input_limit"): "number.solarflow_3000_mix_ac_laadvermogen",
        ("number", "output_limit"): "number.solarflow_3000_mix_ac_ontlaadvermogen",
        ("number", "soc_set"): "number.solarflow_3000_mix_ac_maximaal_laadniveau",
        ("number", "min_soc"): "number.solarflow_3000_mix_ac_minimaal_laadniveau",
        ("sensor", "status"): "sensor.solarflow_3000_mix_ac_status",
        ("sensor", "electric_level"): "sensor.solarflow_3000_mix_ac_laadniveau",
        ("sensor", "battery_power"): "sensor.solarflow_3000_mix_ac_accuvermogen_ontladen_laden",
        ("sensor", "p1_power"): "sensor.solarflow_3000_mix_ac_netvermogen_p1",
        ("sensor", "available_energy"): "sensor.solarflow_3000_mix_ac_beschikbare_energie",
    }
    for (platform, key), entity_id in verwacht.items():
        assert eid(hass, platform, key) == entity_id
    assert hass.states.get("select.solarflow_3000_mix_ac_bedrijfsmodus").state == "smart"


async def test_planner_knop_zonder_planner(hass: HomeAssistant, fake: FakeZendure, fake_server: str) -> None:
    from unittest.mock import patch

    from homeassistant.exceptions import HomeAssistantError
    from homeassistant.loader import IntegrationNotFound

    await koppel(hass, fake_server, fake)
    with (
        patch("custom_components.zendure_lokaal.button.async_get_integration", side_effect=IntegrationNotFound("x")),
        pytest.raises(HomeAssistantError) as err,
    ):
        await hass.services.async_call(
            "button", "press", {"entity_id": eid(hass, "button", "link_planner")}, blocking=True
        )
    assert err.value.translation_key == "planner_not_installed"


@pytest.mark.parametrize("unit,raw,expected", [("kW", "0.65", 650), ("W", "-1200", -1200)])
async def test_p1_eenheden(
    hass: HomeAssistant, fake: FakeZendure, fake_server: str, unit: str, raw: str, expected: float
) -> None:
    entry = await koppel(hass, fake_server, fake)
    hass.states.async_set(P1, raw, {"unit_of_measurement": unit})
    assert entry.runtime_data.read_p1() == pytest.approx(expected)


async def test_trage_p1_meter_schiet_niet_door(
    hass: HomeAssistant, fake: FakeZendure, fake_server: str, freezer: FrozenDateTimeFactory
) -> None:
    """P1 die maar eens per 5 s ververst (zoals HomeWizard in HA): geen doorschieten/pendelen."""
    fake.house_load = 300
    entry = await koppel(hass, fake_server, fake)
    coordinator = entry.runtime_data
    await draai(hass, fake, coordinator, 3, freezer)

    fake.house_load = 1500  # grote verbruiker aan
    meter: list[float] = []
    for stap in range(32):
        freezer.tick(timedelta(seconds=2.5))
        fake.step(2.5)
        if stap % 2 == 0:  # meter ververst maar om de 5 seconden
            zet_p1(hass, fake)
        await coordinator.async_refresh()  # tussendoor wél een poll van de batterij
        await hass.async_block_till_done()
        meter.append(fake.p1)

    # Nooit teruglevering door doorschieten, en netjes rond nul uitgekomen
    assert min(meter) >= -5, meter
    assert 0 <= meter[-1] <= 40, meter
    assert 1440 <= fake.output_limit <= 1500


async def test_regelsnelheid_kiezen(hass: HomeAssistant, fake: FakeZendure, fake_server: str) -> None:
    entry = await koppel(hass, fake_server, fake)
    speed = eid(hass, "select", "control_speed")
    state = hass.states.get(speed)
    assert state.state == "normal"  # standaard: Normaal
    assert state.attributes["options"] == ["calm", "normal", "fast", "direct", "custom"]

    await hass.services.async_call("select", "select_option", {"entity_id": speed, "option": "calm"}, blocking=True)
    assert entry.runtime_data.control_speed == "calm"
    assert hass.states.get(speed).state == "calm"


async def test_regelsnelheid_blijft_bewaard_na_herstart(
    hass: HomeAssistant, fake: FakeZendure, fake_server: str
) -> None:
    mock_restore_cache(hass, [State("select.solarflow_3000_mix_ac_control_speed", "fast")])
    entry = await koppel(hass, fake_server, fake)
    assert entry.runtime_data.control_speed == "fast"


async def zet_snelheid(coordinator: ZendureCoordinator, snelheid: str) -> None:
    """'oud' = de regeling van versie 1.0 nagebootst via Aangepast: alles ineens, 2 s wachten."""
    if snelheid == "oud":
        coordinator.custom_profiel = Regelprofiel(stap=1.0, max_stap=0, dode_zone=0, richting_pauze=0, reactietijd=1)
        snelheid = "custom"
    await coordinator.async_set_control_speed(snelheid)


def richtingwissels(writes: list[dict]) -> int:
    """Hoe vaak ging de batterij van laden naar ontladen of andersom?"""
    wissels, richting = 0, 0
    for w in writes:
        if w.get("acMode") == 2 and w.get("outputLimit", 0) > 0:
            nieuw = 1
        elif w.get("acMode") == 1 and w.get("inputLimit", 0) > 0:
            nieuw = -1
        else:
            continue
        if richting and nieuw != richting:
            wissels += 1
        richting = nieuw
    return wissels


async def per_seconde(
    hass: HomeAssistant,
    fake: FakeZendure,
    coordinator: ZendureCoordinator,
    seconden: int,
    freezer: FrozenDateTimeFactory,
    geschiedenis: list[float],
    p1_achter: int = 2,
    telegram: int = 1,
    ruis: float = 20,
    gemiddeld: bool = False,
) -> list[float]:
    """Wereld per seconde, elke 2 s bijsturen.

    De P1-meter loopt `p1_achter` s achter en heeft maar eens per `telegram` s een nieuwe
    waarde; Home Assistant meldt elke seconde de laatst bekende (dus soms oude) waarde.
    Het huisverbruik schommelt steeds een beetje (`ruis`), zoals in het echt.
    """
    meter: list[float] = []
    basis = fake.house_load
    for sec in range(seconden):
        fake.house_load = basis + random.Random(len(geschiedenis)).uniform(-ruis, ruis)
        fake.step(1)
        freezer.tick(timedelta(seconds=1))
        geschiedenis.append(fake.p1)
        if len(geschiedenis) % telegram == 0:
            eind = len(geschiedenis) - p1_achter
            if gemiddeld:  # meter geeft het gemiddelde over het afgelopen interval
                stuk = geschiedenis[max(0, eind - telegram) : max(1, eind)]
                waarde = str(round(sum(stuk) / len(stuk)))
            else:
                waarde = str(round(geschiedenis[max(0, eind - 1)]))
        else:
            waarde = hass.states.get(P1).state  # dezelfde oude waarde, opnieuw gemeld
        hass.states.async_set(P1, waarde, {"unit_of_measurement": "W", "device_class": "power"})
        if sec % 2 == 0:
            await coordinator.async_refresh()
        await hass.async_block_till_done()
        meter.append(fake.p1)
    fake.house_load = basis
    return meter


@pytest.mark.parametrize(("snelheid", "pendelt"), [("oud", True), ("normal", False), ("calm", False)])
async def test_trage_batterij_en_meter_pendelen(
    hass: HomeAssistant,
    fake: FakeZendure,
    fake_server: str,
    freezer: FrozenDateTimeFactory,
    snelheid: str,
    pendelt: bool,
) -> None:
    """Praktijk: batterij reageert pas na 3 s en de P1-meter loopt 2 s achter.

    Met de oude regeling (versie 1.0) gaat dat eindeloos heen en weer; met de
    regelsnelheid Normaal of Rustig komt hij netjes tot rust.
    """
    fake.vertraging = 3
    fake.house_load = 300
    entry = await koppel(hass, fake_server, fake)
    coordinator = entry.runtime_data
    await zet_snelheid(coordinator, snelheid)
    geschiedenis: list[float] = []
    await per_seconde(hass, fake, coordinator, 30, freezer, geschiedenis)

    fake.house_load = 1500  # grote verbruiker aan
    fake.writes.clear()
    meter = await per_seconde(hass, fake, coordinator, 150, freezer, geschiedenis)
    wissels = richtingwissels(fake.writes)
    kwaliteit = hass.states.get(eid(hass, "sensor", "control_quality"))
    if pendelt:
        assert wissels >= 3, (wissels, meter[-30:])
        assert kwaliteit.state == "oscillating", kwaliteit
    else:
        assert wissels == 0, (wissels, meter[-30:])
        assert all(-40 <= p <= 80 for p in meter[-40:]), meter[-40:]
        assert kwaliteit.state == "stable", kwaliteit


@pytest.mark.parametrize("snelheid", ["direct", "normal"])
async def test_p1_meter_met_maar_eens_per_10_seconden_een_nieuwe_waarde(
    hass: HomeAssistant,
    fake: FakeZendure,
    fake_server: str,
    freezer: FrozenDateTimeFactory,
    snelheid: str,
) -> None:
    """Oudere P1-meter (DSMR 4): elke 10 s een nieuwe waarde, maar Home Assistant meldt elke
    seconde de laatst bekende waarde opnieuw. Een opnieuw gemelde oude waarde mag niet als
    'vers' gelden, anders schiet de regeling door en gaat hij pendelen.
    """
    fake.vertraging = 3
    fake.house_load = 300
    entry = await koppel(hass, fake_server, fake)
    coordinator = entry.runtime_data
    await coordinator.async_set_control_speed(snelheid)
    geschiedenis: list[float] = []
    await per_seconde(hass, fake, coordinator, 30, freezer, geschiedenis, p1_achter=0, telegram=10)

    fake.house_load = 1500  # grote verbruiker aan
    fake.writes.clear()
    meter = await per_seconde(hass, fake, coordinator, 180, freezer, geschiedenis, p1_achter=0, telegram=10)
    assert 9 <= coordinator.meter_interval <= 11  # de regeling ziet zelf dat de meter traag is
    assert richtingwissels(fake.writes) == 0, (fake.writes, meter[-40:])
    assert all(-40 <= p <= 80 for p in meter[-40:]), meter[-40:]


async def test_regelkwaliteit_sensor(hass: HomeAssistant, fake: FakeZendure, fake_server: str) -> None:
    hass.config.language = "nl"
    await koppel(hass, fake_server, fake)
    sensor = eid(hass, "sensor", "control_quality")
    assert sensor == "sensor.solarflow_3000_mix_ac_regelkwaliteit"
    state = hass.states.get(sensor)
    assert state.attributes["options"] == ["stable", "oscillating", "limited", "idle", "inactive", "collecting"]
    assert state.attributes["control_speed"] == "normal"


async def test_pendelen_geeft_melding_en_een_klik_zet_hem_op_rustig(
    hass: HomeAssistant, fake: FakeZendure, fake_server: str, freezer: FrozenDateTimeFactory
) -> None:
    """Pendelt hij 10 minuten? Dan staat er onder Reparaties een melding die hem op Rustig zet."""
    fake.vertraging = 3
    fake.house_load = 1500
    entry = await koppel(hass, fake_server, fake)
    coordinator = entry.runtime_data
    await zet_snelheid(coordinator, "oud")  # de oude regeling: die pendelt hier
    issue_id = f"control_oscillating_{entry.entry_id}"
    geschiedenis: list[float] = []

    await per_seconde(hass, fake, coordinator, 300, freezer, geschiedenis)
    assert hass.states.get(eid(hass, "sensor", "control_quality")).state == "oscillating"
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None  # nog geen 10 minuten

    await per_seconde(hass, fake, coordinator, 360, freezer, geschiedenis)
    issue = ir.async_get(hass).async_get_issue(DOMAIN, issue_id)
    assert issue is not None and issue.is_fixable
    assert issue.translation_key == "control_oscillating"

    assert await async_setup_component(hass, "repairs", {})
    await async_process_repairs_platforms(hass)
    manager = repairs_flow_manager(hass)
    flow = await manager.async_init(DOMAIN, data={"issue_id": issue_id})
    assert flow["step_id"] == "confirm"
    result = await manager.async_configure(flow["flow_id"], {})
    await hass.async_block_till_done()
    assert result["type"] == "create_entry"

    assert coordinator.control_speed == "calm"
    assert hass.states.get(eid(hass, "select", "control_speed")).state == "calm"
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None

    # En daarna komt hij tot rust.
    fake.writes.clear()
    meter = await per_seconde(hass, fake, coordinator, 150, freezer, geschiedenis)
    assert all(-60 <= p <= 100 for p in meter[-40:]), meter[-40:]
    assert hass.states.get(eid(hass, "sensor", "control_quality")).state == "stable"


REGELWAARDEN_NL = {
    "control_step": ("number.solarflow_3000_mix_ac_regelstap", 50),
    "control_max_step": ("number.solarflow_3000_mix_ac_maximale_stap", 800),
    "control_deadband": ("number.solarflow_3000_mix_ac_dode_zone", 25),
    "control_reaction_time": ("number.solarflow_3000_mix_ac_reactietijd_batterij", 5),
    "control_direction_pause": ("number.solarflow_3000_mix_ac_pauze_bij_wisselen_laden_ontladen", 6),
}


async def test_schuifjes_voor_de_regeling(hass: HomeAssistant, fake: FakeZendure, fake_server: str) -> None:
    """Zelf instellen zoals in Omnibattery: schuifjes tonen de huidige waarden; aanpassen = Aangepast."""
    hass.config.language = "nl"
    entry = await koppel(hass, fake_server, fake)
    coordinator = entry.runtime_data
    for key, (entity_id, verwacht) in REGELWAARDEN_NL.items():
        assert eid(hass, "number", key) == entity_id
        assert float(hass.states.get(entity_id).state) == verwacht, entity_id

    # Regelstap naar 30 %: de regelsnelheid wordt "Aangepast", de rest blijft gelijk.
    await hass.services.async_call(
        "number", "set_value", {"entity_id": "number.solarflow_3000_mix_ac_regelstap", "value": 30}, blocking=True
    )
    assert coordinator.control_speed == "custom"
    assert hass.states.get("select.solarflow_3000_mix_ac_regelsnelheid").state == "custom"
    assert coordinator.profiel.stap == pytest.approx(0.3)
    assert coordinator.profiel.max_stap == 800
    await hass.services.async_call(
        "number", "set_value", {"entity_id": "number.solarflow_3000_mix_ac_maximale_stap", "value": 300}, blocking=True
    )
    assert coordinator.profiel.stap == pytest.approx(0.3)  # eerdere aanpassing blijft staan
    assert coordinator.profiel.max_stap == 300

    # Terug naar een vaste stand: de schuifjes laten die waarden zien.
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.solarflow_3000_mix_ac_regelsnelheid", "option": "calm"},
        blocking=True,
    )
    assert float(hass.states.get("number.solarflow_3000_mix_ac_regelstap").state) == 30  # Rustig: 30 %
    assert float(hass.states.get("number.solarflow_3000_mix_ac_maximale_stap").state) == 400


async def test_eigen_regelwaarden_blijven_bewaard(hass: HomeAssistant, fake: FakeZendure, fake_server: str) -> None:
    def getal(entity_id: str, waarde: float, eenheid: str, laag: float, hoog: float, stap: float) -> tuple:
        extra = {
            "native_value": waarde,
            "native_unit_of_measurement": eenheid,
            "native_min_value": laag,
            "native_max_value": hoog,
            "native_step": stap,
        }
        return State(entity_id, str(waarde)), extra

    mock_restore_cache_with_extra_data(
        hass,
        [
            (State("select.solarflow_3000_mix_ac_control_speed", "custom"), {}),
            getal("number.solarflow_3000_mix_ac_control_step", 20, "%", 5, 100, 5),
            getal("number.solarflow_3000_mix_ac_battery_reaction_time", 9, "s", 1, 30, 1),
        ],
    )
    entry = await koppel(hass, fake_server, fake)
    coordinator = entry.runtime_data
    assert coordinator.control_speed == "custom"
    assert coordinator.profiel.stap == pytest.approx(0.2)
    assert coordinator.profiel.reactietijd == 9


async def test_situatie_schoonvader_meter_elke_10_seconden(
    hass: HomeAssistant, fake: FakeZendure, fake_server: str, freezer: FrozenDateTimeFactory
) -> None:
    """Zoals gemeld: P1 elke 10 s (gemiddelde), batterij reageert pas na 6 s, kleine verstoring.

    Met 1.2 ging dat flipperen tussen -1 en +1,5 kW. Nu moet hij rustig blijven, ook na een
    korte verstoring.
    """
    fake.vertraging = 6
    fake.house_load = 900
    entry = await koppel(hass, fake_server, fake)
    coordinator = entry.runtime_data
    geschiedenis: list[float] = []
    instelling = {"p1_achter": 1, "telegram": 10, "gemiddeld": True}
    await per_seconde(hass, fake, coordinator, 120, freezer, geschiedenis, **instelling)

    fake.writes.clear()
    fake.house_load = 1150  # korte verstoring (stofzuiger)
    await per_seconde(hass, fake, coordinator, 4, freezer, geschiedenis, **instelling)
    fake.house_load = 900
    meter = await per_seconde(hass, fake, coordinator, 240, freezer, geschiedenis, **instelling)

    assert richtingwissels(fake.writes) == 0, fake.writes
    assert len(fake.writes) <= 12, fake.writes
    assert all(-60 <= p <= 80 for p in meter[-60:]), meter[-60:]
    assert hass.states.get(eid(hass, "sensor", "control_quality")).state != "oscillating"


def entiteiten_in(kaart: Any) -> Iterator[str]:
    """Alle entity-id's die ergens in een dashboard genoemd worden."""
    if isinstance(kaart, dict):
        for sleutel, waarde in kaart.items():
            if sleutel == "entity" and isinstance(waarde, str):
                yield waarde
            else:
                yield from entiteiten_in(waarde)
    elif isinstance(kaart, list):
        for waarde in kaart:
            yield from entiteiten_in(waarde)


@pytest.mark.parametrize("bestand", ["dashboard_voorbeeld.yaml", "dashboard_met_planner.yaml"])
async def test_voorbeeld_dashboards_kloppen(
    hass: HomeAssistant, fake: FakeZendure, fake_server: str, bestand: str
) -> None:
    """Elke kaart in de voorbeeld-dashboards wijst naar een entiteit die echt bestaat (Nederlandse namen)."""
    hass.config.language = "nl"
    await koppel(hass, fake_server, fake)
    dashboard = yaml.safe_load((Path(__file__).parents[1] / bestand).read_text(encoding="utf-8"))

    # Twee tabbladen: de batterij, en een tandwiel met de instellingen.
    assert [(v["path"], v["icon"]) for v in dashboard["views"]] == [
        ("thuisbatterij", "mdi:home-battery"),
        ("instellingen", "mdi:cog"),
    ]
    instellingen = set(entiteiten_in(dashboard["views"][1]))
    assert "select.solarflow_3000_mix_ac_regelsnelheid" in instellingen
    assert "number.solarflow_3000_mix_ac_regelstap" in instellingen

    ids = set(entiteiten_in(dashboard))
    assert len(ids) > 20
    ontbreekt = sorted(i for i in ids if hass.states.get(i) is None)
    assert not ontbreekt, ontbreekt


async def test_apparaatpagina_blijft_overzichtelijk(hass: HomeAssistant, fake: FakeZendure, fake_server: str) -> None:
    """Interne en tel-sensoren staan onder Diagnostisch, zodat Configuratie hoger op de pagina staat."""
    entry = await koppel(hass, fake_server, fake)
    registry = er.async_get(hass)
    for key in ("target_power", "temperature", "energy_charged", "energy_discharged", "energy_home", "energy_grid"):
        assert registry.async_get(eid(hass, "sensor", key)).entity_category is EntityCategory.DIAGNOSTIC, key
    for key in ("electric_level", "status", "control_quality", "battery_power"):
        assert registry.async_get(eid(hass, "sensor", key)).entity_category is None, key

    batterij = registry.async_get(eid(hass, "sensor", "electric_level")).device_id
    sensoren = [
        e.entity_id
        for e in er.async_entries_for_config_entry(registry, entry.entry_id)
        if e.domain in ("sensor", "binary_sensor")
        and e.device_id == batterij
        and e.entity_category is None
        and not e.disabled
    ]
    assert len(sensoren) <= 14, sensoren


async def test_afwijking_van_de_meter(
    hass: HomeAssistant, fake: FakeZendure, fake_server: str, freezer: FrozenDateTimeFactory
) -> None:
    """Diagnose: gemiddelde en grootste afwijking van de meter over de laatste 5 minuten."""
    hass.config.language = "nl"
    fake.house_load = 900
    entry = await koppel(hass, fake_server, fake)
    coordinator = entry.runtime_data
    gemiddeld = "sensor.solarflow_3000_mix_ac_gemiddelde_afwijking"
    grootste = "sensor.solarflow_3000_mix_ac_grootste_afwijking"
    registry = er.async_get(hass)
    for entity_id in (gemiddeld, grootste):
        assert registry.async_get(entity_id).entity_category is EntityCategory.DIAGNOSTIC
        assert hass.states.get(entity_id).attributes["unit_of_measurement"] == "W"

    geschiedenis: list[float] = []
    await per_seconde(hass, fake, coordinator, 60, freezer, geschiedenis)
    fake.house_load = 1500  # waterkoker aan: even een flinke afwijking
    await per_seconde(hass, fake, coordinator, 30, freezer, geschiedenis)
    assert float(hass.states.get(grootste).state) >= 400
    await per_seconde(hass, fake, coordinator, 360, freezer, geschiedenis)
    # Vijf minuten later is dat vergeten en regelt hij rustig rond nul.
    gem, max_ = float(hass.states.get(gemiddeld).state), float(hass.states.get(grootste).state)
    assert 0 <= gem <= max_
    assert gem <= 50
    assert max_ <= 150

    # Meer verbruik dan de batterij kan leveren: dat telt niet als afwijking.
    fake.house_load = fake.discharge_max + 1500
    await per_seconde(hass, fake, coordinator, 360, freezer, geschiedenis)
    assert hass.states.get(eid(hass, "sensor", "control_quality")).state == "limited"
    assert hass.states.get(grootste).state == "unknown"

    # Andere regelsnelheid: opnieuw meten.
    fake.house_load = 900
    await per_seconde(hass, fake, coordinator, 120, freezer, geschiedenis)
    assert hass.states.get(gemiddeld).state != "unknown"
    await coordinator.async_set_control_speed("calm")
    await hass.async_block_till_done()
    assert hass.states.get(gemiddeld).state == "unknown"


async def test_instellingen_tonen_hun_getal(hass: HomeAssistant, fake: FakeZendure, fake_server: str) -> None:
    """Invulvak in plaats van schuifje: dan verbergt Home Assistant het getal niet in een smalle kolom."""
    await koppel(hass, fake_server, fake)
    for key in ("control_step", "control_max_step", "control_deadband", "control_reaction_time",
                "control_direction_pause", "soc_set", "min_soc"):
        assert hass.states.get(eid(hass, "number", key)).attributes["mode"] == "box", key


async def test_rendement_week_en_totaal(
    hass: HomeAssistant, fake: FakeZendure, fake_server: str, freezer: FrozenDateTimeFactory
) -> None:
    """Laden en weer ontladen: het rendement klopt met de nep-batterij (95 % heen, 95 % terug)."""
    hass.config.language = "nl"
    entry = await koppel(hass, fake_server, fake)
    coordinator = entry.runtime_data
    week = "sensor.solarflow_3000_mix_ac_rendement_7_dagen"
    totaal = "sensor.solarflow_3000_mix_ac_rendement_totaal"
    assert hass.states.get(week).state == "unknown"  # nog niets door de batterij gegaan

    async def uren(aantal: float) -> None:
        for _ in range(round(aantal * 60)):
            fake.step(60)
            freezer.tick(timedelta(seconds=60))
            zet_p1(hass, fake)
            await coordinator.async_refresh()
            await hass.async_block_till_done()

    await coordinator.async_set_operation("manual")
    await coordinator.async_set_manual_power(-1000)  # laden
    await uren(3)
    await coordinator.async_set_manual_power(1000)  # ontladen
    await uren(1.5)
    # Halverwege: wat nog in de accu zit telt mee.
    assert float(hass.states.get(week).state) == pytest.approx(90.25, abs=1)
    await uren(1.5)
    assert float(hass.states.get(week).state) == pytest.approx(90.25, abs=1)
    state = hass.states.get(totaal)
    assert float(state.state) == pytest.approx(90.25, abs=1)
    assert state.attributes["energy_in"] == pytest.approx(3, abs=0.1)
    assert state.attributes["since"]
    assert er.async_get(hass).async_get(totaal).entity_category is EntityCategory.DIAGNOSTIC

    # Na een herstart is het er nog.
    voor = hass.states.get(totaal).state
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(totaal).state == voor

