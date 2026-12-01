"""Tests voor de rekenregels van de regelaar (zonder Home Assistant)."""

from __future__ import annotations

import pytest

from custom_components.zendure_lokaal.const import (
    MODE_MANUAL,
    MODE_OFF,
    MODE_SMART,
    MODE_SMART_CHARGING,
    MODE_SMART_DISCHARGING,
    MODE_STORE_SOLAR,
    SPEED_CALM,
    SPEED_DIRECT,
    SPEED_FAST,
    SPEED_NORMAL,
)
from custom_components.zendure_lokaal.regelaar import (
    REGELPROFIELEN,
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

S = RegelInstellingen(
    max_charge=2400,
    max_discharge=2400,
    charge_start=300,
    discharge_start=100,
    charge_margin=50,
    discharge_margin=10,
)


def doel(mode: str, **kw) -> int:
    return bereken_doel(mode, Meting(**kw), S)


class TestNulOpDeMeter:
    def test_ontlaadt_bij_verbruik(self) -> None:
        assert doel(MODE_SMART, p1=500, ac_flow=0) == 490

    def test_kleine_vraag_start_niet(self) -> None:
        assert doel(MODE_SMART, p1=80, ac_flow=0) == 0

    def test_kleine_vraag_blijft_wel_doorlopen_als_al_actief(self) -> None:
        # al aan het ontladen met 300 W, huis vraagt nu 80 W extra
        assert doel(MODE_SMART, p1=80, ac_flow=300, current=300) == 370

    def test_laadt_bij_overschot(self) -> None:
        assert doel(MODE_SMART, p1=-1500, ac_flow=0) == -1450

    def test_klein_overschot_start_niet(self) -> None:
        assert doel(MODE_SMART, p1=-200, ac_flow=0) == 0

    def test_blijft_laden_onder_startdrempel(self) -> None:
        # al aan het laden met 1000 W, nog 100 W teruglevering
        assert doel(MODE_SMART, p1=-100, ac_flow=-1000, current=-1000) == -1050

    def test_vol_laadt_niet(self) -> None:
        assert doel(MODE_SMART, p1=-1500, ac_flow=0, full=True) == 0

    def test_leeg_ontlaadt_niet(self) -> None:
        assert doel(MODE_SMART, p1=500, ac_flow=0, empty=True) == 0

    def test_leeg_maar_zon_mag_naar_huis(self) -> None:
        assert doel(MODE_SMART, p1=500, ac_flow=0, empty=True, solar=300) == 300

    def test_begrensd_op_maximum(self) -> None:
        assert doel(MODE_SMART, p1=5000, ac_flow=0) == 2400
        assert doel(MODE_SMART, p1=-5000, ac_flow=0) == -2400

    def test_evenwicht_blijft_stabiel(self) -> None:
        # batterij levert 490 W, meter staat op +10 W: niets veranderen
        assert doel(MODE_SMART, p1=10, ac_flow=490, current=490) == 490

    def test_omslag_laden_naar_verbruik_stopt_eerst(self) -> None:
        # was 1000 W aan het laden, wolk: nu 1050 W afname -> vraag +50 W -> stoppen
        assert doel(MODE_SMART, p1=1050, ac_flow=-1000, current=-1000) == 0


class TestAndereModi:
    def test_slim_ontladen_laadt_nooit(self) -> None:
        assert doel(MODE_SMART_DISCHARGING, p1=-1500, ac_flow=0) == 0

    def test_slim_ontladen_geeft_zon_door(self) -> None:
        assert doel(MODE_SMART_DISCHARGING, p1=-1500, ac_flow=0, solar=600) == 600

    def test_slim_ontladen_ontlaadt(self) -> None:
        assert doel(MODE_SMART_DISCHARGING, p1=700, ac_flow=0) == 690

    def test_slim_laden_ontlaadt_nooit_uit_accu(self) -> None:
        assert doel(MODE_SMART_CHARGING, p1=700, ac_flow=0) == 0

    def test_slim_laden_geeft_zon_door_bij_verbruik(self) -> None:
        assert doel(MODE_SMART_CHARGING, p1=700, ac_flow=0, solar=400) == 400

    def test_slim_laden_laadt(self) -> None:
        assert doel(MODE_SMART_CHARGING, p1=-800, ac_flow=0) == -750

    def test_zon_opslaan_levert_nooit(self) -> None:
        assert doel(MODE_STORE_SOLAR, p1=700, ac_flow=0, solar=400) == 0
        assert doel(MODE_STORE_SOLAR, p1=-800, ac_flow=0) == -750

    def test_uit_doet_niets(self) -> None:
        assert doel(MODE_OFF, p1=700, ac_flow=0) == 0

    @pytest.mark.parametrize(
        ("handmatig", "full", "empty", "verwacht"),
        [
            (800, False, False, 800),
            (-600, False, False, -600),
            (-600, True, False, 0),
            (800, False, True, 0),
            (9999, False, False, 2400),
        ],
    )
    def test_handmatig(self, handmatig: int, full: bool, empty: bool, verwacht: int) -> None:
        m = Meting(p1=0, ac_flow=0, full=full, empty=empty)
        assert bereken_doel(MODE_MANUAL, m, S, handmatig) == verwacht


class TestOpdrachten:
    def test_opdracht(self) -> None:
        assert opdracht(500) == {"smartMode": 1, "acMode": 2, "outputLimit": 500, "inputLimit": 0}
        assert opdracht(-700) == {"smartMode": 1, "acMode": 1, "inputLimit": 700, "outputLimit": 0}
        assert opdracht(0) == {"smartMode": 1, "inputLimit": 0, "outputLimit": 0}

    def test_huidige_opdracht(self) -> None:
        assert huidige_opdracht(2, 0, 400) == 400
        assert huidige_opdracht(1, 300, 0) == -300
        assert huidige_opdracht(2, 300, 0) == 0

    def test_niet_schrijven_als_het_al_klopt(self) -> None:
        assert not moet_schrijven(500, 2, 0, 505, 1)
        assert moet_schrijven(500, 2, 0, 400, 1)
        assert moet_schrijven(500, 1, 0, 500, 1)  # verkeerde AC-modus
        assert moet_schrijven(500, 2, 0, 500, 0)  # in stand-by
        assert not moet_schrijven(0, 2, 0, 0, 0)
        assert moet_schrijven(0, 1, 300, 0, 1)
        assert not moet_schrijven(-700, 1, 695, 0, 1)


NORMAAL = REGELPROFIELEN[SPEED_NORMAL]
DIRECT = REGELPROFIELEN[SPEED_DIRECT]
VRIJ = {"laag": -2400, "hoog": 2400}


class TestAfvlakken:
    def test_stuurt_een_deel_bij(self) -> None:
        assert afvlakken(1000, 0, NORMAAL, **VRIJ) == 500
        assert afvlakken(200, 1000, NORMAAL, **VRIJ) == 600

    def test_stabiel_dan_alles_ineens(self) -> None:
        # Lang niets veranderd (bv. waterkoker gaat aan): meteen het hele verschil...
        assert afvlakken(600, 0, NORMAAL, stabiel=True, **VRIJ) == 600
        # ...maar nooit meer dan de maximale stap (Normaal: 800 W).
        assert afvlakken(1000, 0, NORMAAL, stabiel=True, **VRIJ) == 800

    def test_maximale_stap(self) -> None:
        profiel = Regelprofiel(stap=1.0, max_stap=300, dode_zone=0, richting_pauze=0, reactietijd=2)
        assert afvlakken(2000, 0, profiel, **VRIJ) == 300
        assert afvlakken(-2000, -500, profiel, **VRIJ) == -800
        assert afvlakken(2000, 0, DIRECT, **VRIJ) == 2000  # Direct: geen grens

    def test_kleine_verschillen_laten_liggen(self) -> None:
        assert afvlakken(510, 490, NORMAAL, **VRIJ) == 490
        assert afvlakken(-700, -680, NORMAAL, **VRIJ) == -680

    def test_eerst_stoppen_bij_wisselen_van_richting(self) -> None:
        assert afvlakken(-800, 500, NORMAAL, **VRIJ) == 0
        assert afvlakken(600, -900, NORMAAL, stabiel=True, **VRIJ) == 0

    def test_net_gestopt_andere_kant_op_wacht_even(self) -> None:
        # net gestopt met ontladen (+1): laden (-1) mag nog even niet
        assert afvlakken(-800, 0, NORMAAL, geblokkeerd=-1, **VRIJ) == 0
        # dezelfde kant op mag wel meteen weer
        assert afvlakken(800, 0, NORMAAL, geblokkeerd=-1, **VRIJ) == 400

    def test_stoppen_als_hij_bijna_stil_staat(self) -> None:
        assert afvlakken(0, 40, NORMAAL, **VRIJ) == 0
        assert afvlakken(0, 80, NORMAAL, **VRIJ) == 0  # 80 -> 40: dan meteen 0
        assert afvlakken(0, 1000, NORMAAL, **VRIJ) == 500

    def test_buiten_de_grenzen_van_de_modus_meteen(self) -> None:
        # Slim ontladen gekozen terwijl hij nog laadt: laden direct stoppen.
        assert afvlakken(0, -1000, NORMAAL, laag=0, hoog=2400) == 0
        # Maximum verlaagd: direct omlaag, niet geleidelijk.
        assert afvlakken(800, 2000, NORMAAL, laag=-800, hoog=800) == 800

    @pytest.mark.parametrize(("gewenst", "huidig"), [(1000, 0), (-800, 500), (0, 40), (490, 500), (-1450, -1000)])
    def test_direct_is_het_oude_gedrag(self, gewenst: int, huidig: int) -> None:
        assert afvlakken(gewenst, huidig, DIRECT, **VRIJ) == gewenst

    def test_grenzen(self) -> None:
        m = Meting(p1=0, ac_flow=0)
        assert grenzen(MODE_SMART, m, S) == (-2400, 2400)
        assert grenzen(MODE_SMART_DISCHARGING, m, S) == (0, 2400)
        assert grenzen(MODE_STORE_SOLAR, m, S) == (-2400, 0)
        assert grenzen(MODE_SMART_CHARGING, Meting(p1=0, ac_flow=0, solar=300), S) == (-2400, 300)
        assert grenzen(MODE_SMART, Meting(p1=0, ac_flow=0, full=True), S) == (0, 2400)
        assert grenzen(MODE_SMART, Meting(p1=0, ac_flow=0, empty=True, solar=250), S) == (-2400, 250)


def gesloten_lus(snelheid: str, last: float = 1500, cycli: int = 40) -> tuple[list[float], int]:
    """Batterij reageert pas een ronde later en zijn rapport loopt nog een ronde achter.

    Geeft de P1-waarden en het aantal keer dat de batterij van richting wisselde.
    """
    profiel = REGELPROFIELEN[snelheid]
    opdracht_nu = 0
    werkelijk = 0.0  # wat de batterij nu echt doet
    gerapporteerd = 0.0  # wat zijn rapport zegt (loopt achter)
    net: list[float] = []
    wissels, richting = 0, 0
    for ronde in range(cycli):
        p1 = last - werkelijk
        m = Meting(p1=p1, ac_flow=gerapporteerd, current=opdracht_nu)
        laag, hoog = grenzen(MODE_SMART, m, S)
        nieuw = afvlakken(
            bereken_doel(MODE_SMART, m, S), opdracht_nu, profiel, laag=laag, hoog=hoog, stabiel=ronde == 0
        )
        nieuwe_richting = (nieuw > 0) - (nieuw < 0)
        if nieuwe_richting and richting and nieuwe_richting != richting:
            wissels += 1
        richting = nieuwe_richting or richting
        gerapporteerd, werkelijk, opdracht_nu = werkelijk, opdracht_nu, nieuw
        net.append(p1)
    return net, wissels


class TestPendelen:
    """Het probleem uit de praktijk: 'de regeling staat eindeloos te hunten'."""

    def test_oude_regeling_pendelt_bij_trage_batterij(self) -> None:
        net, wissels = gesloten_lus(SPEED_DIRECT)
        assert wissels >= 5, net
        assert max(net[-10:]) - min(net[-10:]) > 1000, net

    @pytest.mark.parametrize("snelheid", [SPEED_CALM, SPEED_NORMAL])
    def test_rustig_en_normaal_komen_tot_rust(self, snelheid: str) -> None:
        net, wissels = gesloten_lus(snelheid)
        assert wissels == 0, net
        assert min(net) >= -50, net  # nooit noemenswaardig accustroom het net op
        assert all(0 <= p <= 60 for p in net[-10:]), net

    def test_snel_wisselt_niet_van_richting(self) -> None:
        net, wissels = gesloten_lus(SPEED_FAST, cycli=80)
        assert wissels == 0, net
        assert all(-60 <= p <= 60 for p in net[-10:]), net


def kwaliteit_na(opdrachten: list[float], stap: float = 3.0) -> tuple[Regelkwaliteit, float]:
    k = Regelkwaliteit()
    t = 0.0
    for o in opdrachten:
        k.meet(20, o, t)
        t += stap
    return k, t - stap


class TestRegelkwaliteit:
    def test_pendelen_wordt_herkend(self) -> None:
        # Typisch "hunten": elke bijsturing de andere kant op, met grote slagen.
        k, t = kwaliteit_na([1500, 100, 2400, 0] * 8)
        assert k.genoeg_gegevens(t)
        assert k.pendelt(), k.omkeringen_per_minuut

    def test_rustig_bijsturen_is_geen_pendelen(self) -> None:
        # In stapjes naar 1500 W, dan naar 400 W (waterkoker uit), dan weer stabiel.
        k, t = kwaliteit_na(
            [600, 960, 1176, 1305, 1383, 1430, 1450] + [1450] * 10 + [830, 580, 480, 440, 420] + [420] * 10
        )
        assert k.genoeg_gegevens(t)
        assert not k.pendelt(), k.omkeringen_per_minuut

    def test_kleine_schommelingen_tellen_niet(self) -> None:
        k, _ = kwaliteit_na([1000, 1150, 1000, 1150] * 10)
        assert not k.pendelt(), k.omkeringen_per_minuut

    def test_eerst_genoeg_gegevens(self) -> None:
        k = Regelkwaliteit()
        k.meet(0, 500, 0)
        assert not k.genoeg_gegevens(10)
        for t in range(3, 34, 3):
            k.meet(0, 500, t)
        assert k.genoeg_gegevens(33)
        assert not k.genoeg_gegevens(33 + 61)  # al een minuut niets gemeten

    def test_lange_pauze_begint_opnieuw(self) -> None:
        k, t = kwaliteit_na([1500, 100, 2400, 0] * 8)
        assert k.pendelt()
        k.meet(0, 500, t + 300)
        assert not k.pendelt()
        assert not k.genoeg_gegevens(t + 300)


class TestAfwijkingen:
    def test_gemiddelde_en_grootste_over_vijf_minuten(self) -> None:
        a = Afwijkingen()
        assert a.gemiddelde(0) is None and a.grootste(0) is None
        for t, afwijking in enumerate([40, -60, 20, -800, 0]):
            a.meet(afwijking, t * 10)
        assert a.gemiddelde(40) == pytest.approx(184)  # (40 + 60 + 20 + 800 + 0) / 5
        assert a.grootste(40) == 800  # teruglevering telt net zo goed als afname
        # Vijf minuten later zijn de oude metingen vergeten.
        a.meet(10, 340)
        assert a.grootste(340) == 10
        assert a.gemiddelde(700) is None
        a.meet(30, 700)
        a.reset()
        assert a.grootste(700) is None

