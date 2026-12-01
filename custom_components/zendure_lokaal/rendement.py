"""Rendement van de batterij: hoeveel er uit komt van wat erin ging (los van Home Assistant te testen).

Erin: van het net (AC) en van de zonnepanelen op de batterij.
Eruit: naar het huis (AC) en naar het off-grid stopcontact.
Opgeslagen: wat er netto in de accu bij is gekomen (of uit is gegaan).

Wat er aan het eind van een periode nog in de accu zit, heeft nog geen stroom opgeleverd.
Dat zou het rendement te laag maken (of te hoog, als de accu juist leger werd). Daarom
rekenen we het mee, alsof laden en ontladen even zuinig zijn: per stap gaat er een factor
s af (rendement = s²). Dan geldt: erin·s − eruit/s = opgeslagen, oftewel
erin·s² − opgeslagen·s − eruit = 0.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Any

MAX_GAT = 300.0  # s: langer niets gemeten (bijvoorbeeld HA was uit)? Dan niet bijtellen.
MIN_KWH = 1.0  # pas een rendement als er minstens zoveel in én uit is gegaan
DAGEN = 7


@dataclass
class Teller:
    erin: float = 0.0  # kWh
    eruit: float = 0.0  # kWh
    opgeslagen: float = 0.0  # kWh, netto de accu in (negatief = de accu werd leger)

    def optellen(self, ander: Teller) -> None:
        self.erin += ander.erin
        self.eruit += ander.eruit
        self.opgeslagen += ander.opgeslagen

    def rendement(self) -> float | None:
        """Rendement als fractie (0,9 = 90 %), of None als er nog te weinig door de batterij ging."""
        if self.erin < MIN_KWH or self.eruit < MIN_KWH:
            return None
        s = (self.opgeslagen + math.sqrt(self.opgeslagen**2 + 4 * self.erin * self.eruit)) / (2 * self.erin)
        return s * s


@dataclass
class Rendement:
    """Telt energie per dag (voor de laatste 7 dagen) en in totaal."""

    totaal: Teller = field(default_factory=Teller)
    sinds: str | None = None  # ISO-datum van de eerste meting
    dagen: dict[str, Teller] = field(default_factory=dict)  # ISO-datum -> teller
    _laatst: float | None = None
    _vorige: tuple[float, float, float] = (0.0, 0.0, 0.0)

    def meet(self, erin_w: float, eruit_w: float, accu_w: float, tijd: float, dag: date) -> None:
        """Eén meting: vermogens in W (accu_w: + = de accu in), tijd in seconden, en de datum."""
        nu = (max(0.0, erin_w), max(0.0, eruit_w), accu_w)
        if self.sinds is None:
            self.sinds = dag.isoformat()
        if self._laatst is not None and 0 < (dt := tijd - self._laatst) <= MAX_GAT:
            stuk = Teller(*((a + b) / 2 * dt / 3_600_000 for a, b in zip(self._vorige, nu, strict=True)))
            self.totaal.optellen(stuk)
            self.dagen.setdefault(dag.isoformat(), Teller()).optellen(stuk)
            oudste = (dag - timedelta(days=DAGEN - 1)).isoformat()
            for oud in [d for d in self.dagen if d < oudste]:
                del self.dagen[oud]
        if self._laatst is None or tijd > self._laatst:
            self._laatst = tijd
            self._vorige = nu

    def week(self, vandaag: date) -> Teller:
        """De laatste 7 dagen, vandaag meegerekend."""
        oudste = (vandaag - timedelta(days=DAGEN - 1)).isoformat()
        week = Teller()
        for dag, teller in self.dagen.items():
            if oudste <= dag <= vandaag.isoformat():
                week.optellen(teller)
        return week

    # ------------------------------------------------------------- bewaren
    def naar_dict(self) -> dict[str, Any]:
        return {
            "totaal": asdict(self.totaal),
            "sinds": self.sinds,
            "dagen": {dag: asdict(teller) for dag, teller in self.dagen.items()},
        }

    @classmethod
    def van_dict(cls, data: dict[str, Any] | None) -> Rendement:
        if not data:
            return cls()
        try:
            return cls(
                totaal=Teller(**data["totaal"]),
                sinds=data.get("sinds"),
                dagen={dag: Teller(**t) for dag, t in data.get("dagen", {}).items()},
            )
        except (KeyError, TypeError):
            return cls()
