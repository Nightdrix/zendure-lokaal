"""Rendement: wat er uit de batterij komt van wat erin ging."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from custom_components.zendure_lokaal.rendement import Rendement, Teller

DAG = date(2026, 12, 1)
UUR = 3600.0


def voer(r: Rendement, erin: float, eruit: float, accu: float, uren: float, start: float, dag: date = DAG) -> float:
    """Constant vermogen gedurende een aantal uren, met een meting per minuut. Geeft de eindtijd."""
    t = start
    for _ in range(round(uren * 60)):
        r.meet(erin, eruit, accu, t, dag)
        t += 60
    r.meet(erin, eruit, accu, t, dag)
    return t


class TestTeller:
    def test_hele_cyclus(self) -> None:
        # 2 kWh erin, 1,805 kWh eruit, accu weer even vol als aan het begin: 90,25 %.
        assert Teller(erin=2, eruit=1.805, opgeslagen=0).rendement() == pytest.approx(0.9025)

    def test_halverwege_telt_wat_nog_in_de_accu_zit_mee(self) -> None:
        # Laden met 95 % (4 kWh -> 3,8 kWh), de helft weer ontladen met 95 %.
        assert Teller(erin=4, eruit=1.805, opgeslagen=1.9).rendement() == pytest.approx(0.9025)

    def test_accu_werd_leger(self) -> None:
        # Begon vol: 1 kWh erin, maar er kwam ook 0,95 kWh uit de voorraad.
        teller = Teller(erin=1, eruit=0.9025 + 0.9025, opgeslagen=-0.95)
        assert teller.rendement() == pytest.approx(0.9025)

    def test_te_weinig_gegevens(self) -> None:
        assert Teller(erin=0.5, eruit=0.4).rendement() is None
        assert Teller(erin=3, eruit=0, opgeslagen=2.85).rendement() is None


class TestRendement:
    def test_laden_en_ontladen(self) -> None:
        r = Rendement()
        t = voer(r, 1000, 0, 950, 2, 0)  # laden: 2 kWh van het net, 1,9 kWh de accu in
        assert r.totaal.erin == pytest.approx(2, abs=0.02)
        assert r.totaal.rendement() is None  # er is nog niets uitgekomen
        voer(r, 0, 902.5, -950, 2, t + 60)
        assert r.totaal.rendement() == pytest.approx(0.9025, abs=0.005)
        assert r.week(DAG).rendement() == pytest.approx(0.9025, abs=0.005)
        assert r.sinds == "2026-12-01"

    def test_lang_gat_telt_niet(self) -> None:
        r = Rendement()
        r.meet(1000, 0, 950, 0, DAG)
        r.meet(1000, 0, 950, 60, DAG)
        r.meet(1000, 0, 950, 60 + 3600, DAG)  # een uur niets gehoord (HA uit)
        assert r.totaal.erin == pytest.approx(1000 * 60 / 3_600_000)

    def test_week_vergeet_oude_dagen_totaal_niet(self) -> None:
        r = Rendement()
        t = voer(r, 1000, 0, 950, 2, 0, DAG)
        voer(r, 0, 902.5, -950, 2, t + 60, DAG)
        later = DAG + timedelta(days=7)
        t = voer(r, 2000, 0, 1900, 1, 10 * 24 * UUR, later)
        voer(r, 0, 1700, -1900, 1, t + 60, later)  # deze week een slechtere cyclus
        assert r.week(later).rendement() == pytest.approx(0.85, abs=0.005)
        assert 0.85 < r.totaal.rendement() < 0.9025
        assert min(r.dagen) > DAG.isoformat()

    def test_bewaren_en_terughalen(self) -> None:
        r = Rendement()
        t = voer(r, 1000, 0, 950, 2, 0)
        voer(r, 0, 902.5, -950, 2, t + 60)
        terug = Rendement.van_dict(r.naar_dict())
        assert terug.totaal == r.totaal
        assert terug.week(DAG) == r.week(DAG)
        assert terug.sinds == r.sinds
        assert Rendement.van_dict(None).totaal == Teller()
        assert Rendement.van_dict({"totaal": "kapot"}).totaal == Teller()
