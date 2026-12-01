"""Coördinator: leest de batterij uit en stuurt hem bij."""

from __future__ import annotations

import itertools
import logging
import statistics
from collections import deque
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import ZendureClient, ZendureError
from .const import (
    AUTO_MODES,
    CONF_CAPACITY,
    CONF_CHARGE_MARGIN,
    CONF_CHARGE_START,
    CONF_DISCHARGE_MARGIN,
    CONF_DISCHARGE_START,
    CONF_INTERVAL,
    CONF_MAX_CHARGE,
    CONF_MAX_DISCHARGE,
    CONF_P1_EXPORT_SENSOR,
    CONF_P1_INVERT,
    CONF_P1_SENSOR,
    CONF_STANDBY_MINUTES,
    CONF_START_MODE,
    CONTROL_SPEEDS,
    DEFAULT_CAPACITY,
    DEFAULT_CHARGE_MARGIN,
    DEFAULT_CHARGE_START,
    DEFAULT_CONTROL_SPEED,
    DEFAULT_DISCHARGE_MARGIN,
    DEFAULT_DISCHARGE_START,
    DEFAULT_INTERVAL,
    DEFAULT_MAX_POWER,
    DEFAULT_STANDBY_MINUTES,
    DOMAIN,
    ISSUE_HEMS_ACTIVE,
    ISSUE_OSCILLATING,
    ISSUE_OSCILLATING_CALM,
    ISSUE_P1_MISSING,
    MAX_FAILED_POLLS,
    MODE_MANUAL,
    MODE_OFF,
    MODE_SMART,
    OSCILLATING_ISSUE_MINUTES,
    P1_MAX_WAIT_SECONDS,
    P1_STALE_SECONDS,
    P1_TIMEOUT_SECONDS,
    QUALITY_COLLECTING,
    QUALITY_IDLE,
    QUALITY_INACTIVE,
    QUALITY_LIMITED,
    QUALITY_OSCILLATING,
    QUALITY_STABLE,
    REFRESH_COOLDOWN_SECONDS,
    SECTION_ADVANCED,
    SPEED_CALM,
    SPEED_CUSTOM,
    SPEED_NORMAL,
    STATUS_CALIBRATING,
    STATUS_CHARGING,
    STATUS_DISCHARGING,
    STATUS_EMPTY,
    STATUS_FULL,
    STATUS_IDLE,
    STATUS_P1_MISSING,
    STATUS_STANDBY,
)
from .models import ZendureData
from .regelaar import (
    REGELPROFIELEN,
    STANDBY_OPDRACHT,
    Afwijkingen,
    Meting,
    RegelInstellingen,
    Regelkwaliteit,
    Regelprofiel,
    afvlakken,
    bereken_doel,
    grenzen,
    huidige_opdracht,
    moet_schrijven,
    opdracht,
)
from .rendement import Rendement, Teller

_LOGGER = logging.getLogger(__name__)

type ZendureConfigEntry = ConfigEntry[ZendureCoordinator]


RENDEMENT_BEWAAR_SECONDS = 300


def rendement_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    return Store(hass, 1, f"{DOMAIN}.{entry_id}.rendement")


def entry_settings(entry: ConfigEntry) -> dict[str, Any]:
    """Alle instellingen van een config entry, plat (zonder secties)."""
    merged: dict[str, Any] = {**entry.data, **entry.options}
    advanced = merged.pop(SECTION_ADVANCED, None)
    if isinstance(advanced, dict):
        merged.update(advanced)
    return merged


