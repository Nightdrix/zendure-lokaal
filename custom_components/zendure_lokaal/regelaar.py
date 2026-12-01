"""De regelaar: bepaalt hoeveel de batterij moet laden of ontladen.

Werkwijze (zelfde principe als de officiële Zendure-integratie):

    vraag = P1-vermogen + wat de batterij nu aan het huis levert

Dat is wat het huis van het net zou halen als de batterij niets deed.
Is de vraag positief, dan kan de batterij ontladen; is hij negatief (teruglevering),
dan kan de batterij laden. Een start-drempel voorkomt dat de batterij bij elk
klein piekje aan- en uitspringt, en een marge zorgt dat je nooit per ongeluk
accu-stroom terug het net op stuurt of net-stroom gebruikt om te laden.

Uitkomst: één getal in watt. Positief = ontladen (naar huis), negatief = laden.

Daarna volgt het afvlakken (zie `afvlakken`): de batterij reageert pas na een paar
seconden en de P1-meter loopt vaak ook iets achter. Wie dan in één keer het hele
verschil bijstuurt, schiet door en gaat heen en weer pendelen ("hunten"). Daarom
sturen we per keer maar een deel van het verschil bij, laten we kleine verschillen
liggen en wisselen we niet in één klap van laden naar ontladen.

Dit bestand gebruikt bewust geen Home Assistant-code, zodat het los te testen is.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from .const import (
    MODE_MANUAL,
    MODE_SMART,
    MODE_SMART_CHARGING,
    MODE_SMART_DISCHARGING,
    MODE_STORE_SOLAR,
    SPEED_CALM,
    SPEED_DIRECT,
    SPEED_FAST,
    SPEED_NORMAL,
)

# Kleiner dan dit heeft geen zin: dan gewoon stoppen.
MIN_POWER = 20
# Moet de batterij stoppen en staat hij al bijna stil? Dan meteen naar nul.
STOP_GRENS = 50


@dataclass(frozen=True)
class Regelprofiel:
    """Hoe de regelaar bijstuurt. Alles is ook zelf in te stellen (Regelsnelheid: Aangepast)."""

    stap: float  # deel van het verschil dat per keer wordt bijgestuurd (1 = alles ineens)
    max_stap: int  # W: hooguit zoveel per bijsturing (0 = geen grens)
    dode_zone: int  # W: kleinere verschillen laten we liggen
    richting_pauze: float  # s: eerst stilstaan voordat laden <-> ontladen wisselt
    # s: zo lang heeft de batterij nodig om een nieuwe instelling echt uit te voeren.
    # Na een bijsturing wacht de regeling minstens zo lang, plus de tijd tussen twee
    # meterstanden, voordat hij een meterstand gelooft.
    reactietijd: float


# Afgestemd met simulaties (meter elke 1, 5 en 10 s; batterij die na 3 tot 8 s reageert).
REGELPROFIELEN: dict[str, Regelprofiel] = {
    SPEED_CALM: Regelprofiel(stap=0.3, max_stap=400, dode_zone=40, richting_pauze=10, reactietijd=6),
    SPEED_NORMAL: Regelprofiel(stap=0.5, max_stap=800, dode_zone=25, richting_pauze=6, reactietijd=5),
    SPEED_FAST: Regelprofiel(stap=0.6, max_stap=1500, dode_zone=15, richting_pauze=4, reactietijd=3),
    # Alles in één keer, zonder grens (zoals versie 1.0). Alleen voor een snelle,
    # strakke meter én een batterij die vlot reageert.
    SPEED_DIRECT: Regelprofiel(stap=1.0, max_stap=0, dode_zone=0, richting_pauze=0, reactietijd=2),
}


@dataclass(frozen=True)
class RegelInstellingen:
    """Instellingen voor de regelaar (alle waarden in watt)."""

    max_charge: int = 2400
    max_discharge: int = 2400
    charge_start: int = 300
    discharge_start: int = 100
    charge_margin: int = 50
    discharge_margin: int = 10


@dataclass(frozen=True)
class Meting:
    """Wat we nu meten."""

    p1: float  # + = afname van het net, - = teruglevering
    ac_flow: float  # + = batterij levert aan huis, - = batterij haalt van net
    solar: float = 0  # zonnepanelen direct op de batterij (W)
    full: bool = False
    empty: bool = False
    current: float = 0  # huidige opdracht: + ontladen, - laden, 0 = niets

    @property
    def vraag(self) -> float:
        """Wat het huis van het net zou halen als de batterij niets deed."""
        return self.p1 + self.ac_flow


def _laden(m: Meting, s: RegelInstellingen) -> int:
    """Laden met overschot. Geeft 0 of een negatief getal."""
    if m.full:
        return 0
    overschot = -m.vraag
    if overschot <= 0:
        return 0
    # Nog niet aan het laden? Dan pas beginnen boven de startdrempel.
    if m.current >= 0 and overschot < s.charge_start:
        return 0
    gewenst = overschot - s.charge_margin
    if gewenst < MIN_POWER:
        return 0
    return -int(min(gewenst, s.max_charge))


def _ontladen(m: Meting, s: RegelInstellingen) -> int:
    """Ontladen naar verbruik. Geeft 0 of een positief getal."""
    if m.empty:
        return _zon_doorgeven(m, s)
    vraag = m.vraag
    if vraag <= 0:
        return 0
    # Nog niet aan het ontladen? Dan pas beginnen boven de startdrempel.
    if m.current <= 0 and vraag < s.discharge_start:
        return 0
    gewenst = vraag - s.discharge_margin
    if gewenst < MIN_POWER:
        return 0
    return int(min(gewenst, s.max_discharge))


def _zon_doorgeven(m: Meting, s: RegelInstellingen) -> int:
    """Alleen zonnestroom van de batterij-panelen naar het huis (accu niet gebruiken)."""
    if m.solar < MIN_POWER or m.vraag <= 0:
        return 0
    gewenst = min(m.vraag - s.discharge_margin, m.solar)
    if gewenst < MIN_POWER:
        return 0
    return int(min(gewenst, s.max_discharge))


def bereken_doel(
    mode: str,
    meting: Meting,
    inst: RegelInstellingen,
    handmatig: float = 0,
) -> int:
    """Bereken het gewenste vermogen (+ ontladen, - laden) voor deze modus."""
    if mode == MODE_SMART:
        # Nul op de meter: laden bij overschot, ontladen bij verbruik.
        if meting.vraag > 0:
            return _ontladen(meting, inst)
        return _laden(meting, inst)

    if mode == MODE_SMART_DISCHARGING:
        # Slim ontladen: alleen ontladen, nooit laden. Zonnestroom gaat altijd door.
        doel = _ontladen(meting, inst) if meting.vraag > 0 else 0
        zon = int(min(meting.solar, inst.max_discharge)) if meting.solar >= MIN_POWER else 0
        return max(doel, zon)

    if mode == MODE_SMART_CHARGING:
        # Slim laden: alleen laden met overschot. Bij verbruik mag zonnestroom door.
        if meting.vraag < 0:
            return _laden(meting, inst)
        return _zon_doorgeven(meting, inst)

    if mode == MODE_STORE_SOLAR:
        # Alleen zonne-energie opslaan: alleen laden, nooit leveren.
        return _laden(meting, inst) if meting.vraag < 0 else 0

    if mode == MODE_MANUAL:
        doel = int(max(-inst.max_charge, min(inst.max_discharge, handmatig)))
        if doel < 0 and meting.full:
            return 0
        if doel > 0 and meting.empty:
            return 0
        if abs(doel) < MIN_POWER:
            return 0
        return doel

    return 0


@dataclass
class Regelkwaliteit:
    """Houdt bij hoe goed de regeling werkt: rustig, pendelend of te traag.

    Idee uit Omnibattery (eigen uitwerking). Over ongeveer de laatste minuut:
    - pendelen: hoe vaak per minuut de batterij-opdracht omkeert (meer, dan minder,
      dan weer meer ...) met een flinke slag. Een regeling die "hunt" doet dat bij
      elke bijsturing; een rustige regeling bijna nooit.
    - afwijking: hoe ver de meter gemiddeld van het richtpunt af zit (ter informatie).
    Alleen bijsturingen waarbij de batterij echt aan het regelen is tellen mee.
    """

    venster: float = 60.0  # s: over ongeveer zo'n periode wordt gemiddeld
    # Afgestemd met simulaties: een regeling die "hunt" haalt dit ruim, een batterij die
    # een pulserende inductiekookplaat volgt (geen regelfout) vrijwel nooit.
    slag: float = 300.0  # W: kleinere omkeringen tellen niet als pendelen
    pendel_grens: float = 8.0  # omkeringen per minuut: vanaf hier "pendelt"
    pauze: float = 120.0  # s zonder metingen: opnieuw beginnen
    _laatst: float | None = None
    _start: float = 0.0
    _afwijking: float = 0.0
    _omkeringen: float = 0.0
    _opdracht: float | None = None
    _keerpunt: float | None = None  # opdracht bij de laatste omkering
    _richting: int = 0  # +1 = opdracht ging omhoog, -1 = omlaag

    def reset(self) -> None:
        self._laatst = None
        self._afwijking = 0.0
        self._omkeringen = 0.0
        self._opdracht = None
        self._keerpunt = None
        self._richting = 0

    def meet(self, afwijking: float | None, opdracht: float, tijd: float) -> None:
        """Eén bijsturing: afwijking van de meter (W) en de nieuwe opdracht (W).

        afwijking None = niet meetellen voor de gemiddelde afwijking (bijvoorbeeld
        omdat de batterij op zijn maximum zit en niet meer kan).
        """
        if self._laatst is not None and tijd - self._laatst > self.pauze:
            self.reset()
        omgekeerd = self._volg_opdracht(opdracht)
        if self._laatst is None:
            self._laatst = self._start = tijd
            self._afwijking = abs(afwijking or 0.0)
            return
        dt = tijd - self._laatst
        if dt <= 0:
            return
        self._laatst = tijd
        tau = min(self.venster, max(tijd - self._start, dt))  # bij het begin: alles telt even zwaar
        a = dt / (tau + dt)
        if afwijking is not None:
            self._afwijking += a * (abs(afwijking) - self._afwijking)
        self._omkeringen += a * ((60.0 / dt if omgekeerd else 0.0) - self._omkeringen)

    def _volg_opdracht(self, opdracht: float) -> bool:
        """True als de opdracht met een flinke slag van richting omkeert."""
        vorige, self._opdracht = self._opdracht, opdracht
        if vorige is None:
            self._keerpunt = opdracht
            return False
        if self._keerpunt is None:
            self._keerpunt = vorige
        verschil = opdracht - self._keerpunt
        if abs(verschil) < self.slag:
            return False
        richting = 1 if verschil > 0 else -1
        omgekeerd = self._richting != 0 and richting != self._richting
        self._richting = richting
        self._keerpunt = opdracht
        return omgekeerd

    @property
    def gemiddelde_afwijking(self) -> float:
        return self._afwijking

    @property
    def omkeringen_per_minuut(self) -> float:
        return self._omkeringen

    def pendelt(self) -> bool:
        return self._omkeringen >= self.pendel_grens

    def genoeg_gegevens(self, tijd: float) -> bool:
        """Is er de afgelopen minuut genoeg gemeten voor een oordeel?"""
        if self._laatst is None or tijd - self._laatst > self.venster:
            return False
        return tijd - self._start >= self.venster / 2


@dataclass
class Afwijkingen:
    """Hoe ver de meter van het richtpunt af zat, over de laatste minuten (voor de diagnose).

    Alleen metingen waarbij de batterij echt aan het regelen is tellen mee: niet als hij
    op zijn maximale vermogen zit (meer kan hij niet), en niet als hij stilstaat
    (startdrempel, accu vol of leeg).
    """

    venster: float = 300.0  # s
    _metingen: deque[tuple[float, float]] = field(default_factory=deque)

    def reset(self) -> None:
        self._metingen.clear()

    def meet(self, afwijking: float, tijd: float) -> None:
        self._metingen.append((tijd, abs(afwijking)))
        self._vergeet(tijd)

    def _vergeet(self, tijd: float) -> None:
        while self._metingen and tijd - self._metingen[0][0] > self.venster:
            self._metingen.popleft()

    def gemiddelde(self, tijd: float) -> float | None:
        self._vergeet(tijd)
        if not self._metingen:
            return None
        return sum(a for _, a in self._metingen) / len(self._metingen)

    def grootste(self, tijd: float) -> float | None:
        self._vergeet(tijd)
        return max((a for _, a in self._metingen), default=None)


def grenzen(mode: str, meting: Meting, inst: RegelInstellingen) -> tuple[int, int]:
    """Tussen welke waarden mag de batterij in deze modus staan (- laden, + ontladen)?

    Staat hij daarbuiten (andere modus gekozen, accu vol of leeg), dan sturen we
    meteen bij in plaats van geleidelijk.
    """
    laden = 0 if meting.full else -inst.max_charge
    zon = int(min(meting.solar, inst.max_discharge)) if meting.solar >= MIN_POWER else 0
    ontladen = zon if meting.empty else inst.max_discharge
    if mode == MODE_SMART_DISCHARGING:
        return 0, ontladen
    if mode == MODE_SMART_CHARGING:
        return laden, zon
    if mode == MODE_STORE_SOLAR:
        return laden, 0
    return laden, ontladen


def afvlakken(
    gewenst: int,
    huidig: int,
    profiel: Regelprofiel,
    *,
    laag: int,
    hoog: int,
    geblokkeerd: int = 0,
    stabiel: bool = False,
) -> int:
    """Stuur maar een deel van het verschil bij, zodat de regeling niet gaat pendelen.

    gewenst:     wat `bereken_doel` nu zou willen (+ ontladen, - laden)
    huidig:      wat er nu op de batterij staat
    laag, hoog:  grenzen van de modus (zie `grenzen`)
    geblokkeerd: richting die nog even niet mag, omdat de batterij net de andere
                 kant op ging (+1 = ontladen, -1 = laden, 0 = alles mag)
    stabiel:     de laatste bijsturing is lang geleden, dus de meting klopt zeker:
                 dan het hele verschil in één keer (wel binnen `max_stap`)
    """
    huidig = min(max(huidig, laag), hoog)
    if gewenst * geblokkeerd > 0:
        gewenst = 0
    if profiel.richting_pauze > 0 and huidig * gewenst < 0:
        # Van laden naar ontladen (of andersom): eerst stoppen.
        return 0
    if gewenst == 0 and abs(huidig) <= STOP_GRENS:
        return 0
    verschil = gewenst - huidig
    if abs(verschil) <= profiel.dode_zone:
        return huidig
    nieuw = huidig + (1.0 if stabiel else profiel.stap) * verschil
    if profiel.max_stap > 0:
        # Geen te grote sprongen: hooguit max_stap per bijsturing.
        nieuw = huidig + max(-profiel.max_stap, min(profiel.max_stap, nieuw - huidig))
    if gewenst == 0 and abs(nieuw) < STOP_GRENS:
        return 0
    if 0 < abs(nieuw) < MIN_POWER:
        nieuw = MIN_POWER if nieuw > 0 else -MIN_POWER
    return round(nieuw)


def opdracht(doel: int) -> dict[str, int]:
    """Vertaal het doel naar de instellingen die naar de batterij gaan.

    smartMode 1 = instellingen alleen in werkgeheugen; zo slijt het flashgeheugen
    van de batterij niet door het vele bijsturen.
    """
    if doel > 0:
        return {"smartMode": 1, "acMode": 2, "outputLimit": int(doel), "inputLimit": 0}
    if doel < 0:
        return {"smartMode": 1, "acMode": 1, "inputLimit": int(-doel), "outputLimit": 0}
    return {"smartMode": 1, "inputLimit": 0, "outputLimit": 0}


STANDBY_OPDRACHT = {"smartMode": 0, "inputLimit": 0, "outputLimit": 0}


def huidige_opdracht(ac_mode: int, input_limit: float, output_limit: float) -> int:
    """Wat staat er nu ingesteld op de batterij (+ ontladen, - laden)."""
    if ac_mode == 2 and output_limit > 0:
        return int(output_limit)
    if ac_mode == 1 and input_limit > 0:
        return -int(input_limit)
    return 0


def moet_schrijven(
    doel: int,
    ac_mode: int,
    input_limit: float,
    output_limit: float,
    smart_mode: int,
    drempel: int = 10,
) -> bool:
    """Alleen schrijven als het echt verschilt van wat er al ingesteld staat."""
    if doel == 0:
        return input_limit != 0 or output_limit != 0
    if smart_mode != 1:
        return True
    if doel > 0:
        return ac_mode != 2 or input_limit != 0 or abs(output_limit - doel) >= drempel
    return ac_mode != 1 or output_limit != 0 or abs(input_limit + doel) >= drempel
