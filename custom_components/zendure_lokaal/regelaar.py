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

from dataclasses import dataclass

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
    """Hoe snel de regelaar bijstuurt."""

    stap: float  # deel van het verschil dat per keer wordt bijgestuurd (1 = alles ineens)
    dode_zone: int  # W: kleinere verschillen laten we liggen
    richting_pauze: float  # s: eerst stilstaan voordat laden <-> ontladen wisselt
    wachttijd: float  # s: na bijsturen minstens zo lang wachten op een verse meterstand
    # s: is de laatste bijsturing zo lang geleden, dan staat de batterij stabiel en
    # mag het hele verschil in één keer (snel reageren op bv. een waterkoker).
    volle_stap_na: float


REGELPROFIELEN: dict[str, Regelprofiel] = {
    SPEED_CALM: Regelprofiel(stap=0.25, dode_zone=40, richting_pauze=10, wachttijd=4, volle_stap_na=15),
    SPEED_NORMAL: Regelprofiel(stap=0.4, dode_zone=25, richting_pauze=6, wachttijd=3, volle_stap_na=8),
    SPEED_FAST: Regelprofiel(stap=0.6, dode_zone=15, richting_pauze=4, wachttijd=2, volle_stap_na=5),
    # Het oude gedrag (t/m versie 1.0): alles in één keer. Alleen voor een snelle,
    # strakke meter én een batterij die vlot reageert.
    SPEED_DIRECT: Regelprofiel(stap=1.0, dode_zone=0, richting_pauze=0, wachttijd=2, volle_stap_na=0),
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
    stabiel:     de laatste bijsturing is lang geleden (zie `volle_stap_na`), dus de
                 meting klopt zeker: dan het hele verschil in één keer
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