class ZendureCoordinator(DataUpdateCoordinator[ZendureData]):
    """Leest elke paar seconden de batterij uit en regelt hem bij."""

    config_entry: ZendureConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ZendureConfigEntry, client: ZendureClient) -> None:
        self.settings = entry_settings(entry)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=timedelta(seconds=int(self.settings.get(CONF_INTERVAL, DEFAULT_INTERVAL))),
            always_update=True,
            request_refresh_debouncer=Debouncer(hass, _LOGGER, cooldown=REFRESH_COOLDOWN_SECONDS, immediate=True),
        )
        self.client = client
        # Rendement (7 dagen en totaal); bewaard in .storage, zodat het een herstart overleeft.
        self.rendement = Rendement()
        self._rendement_store: Store[dict[str, Any]] = rendement_store(hass, entry.entry_id)
        # None = nog niet hersteld na een herstart; dan sturen we nog niets aan.
        self.operation: str | None = None
        self.start_mode: str = self.settings.get(CONF_START_MODE, MODE_SMART)
        self.manual_power: float = 0
        self.control_speed: str = DEFAULT_CONTROL_SPEED
        self.target: int = 0
        self.wish: int = 0  # wat de regelaar zou willen, vóór het afvlakken
        self.status: str = STATUS_IDLE
        self.p1_value: float | None = None
        self._failed = 0
        self._p1_missing_since: datetime | None = None
        self._p1_stopped = False
        self._idle_since: datetime | None = None
        self._last_control_write: datetime | None = None
        # Wanneer de batterij voor het laatst stopte, en uit welke richting (+1/-1).
        self._stopped: tuple[datetime, int] | None = None
        # Regelkwaliteit: pendelt de batterij?
        self.kwaliteit = Regelkwaliteit()
        # Afwijking van de meter (gemiddeld en grootste, laatste 5 minuten) voor de diagnose.
        self.afwijkingen = Afwijkingen()
        self._richtpunt: float = 0.0
        # Eigen regelwaarden (Regelsnelheid: Aangepast); begint als kopie van Normaal.
        self.custom_profiel: Regelprofiel = REGELPROFIELEN[SPEED_NORMAL]
        # Wanneer de meter de laatste keren een nieuwe waarde gaf (om zijn interval te meten).
        self._p1_tijden: deque[datetime] = deque(maxlen=12)
        self._toestand: str = QUALITY_INACTIVE
        self._pendelt_sinds: datetime | None = None
        self._rustig_sinds: datetime | None = None
        self._pendel_melding = False

    # ------------------------------------------------------------------ helpers
    @property
    def serial(self) -> str:
        return self.data.serial if self.data else (self.config_entry.unique_id or "")

    @property
    def capacity_kwh(self) -> float:
        override = float(self.settings.get(CONF_CAPACITY, DEFAULT_CAPACITY) or 0)
        if override > 0:
            return override
        return self.data.capacity_kwh if self.data else 0.0

    @property
    def profiel(self) -> Regelprofiel:
        if self.control_speed == SPEED_CUSTOM:
            return self.custom_profiel
        return REGELPROFIELEN.get(self.control_speed, REGELPROFIELEN[SPEED_NORMAL])

    @property
    def meter_interval(self) -> float:
        """Hoe vaak de P1-meter een nieuwe waarde geeft (s), gemeten (mediaan)."""
        tijden = list(self._p1_tijden)
        if len(tijden) < 4:
            return 1.0
        stappen = [(b - a).total_seconds() for a, b in itertools.pairwise(tijden)]
        return min(30.0, max(0.5, statistics.median(stappen)))

    @property
    def wachttijd(self) -> float:
        """Na een bijsturing zo lang wachten: batterij-reactietijd + één meterinterval."""
        return self.profiel.reactietijd + self.meter_interval

    def regel_instellingen(self, data: ZendureData) -> RegelInstellingen:
        s = self.settings
        return RegelInstellingen(
            max_charge=min(int(s.get(CONF_MAX_CHARGE, DEFAULT_MAX_POWER)), data.max_charge_limit),
            max_discharge=min(int(s.get(CONF_MAX_DISCHARGE, DEFAULT_MAX_POWER)), data.max_discharge_limit),
            charge_start=int(s.get(CONF_CHARGE_START, DEFAULT_CHARGE_START)),
            discharge_start=int(s.get(CONF_DISCHARGE_START, DEFAULT_DISCHARGE_START)),
            charge_margin=int(s.get(CONF_CHARGE_MARGIN, DEFAULT_CHARGE_MARGIN)),
            discharge_margin=int(s.get(CONF_DISCHARGE_MARGIN, DEFAULT_DISCHARGE_MARGIN)),
        )

    def _sensor_watt(self, entity_id: str | None) -> tuple[float, datetime, datetime] | None:
        """Vermogenssensor in watt, met wanneer de waarde veranderde en wanneer hij voor het laatst
        binnenkwam. None als hij niet bruikbaar is."""
        if not entity_id:
            return None
        state = self.hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE, ""):
            return None
        try:
            value = float(state.state)
        except ValueError:
            return None
        reported = getattr(state, "last_reported", None) or state.last_updated
        if (dt_util.utcnow() - reported).total_seconds() > P1_STALE_SECONDS:
            return None
        unit = str(state.attributes.get("unit_of_measurement") or "W").strip()
        if unit.lower() == "kw":
            value *= 1000
        return value, state.last_changed, reported

    def _read_p1_timed(self) -> tuple[float, datetime] | None:
        """Netvermogen in watt (+ = afname, - = teruglevering) en vanaf wanneer het zeker klopt.

        Veel P1-meters hebben maar eens per 10 s een nieuwe waarde, terwijl Home Assistant ze
        vaker uitleest: dan komt dezelfde (oude) waarde steeds opnieuw binnen. Wat telt is dus
        wanneer de waarde écht veranderde. Blijft hij langer dan één meterinterval gelijk, dan
        is hij intussen door een nieuwe meting bevestigd en klopt hij ook nu nog.
        """
        reading = self._sensor_watt(self.settings.get(CONF_P1_SENSOR))
        if reading is None:
            return None
        value, changed, reported = reading
        if export_sensor := self.settings.get(CONF_P1_EXPORT_SENSOR):
            export = self._sensor_watt(export_sensor)
            if export is None:
                return None
            value -= abs(export[0])
            # Eén van de twee staat meestal stil op 0: de nieuwste verandering telt.
            changed = max(changed, export[1])
            reported = min(reported, export[2])
        if self.settings.get(CONF_P1_INVERT):
            value = -value
        bevestigd = reported - timedelta(seconds=self.meter_interval)
        return value, max(changed, bevestigd)

    def read_p1(self) -> float | None:
        """Netvermogen in watt: + = afname, - = teruglevering."""
        reading = self._read_p1_timed()
        return None if reading is None else reading[0]

    def p1_entities(self) -> list[str]:
        return [e for e in (self.settings.get(CONF_P1_SENSOR), self.settings.get(CONF_P1_EXPORT_SENSOR)) if e]

    @callback
    def async_p1_changed(self, event: Event[EventStateChangedData]) -> None:
        """Nieuwe meterstand: meteen bijsturen (max. eens per paar seconden)."""
        new_state = event.data.get("new_state")
        if new_state is not None and (not self._p1_tijden or new_state.last_changed > self._p1_tijden[-1]):
            self._p1_tijden.append(new_state.last_changed)
        self._meet_afwijking()
        if self.operation in (None, MODE_OFF, MODE_MANUAL):
            return
        self.hass.async_create_task(self.async_request_refresh())

    async def _async_write(self, data: ZendureData | None, properties: dict[str, Any]) -> None:
        await self.client.async_write(properties)
        if data is not None:
            data.apply_write(properties)

    # ---------------------------------------------------------------- polling
    async def _async_update_data(self) -> ZendureData:
        try:
            report = await self.client.async_get_report()
        except ZendureError as err:
            self._failed += 1
            if self.data is not None and self._failed < MAX_FAILED_POLLS:
                _LOGGER.debug("Batterij antwoordde niet (%s keer): %s", self._failed, err)
                return self.data
            raise UpdateFailed(f"Kan de batterij op {self.client.host} niet bereiken: {err}") from err

        self._failed = 0
        data = ZendureData.from_report(report)
        self._meet_rendement(data)
        try:
            await self._async_regel(data)
        except ZendureError as err:
            _LOGGER.warning("Bijsturen van de batterij mislukt: %s", err)
        self.status = self._bepaal_status(data)
        self._check_hems(data)
        return data

    # -------------------------------------------------------------- rendement
    async def async_laad_rendement(self) -> None:
        self.rendement = Rendement.van_dict(await self._rendement_store.async_load())

    async def async_bewaar_rendement(self) -> None:
        await self._rendement_store.async_save(self.rendement.naar_dict())

    def _meet_rendement(self, data: ZendureData) -> None:
        """Elke uitlezing: wat ging erin (net + zon), wat eruit (huis + off-grid), wat in de accu."""
        off_grid = data.get("gridOffPower")  # + = stopcontact levert, - = er komt iets binnen
        erin = data.grid_input + data.solar_power + max(0.0, -off_grid)
        eruit = data.home_output + max(0.0, off_grid)
        nu = dt_util.now()
        self.rendement.meet(erin, eruit, data.charge_power - data.discharge_power, nu.timestamp(), nu.date())
        self._rendement_store.async_delay_save(self.rendement.naar_dict, RENDEMENT_BEWAAR_SECONDS)

    def rendement_teller(self, periode: str) -> Teller:
        """'week' = de laatste 7 dagen, anders alles sinds het begin."""
        if periode == "week":
            return self.rendement.week(dt_util.now().date())
        return self.rendement.totaal

    # ---------------------------------------------------------------- regelen
    async def _async_regel(self, data: ZendureData) -> None:
        now = dt_util.utcnow()
        mode = self.operation

        if mode is None:
            # Bedrijfsmodus is nog niet hersteld (net opgestart): nog niets doen.
            return

        if mode not in AUTO_MODES:
            self._toestand = QUALITY_INACTIVE

        if mode == MODE_OFF:
            # Uit: niets automatisch. Handmatige knoppen (en de planner) sturen direct.
            self.target = huidige_opdracht(data.ac_mode, data.input_limit, data.output_limit)
            self.p1_value = self.read_p1()
            await self._async_standby(data, now)
            return

        reading = self._read_p1_timed()
        p1 = None if reading is None else reading[0]
        self.p1_value = p1
        if reading is None and mode != MODE_MANUAL:
            self._toestand = QUALITY_INACTIVE
            await self._async_p1_missing(data, now)
            return
        if self._p1_missing_since is not None:
            self._p1_missing_since = None
            self._p1_stopped = False
            ir.async_delete_issue(self.hass, DOMAIN, self._issue_id(ISSUE_P1_MISSING))
            _LOGGER.info("P1-meter is weer beschikbaar, regeling hervat")

        if reading is not None and mode != MODE_MANUAL and self._p1_te_oud(reading[1], now):
            # Deze meterstand is van vóór (of vlak na) onze laatste bijsturing: dan zou
            # de regeling doorschieten. Even wachten op een verse meting.
            await self._async_standby(data, now)
            return

        huidig = huidige_opdracht(data.ac_mode, data.input_limit, data.output_limit)
        meting = Meting(
            p1=p1 or 0,
            ac_flow=data.ac_flow,
            solar=data.solar_power,
            full=data.is_full,
            empty=data.is_empty,
            current=huidig,
        )
        inst = self.regel_instellingen(data)
        self.wish = bereken_doel(mode, meting, inst, self.manual_power)
        if mode == MODE_MANUAL:
            doel = self.wish  # vast vermogen: gewoon doen
        else:
            laag, hoog = grenzen(mode, meting, inst)
            doel = afvlakken(
                self.wish,
                huidig,
                self.profiel,
                laag=laag,
                hoog=hoog,
                geblokkeerd=self._geblokkeerde_richting(huidig, now),
                stabiel=self._stabiel(reading[1] if reading else now),
            )
            self._meet_kwaliteit(meting, inst, huidig, doel, now)
        self.target = doel

        if moet_schrijven(doel, data.ac_mode, data.input_limit, data.output_limit, data.smart_mode):
            command = opdracht(doel)
            if doel == 0 and data.smart_mode == 0:
                command = dict(STANDBY_OPDRACHT)
            _LOGGER.debug(
                "Regelen (%s, %s): P1 %s W, batterij %s W -> wens %s W, doel %s W",
                mode,
                self.control_speed,
                p1,
                data.ac_flow,
                self.wish,
                doel,
            )
            if huidig and not doel:
                self._stopped = (now, 1 if huidig > 0 else -1)
            self._last_control_write = now
            await self._async_write(data, command)

        await self._async_standby(data, now)

    def _p1_te_oud(self, measured: datetime, now: datetime) -> bool:
        """Is de P1-meting van te kort na (of vóór) onze laatste opdracht?"""
        if self._last_control_write is None:
            return False
        wacht = self.wachttijd
        if (now - self._last_control_write).total_seconds() >= max(P1_MAX_WAIT_SECONDS, 2 * wacht):
            return False  # niet eeuwig wachten
        return (measured - self._last_control_write).total_seconds() < wacht

    def _stabiel(self, measured: datetime) -> bool:
        """Is de laatste bijsturing al zo lang geleden dat de batterij zeker stabiel staat?"""
        if self._last_control_write is None:
            return True
        return (measured - self._last_control_write).total_seconds() >= 2 * self.wachttijd + 2

    def _geblokkeerde_richting(self, huidig: int, now: datetime) -> int:
        """Net gestopt? Dan mag de andere kant op nog even niet (+1 ontladen, -1 laden)."""
        if huidig or self._stopped is None:
            return 0
        sinds, richting = self._stopped
        if (now - sinds).total_seconds() < self.profiel.richting_pauze:
            return -richting
        return 0

    async def _async_p1_missing(self, data: ZendureData, now: datetime) -> None:
        """Zonder P1-meter kunnen we niet veilig regelen: na een minuut stoppen."""
        if self._p1_missing_since is None:
            self._p1_missing_since = now
            return
        if self._p1_stopped:
            return
        if (now - self._p1_missing_since).total_seconds() < P1_TIMEOUT_SECONDS:
            return
        _LOGGER.warning("P1-meter geeft al een minuut geen waarde: batterij veiligheidshalve gestopt")
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            self._issue_id(ISSUE_P1_MISSING),
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_P1_MISSING,
            translation_placeholders={"sensor": str(self.settings.get(CONF_P1_SENSOR))},
        )
        self.target = 0
        if data.input_limit or data.output_limit:
            await self._async_write(data, opdracht(0))
        self._p1_stopped = True

    async def _async_standby(self, data: ZendureData, now: datetime) -> None:
        """Na een tijdje niets doen: diepe stand-by (scheelt ~19 W sluipverbruik)."""
        minutes = int(self.settings.get(CONF_STANDBY_MINUTES, DEFAULT_STANDBY_MINUTES))
        idle = data.input_limit == 0 and data.output_limit == 0 and data.charge_power < 10 and data.discharge_power < 10
        if not idle or data.is_calibrating:
            self._idle_since = None
            return
        if data.smart_mode == 0 or minutes <= 0:
            return
        if self._idle_since is None:
            self._idle_since = now
            return
        if now - self._idle_since >= timedelta(minutes=minutes):
            _LOGGER.info("Batterij %s minuten niets gedaan: naar stand-by", minutes)
            await self._async_write(data, dict(STANDBY_OPDRACHT))
            self._idle_since = None

    def _bepaal_status(self, data: ZendureData) -> str:
        if self._p1_stopped and self.operation not in (None, MODE_OFF):
            return STATUS_P1_MISSING
        if data.is_calibrating:
            return STATUS_CALIBRATING
        if data.charge_power >= 10:
            return STATUS_CHARGING
        if data.discharge_power >= 10:
            return STATUS_DISCHARGING
        if data.smart_mode == 0 and data.input_limit == 0 and data.output_limit == 0:
            return STATUS_STANDBY
        if data.is_full:
            return STATUS_FULL
        if data.is_empty:
            return STATUS_EMPTY
        return STATUS_IDLE

    def _check_hems(self, data: ZendureData) -> None:
        issue_id = self._issue_id(ISSUE_HEMS_ACTIVE)
        if int(data.get("hemsState")) == 1:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_HEMS_ACTIVE,
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)

    # ----------------------------------------------------------- regelkwaliteit
    def _meet_kwaliteit(self, meting: Meting, inst: RegelInstellingen, huidig: int, doel: int, now: datetime) -> None:
        """Houd bij of de regeling rustig is of pendelt (alleen als hij echt regelt)."""
        if not huidig and not doel:
            self._toestand = QUALITY_IDLE  # niets te doen (drempel, vol/leeg, modus)
        else:
            # Wil de regeling meer dan de batterij kan? Kijk naar de wens, niet naar het doel:
            # door de dode zone blijft het doel soms net onder het maximum hangen.
            wens = self.wish
            maximaal = (wens > 0 and wens >= inst.max_discharge - 5) or (wens < 0 and -wens >= inst.max_charge - 5)
            richtpunt = inst.discharge_margin if doel > 0 else -inst.charge_margin if doel < 0 else 0
            # Op maximaal vermogen telt de afwijking niet mee (meer kan niet), het
            # heen-en-weer wel: tussen 0 en het maximum pendelen is ook pendelen.
            afwijking = None if maximaal else meting.p1 - richtpunt
            self.kwaliteit.meet(afwijking, doel, now.timestamp())
            self._toestand = QUALITY_LIMITED if maximaal else QUALITY_STABLE
            self._richtpunt = richtpunt
        self._check_pendelen(now)

    def _meet_afwijking(self) -> None:
        """Nieuwe meterstand: hoe ver zit hij van het richtpunt? Alleen als de batterij regelt.

        Bij elke meterstand, ook als de regeling er niet op reageert (omdat hij nog op de
        batterij wacht): dan is de afwijking op het net er net zo goed.
        """
        if self.operation not in AUTO_MODES or self._p1_stopped or self._toestand != QUALITY_STABLE:
            return
        if (p1 := self.read_p1()) is not None:
            self.afwijkingen.meet(p1 - self._richtpunt, dt_util.utcnow().timestamp())

    def afwijking(self, soort: str) -> int | None:
        """Gemiddelde of grootste afwijking (W) over de laatste 5 minuten, of None."""
        tijd = dt_util.utcnow().timestamp()
        waarde = self.afwijkingen.gemiddelde(tijd) if soort == "gemiddeld" else self.afwijkingen.grootste(tijd)
        return None if waarde is None else round(waarde)

    def _opnieuw_beoordelen(self) -> None:
        """Andere instelling: regelkwaliteit en afwijking opnieuw meten."""
        self.kwaliteit.reset()
        self.afwijkingen.reset()

    @property
    def quality(self) -> str:
        """Regelkwaliteit voor de sensor."""
        if self.operation not in AUTO_MODES or self._p1_stopped or self._toestand == QUALITY_INACTIVE:
            return QUALITY_INACTIVE
        tijd = dt_util.utcnow().timestamp()
        if self.kwaliteit.genoeg_gegevens(tijd) and self.kwaliteit.pendelt():
            return QUALITY_OSCILLATING
        if self._toestand in (QUALITY_LIMITED, QUALITY_IDLE):
            return self._toestand
        return QUALITY_STABLE if self.kwaliteit.genoeg_gegevens(tijd) else QUALITY_COLLECTING

    def _check_pendelen(self, now: datetime) -> None:
        """Pendelt hij al tien minuten? Dan een melding onder Reparaties (met oplossing)."""
        duur = timedelta(minutes=OSCILLATING_ISSUE_MINUTES)
        if self.quality == QUALITY_OSCILLATING:
            self._rustig_sinds = None
            if self._pendelt_sinds is None:
                self._pendelt_sinds = now
            elif now - self._pendelt_sinds >= duur and not self._pendel_melding:
                al_rustig = self.control_speed == SPEED_CALM
                _LOGGER.warning(
                    "De batterij pendelt al %s minuten (regelsnelheid %s)",
                    OSCILLATING_ISSUE_MINUTES,
                    self.control_speed,
                )
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    self._issue_id(ISSUE_OSCILLATING),
                    is_fixable=not al_rustig,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key=ISSUE_OSCILLATING_CALM if al_rustig else ISSUE_OSCILLATING,
                    data={"entry_id": self.config_entry.entry_id},
                )
                self._pendel_melding = True
            return
        self._pendelt_sinds = None
        if self._pendel_melding:
            if self._rustig_sinds is None:
                self._rustig_sinds = now
            elif now - self._rustig_sinds >= duur:
                self._verwijder_pendel_melding()

    def _verwijder_pendel_melding(self) -> None:
        ir.async_delete_issue(self.hass, DOMAIN, self._issue_id(ISSUE_OSCILLATING))
        self._pendel_melding = False
        self._pendelt_sinds = None
        self._rustig_sinds = None

    def _issue_id(self, key: str) -> str:
        return f"{key}_{self.config_entry.entry_id}"

    # --------------------------------------------------------- vanuit entities
    async def async_set_operation(self, mode: str, *, restored: bool = False) -> None:
        """Nieuwe bedrijfsmodus (vanuit het keuzemenu of de planner)."""
        previous = self.operation
        self.operation = mode
        self._p1_missing_since = None
        self._p1_stopped = False
        self._idle_since = None
        self._last_control_write = None  # nieuwe modus: direct mogen bijsturen
        self._opnieuw_beoordelen()
        self._pendelt_sinds = None
        ir.async_delete_issue(self.hass, DOMAIN, self._issue_id(ISSUE_P1_MISSING))
        _LOGGER.info("Bedrijfsmodus: %s -> %s", previous, mode)

        if mode == MODE_OFF and not restored and previous not in (None, MODE_OFF):
            # Automatische sturing stopt: de batterij ook.
            self.target = 0
            if self.data is not None and (self.data.input_limit or self.data.output_limit):
                await self._async_write(self.data, opdracht(0))
            self.async_update_listeners()
            return
        await self.async_refresh()

    async def async_set_control_speed(self, speed: str) -> None:
        """Nieuwe regelsnelheid (vanuit het keuzemenu)."""
        if speed not in CONTROL_SPEEDS:
            speed = DEFAULT_CONTROL_SPEED
        if speed != self.control_speed:
            _LOGGER.info("Regelsnelheid: %s -> %s", self.control_speed, speed)
            # Opnieuw beoordelen met de nieuwe instelling.
            self._opnieuw_beoordelen()
            self._verwijder_pendel_melding()
        self.control_speed = speed
        self.async_update_listeners()

    async def async_set_regelwaarde(self, veld: str, waarde: float) -> None:
        """Eén regelwaarde aangepast (schuifje): dan wordt de regelsnelheid 'Aangepast'."""
        self.custom_profiel = replace(self.profiel, **{veld: waarde})
        _LOGGER.info("Regelwaarde %s = %s (regelsnelheid: aangepast)", veld, waarde)
        if self.control_speed != SPEED_CUSTOM:
            await self.async_set_control_speed(SPEED_CUSTOM)
        else:
            self._opnieuw_beoordelen()
            self.async_update_listeners()

    def herstel_regelwaarde(self, veld: str, waarde: float) -> None:
        """Na een herstart: eigen regelwaarde terugzetten (zonder iets om te schakelen)."""
        self.custom_profiel = replace(self.custom_profiel, **{veld: waarde})

    async def async_set_manual_power(self, value: float) -> None:
        self.manual_power = value
        if self.operation == MODE_MANUAL:
            await self.async_refresh()

    async def async_write_setting(self, properties: dict[str, Any]) -> None:
        """Eén instelling direct naar de batterij schrijven (knoppen/schuifjes)."""
        # Iemand (of de planner) doet iets: de stand-by-teller begint opnieuw.
        self._idle_since = None
        await self._async_write(self.data, properties)
        self.async_update_listeners()

    async def async_stop(self) -> None:
        """Home Assistant stopt met regelen: batterij stilzetten (veilig)."""
        if self.operation in (None, MODE_OFF) or self.data is None:
            return
        if self.data.input_limit or self.data.output_limit:
            try:
                await self.client.async_write(opdracht(0))
            except ZendureError as err:
                _LOGGER.debug("Stoppen bij afsluiten mislukt: %s", err)
