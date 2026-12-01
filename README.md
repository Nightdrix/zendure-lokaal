# Zendure Lokaal

Je Zendure-thuisbatterij **100% lokaal** in Home Assistant, ingesteld met een paar klikken.
Er is geen Zendure-account, geen cloud, geen YAML en geen automatisering nodig.
Werkt direct samen met de **planner van [Energienerds.nl](https://energienerds.nl/)**.

Gemaakt voor de **SolarFlow 3000 Mix AC+**. Omdat de lokale API (zenSDK) hetzelfde is, zou hij ook moeten werken met
de SolarFlow 4000 Mix, 2400 AC / AC+ / Pro, 1600 AC+ en 800 Pro / Plus.

> ✅ **Getest met een echte batterij.** Zendure Lokaal draait in de praktijk op een **SolarFlow 3000 Mix AC+**, samen
> met het Energienerds-dashboard (de planner). Daarnaast zijn er 105 automatische tests met een gesimuleerde batterij.
> De andere modellen hierboven zijn nog niet met een echte batterij getest. Heb je er een? Laat je ervaring achter via
> [Issues](https://github.com/Nightdrix/zendure-lokaal/issues).

![Voorbeeld-dashboard](images/07-dashboard.png)
<sub>*Voorbeeld-dashboard. De schermafbeeldingen komen uit een testopstelling met een gesimuleerde batterij. Meer schermen staan onder [Zo ziet het eruit](#zo-ziet-het-eruit).*</sub>

## Waarom dit pakket?

Ik wilde dat ook een **SolarFlow 3000 Mix AC+** lokaal samenwerkt met de planner van Energienerds, en dat iedereen hem kan
instellen, ook zonder technische kennis. Dus geen YAML-bestanden, geen `configuration.yaml` en geen automatiseringen
plakken: alles gaat via het gewone instelscherm van Home Assistant, met uitleg in begrijpelijk Nederlands.

## Voordelen

- **In een paar minuten klaar**: installeren via HACS, daarna drie schermen doorlopen.
- **Batterij wordt automatisch gevonden** op je netwerk. Je kunt ook zelf het IP-adres invullen, en dat wordt meteen gecontroleerd.
- **Eén instelscherm**, met bij elke instelling uitleg en een advieswaarde. De standaardwaarden werken voor de meeste mensen meteen.
- **Nul op de meter ingebouwd**. Er is geen losse automatisering nodig: de batterij laadt met je zonne-overschot en levert stroom als je huis verbruikt.
- **Rustige regeling, zelf in te stellen**. Met één keuzelijst (*Regelsnelheid*) bepaal je hoe snel de batterij bijstuurt. Standaard stuurt hij in kleine stapjes bij, zodat hij niet heen en weer gaat pendelen. Wil je het precies zelf afstellen? Dat kan met schuifjes, ook op je dashboard onder het tandwiel (⚙️).
- **Past zich aan je meter aan**. De regeling meet zelf hoe vaak je slimme meter een nieuwe waarde geeft, en wacht daar op. Zo gaat het ook goed met een meter die maar eens per 10 seconden ververst.
- **Je ziet of het goed gaat**. De sensor *Regelkwaliteit* laat zien of de regeling stabiel is of pendelt, en
  *Gemiddelde afwijking* en *Grootste afwijking* laten in watt zien hoe ver je meter van nul af zit. Pendelt hij
  toch 10 minuten lang? Dan krijg je een melding onder *Reparaties* die hem met één klik rustiger zet.
- **Werkt met de Energienerds-planner**. Eén knop koppelt de planner aan je batterij, en daarna stel je per uur in wat de batterij doet.
- **100% lokaal**: geen Zendure-account en geen cloud, en het werkt ook als het internet even weg is.
- **Veilig**: de batterij stopt als de slimme meter wegvalt, wordt stilgezet als Home Assistant herstart en gaat in stand-by als hij niets te doen heeft (bespaart ± 19 W).
- **Klaar voor het Energie-dashboard**, met energietellers voor laden, ontladen, het net en de zonnepanelen.
- **Rendement in beeld**: hoeveel procent je terugkrijgt van wat erin ging, over de laatste 7 dagen en in totaal.
- **Updates via HACS**: je krijgt vanzelf een melding als er een nieuwe versie is.

## Gebaseerd op het werk van anderen

Dit pakket is niet uit het niets ontstaan. Het bouwt voort op:

- **[Zendure-HA-zenSDK van Gielz1986](https://github.com/Gielz1986/Zendure-HA-zenSDK)**. Daaruit komt de kennis hoe je een
  Zendure-batterij volledig lokaal via de zenSDK-API aanstuurt. Het gaat om:
  - welke instellingen je naar de batterij stuurt en hoe (`acMode`, `inputLimit`, `outputLimit`, `socSet`/`minSoc`, `gridReverse`);
  - het werkgeheugen-trucje (`smartMode`), zodat het flashgeheugen niet slijt;
  - de stand-by tegen sluipverbruik;
  - de noodstop als de P1-meter wegvalt;
  - de capaciteit per accupakket, ook voor de 3000 Mix;
  - de beproefde advieswaarden voor startdrempels en marges.

  Zonder dat werk was dit pakket er niet geweest.
- **[De officiële Zendure-integratie](https://github.com/Zendure/Zendure-HA)**. Daaruit komen de bedrijfsmodi en de opbouw van de
  knoppen (zodat de Energienerds-planner ermee werkt), het rekenprincipe van de nul-op-de-meter-regeling en het herkennen
  van accupakketten aan hun serienummer.
- **[De planner van Energienerds.nl](https://github.com/Mediacj/zendure-schedule)**: het dashboard waarmee je per uur plant.
- **[Omnibattery](https://github.com/ffunes/Omnibattery)**. Uit die integratie komen een paar regel-ideeën: een
  controlesensor die laat zien of de regeling pendelt, en de korte pauze tussen laden en ontladen. Ik heb ze op mijn eigen
  manier uitgewerkt en eerst in een simulatie getest. Er is geen code overgenomen.

Dit pakket voegt daar vooral **gebruiksgemak** aan toe: alles in één integratie, in te stellen via het scherm, met uitleg erbij.

---

## Zo ziet het eruit

> ℹ️ De schermafbeeldingen hieronder komen uit een **testopstelling**: een echte Home Assistant met een
> **gesimuleerde** SolarFlow 3000 Mix AC+ en P1-meter. Daardoor zie je bijvoorbeeld `127.0.0.1:8080` als adres
> en `HOA3MIX0000TEST` als serienummer. Bij jou staan daar het IP-adres en serienummer van je eigen batterij.

**Stap 1 – Batterij koppelen.** Laat het veld leeg om automatisch te zoeken, of vul het IP-adres in.

<img src="images/01-batterij-koppelen.png" alt="Batterij koppelen (testopstelling)" width="480">

**Stap 2 – Slimme meter kiezen.** Hij laat meteen zien welke batterij hij heeft gevonden.

<img src="images/02-slimme-meter.png" alt="Slimme meter kiezen (testopstelling)" width="480">

**Stap 3 – Hoe mag de batterij werken?** De standaardwaarden zijn goed, dus je klikt gewoon op *Verzenden*.

<img src="images/03-instellingen.png" alt="Instellingen (testopstelling)" width="480">

**Klaar.** De batterij en de accupakketten verschijnen als apparaten.

<img src="images/04-klaar.png" alt="Apparaten aangemaakt (testopstelling)" width="330">

<details>
<summary><b>Apparaatpagina</b>: alle knoppen en sensoren (testopstelling)</summary>

![Apparaatpagina (testopstelling)](images/05-apparaat.png)
</details>

<details>
<summary><b>Configureren</b>: alle instellingen met uitleg (testopstelling)</summary>

<img src="images/06-configureren.png" alt="Configureren (testopstelling)" width="480">
</details>

---

## Wat heb je nodig?

- Home Assistant **2025.2 of nieuwer**
- Een Zendure-batterij met lokale API (zenSDK)
- Een slimme meter in Home Assistant, bij voorkeur een **HomeWizard P1**
- In de Zendure-app: **HEMS uitgeschakeld**

---

## Stap 0 – Zorg dat maar één systeem de batterij aanstuurt (belangrijk!)

Stuur je de batterij nu al op een andere manier aan vanuit Home Assistant, bijvoorbeeld met een eigen automatisering,
een YAML-pakket of een andere Zendure-integratie? Zet dat dan eerst uit:

1. Ga naar **Instellingen → Automatiseringen** en zet automatiseringen die de batterij aansturen uit.
2. Heb je een YAML-pakket voor je Zendure in de map `packages`? Haal dat bestand weg.
3. Gebruik je een andere Zendure-integratie, of iets als Omnibattery? Zet de sturing daarvan uit, of verwijder de integratie.
   Twee systemen die tegelijk regelen, vechten tegen elkaar: de batterij gaat dan eindeloos heen en weer.
4. Herstart Home Assistant.

> Tip: kaarten op je dashboard die de oude entiteiten gebruikten, vervang je door de planner-kaart (stap 3).

---

## Stap 1 – Installeren

### Manier A: via HACS (aanbevolen – je krijgt ook updates)

1. Klik op deze knop (op een apparaat waarop je Home Assistant kunt openen):

   [![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Nightdrix&repository=zendure-lokaal&category=integration)

   Werkt de knop niet? Open dan **HACS → ⋮ (rechtsboven) → Aangepaste repositories**, plak
   `https://github.com/Nightdrix/zendure-lokaal`, kies type **Integratie** en klik op **Toevoegen**.
2. Klik op **Downloaden** en daarna nog een keer op **Downloaden**.
3. Herstart Home Assistant (**Instellingen → Systeem → rechtsboven ⏻ → Home Assistant opnieuw opstarten**).

### Manier B: map kopiëren (zonder HACS)

1. Download `zendure_lokaal-x.x.x.zip` bij de nieuwste [release](https://github.com/Nightdrix/zendure-lokaal/releases/latest) en pak hem uit.
2. Installeer in Home Assistant de add-on **Samba share** (Instellingen → Add-ons → Add-on winkel), vul een gebruikersnaam en wachtwoord in en start hem.
3. Open op je Windows-pc de Verkenner en typ in de adresbalk: `\\homeassistant.local\config`
4. Open de map `custom_components`. Bestaat die nog niet? Maak hem dan aan.
5. Kopieer de uitgepakte map **`zendure_lokaal`** daarin.
   Je hebt dan: `config/custom_components/zendure_lokaal/manifest.json` (enz.)
6. Herstart Home Assistant.

---

## Stap 2 – Batterij koppelen

1. Ga naar **Instellingen → Apparaten & diensten → Integratie toevoegen** en zoek op **Zendure Lokaal**.
2. **IP-adres**: laat het veld leeg en klik op *Verzenden*. De batterij wordt dan automatisch gezocht.
   Wordt hij niet gevonden? Vul het IP-adres in. Dat staat in de Zendure-app onder je batterij → ⚙️ → *Apparaatinformatie*.
3. **Slimme meter**: kies de vermogenssensor van je P1-meter. Bij een HomeWizard heet die *Vermogen* of *Power*.
4. **Instellingen**: de standaardwaarden zijn goed, dus klik gewoon op *Verzenden*.

Klaar! De batterij doet nu **nul op de meter**: hij laadt met je zonne-overschot en levert stroom als je huis verbruikt.

💡 Tip: geef de batterij in je router een **vast IP-adres**. Krijgt hij toch een ander adres, ga dan naar
*Zendure Lokaal → ⋮ → Opnieuw configureren*.

---

## Stap 3 – Energienerds-planner (het dashboard)

Met de planner van Energienerds stel je per uur in wat de batterij moet doen, bijvoorbeeld *goedkoop laden*, *duur ontladen* of *nul op de meter*.

1. Installeer de planner via HACS:
   [![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?repository=zendure-schedule&category=integration&owner=Mediacj)
   Herstart daarna Home Assistant.
2. Ga naar **Instellingen → Apparaten & diensten → Zendure Lokaal** en open je batterij (het apparaat).
3. Klik onder *Configuratie* op **Koppel aan Energienerds-planner** → *Indrukken*.
   De planner wordt nu automatisch met de juiste knoppen ingesteld.
4. Zet de planner op een dashboard. Dat kan op twee manieren:
   - **Als kaart op een bestaand dashboard:** ✏️ (bewerken) → **Kaart toevoegen** → zoek op **schedule** → kies
     *Zendure Schedule*. Staat hij er niet tussen? Ververs de pagina met **Ctrl+F5**.
   - **Als compleet nieuw dashboard (planner + batterij-overzicht + grafieken + een tabblad ⚙️ met alle instellingen):**
     *Instellingen → Dashboards → Dashboard toevoegen → Nieuw dashboard vanaf nul*. Kies als pictogram
     `mdi:home-battery`, dan staat er een batterijtje in de zijbalk. Open het dashboard, klik op ✏️ en
     dan op **⋮ → Ruwe configuratie-editor**. Selecteer alles (Ctrl+A), plak de inhoud van
     [`dashboard_met_planner.yaml`](dashboard_met_planner.yaml) eroverheen en klik op **Opslaan**.

> **Configuratiefout bij het plakken?** Het voorbeeld op de site van Energienerds (`type: custom:zendure-schedule`) is
> **één losse kaart**. Die hoort bij *Kaart toevoegen → Handmatig*, niet in de *Ruwe configuratie-editor*. De ruwe
> editor verwacht een heel dashboard dat begint met `views:`. Gebruik daar dus
> [`dashboard_met_planner.yaml`](dashboard_met_planner.yaml).
>
> **Melding "Custom element doesn't exist: zendure-schedule"?** Dan is de planner nog niet gekoppeld of nog niet
> geladen. Druk eerst op **Koppel aan Energienerds-planner** (punt 3), herstart Home Assistant en ververs de pagina
> met **Ctrl+F5**. In de Home Assistant-app op je telefoon: *Instellingen → Companion-app → Probleemoplossing →
> Frontend-cache resetten*.
>
> **Gaat de schuif van de planner niet verder dan 2400 W?** Het hoogste vermogen op die schuif staat in de kaart zelf
> (`max_power`). In [`dashboard_met_planner.yaml`](dashboard_met_planner.yaml) is dat 3000 W, het maximum van de
> SolarFlow 3000 Mix AC+. Heb je een andere batterij, kijk dan op de apparaatpagina onder *Diagnostisch* bij
> **Max. ontlaadvermogen apparaat**, en zet `max_power` op dat getal. Staat daar zelf 2400? Dan is je batterij op
> 2400 W ingesteld (bijvoorbeeld in de Zendure-app). Kijk ook bij **Zendure Lokaal → Configureren →
> Maximaal ontlaadvermogen**.

<details>
<summary>Liever handmatig koppelen? Dit vul je in bij de planner</summary>

| Veld in de planner | Kies deze entiteit van je batterij |
|---|---|
| Bedrijfsmodus | **Bedrijfsmodus** (`select.…_bedrijfsmodus`) |
| AC mode select (input/output) | **AC-modus** (`select.…_ac_modus`) |
| Laadvermogen (input_limit) | **Laadvermogen** (`number.…_laadvermogen`) |
| Ontlaadvermogen (output_limit) | **Ontlaadvermogen** (`number.…_ontlaadvermogen`) |
| Max SOC bij laden | **Maximaal laadniveau** (`number.…_maximaal_laadniveau`) |
| Min SOC bij ontladen | **Minimaal laadniveau** (`number.…_minimaal_laadniveau`) |

Alle andere velden kun je op de standaardwaarde laten staan.
</details>

---

## De bedrijfsmodi

Je kiest de modus zelf via **Bedrijfsmodus**, of de planner doet het per uur voor je.

| Modus | Wat doet de batterij? | Planner-knop |
|---|---|---|
| **Nul op de meter** | Laadt met overschot en ontlaadt bij verbruik, zodat je meter rond 0 W blijft | NOM |
| **Slim ontladen** | Alleen ontladen naar je verbruik, nooit laden | SLM-O |
| **Slim laden** | Alleen laden met overschot, nooit ontladen uit de accu | SLM-L |
| **Alleen zonne-energie opslaan** | Alleen laden met overschot en nooit stroom leveren | – |
| **Vast vermogen** | Laadt of ontlaadt met een vast vermogen (schuifje *Vast vermogen*) | – |
| **Uit** | Doet niets automatisch. Wordt door de planner gebruikt voor *Laden*, *Ontladen* en *Uit* | Laden / Ontladen / Uit |

### Veiligheid ingebouwd
- **P1-meter weg?** Na een minuut stopt de batterij en krijg je een melding. Werkt de meter weer, dan gaat hij vanzelf verder.
- **Home Assistant uit of herstart?** De batterij wordt eerst stilgezet, zodat hij niet blijft doorgaan met een oud vermogen.
- **15 minuten niets te doen?** Dan gaat de batterij in diepe stand-by. Dat bespaart ongeveer 19 W sluipverbruik.
- **HEMS per ongeluk aan?** Dan zie je een melding onder *Instellingen → Reparaties*.
- Alle snelle bijsturingen gaan naar het werkgeheugen van de batterij, dus zijn flashgeheugen slijt niet.

---

## Instellingen aanpassen

Ga naar **Instellingen → Apparaten & diensten → Zendure Lokaal → Configureren**. Daar vind je:

- je slimme meter en het maximale laad- en ontlaadvermogen;
- onder **Geavanceerd** de fijnafstelling. Elke instelling heeft uitleg en een advieswaarde:

| Instelling | Advies | Uitleg |
|---|---|---|
| Ontladen begint vanaf | 100 W | Pas ontladen als het huis minstens zoveel van het net haalt |
| Laden begint vanaf | 300 W | Pas laden als je minstens zoveel teruglevert |
| Restafname tijdens ontladen | 10 W | Voorkomt dat accu-stroom het net op gaat |
| Restteruglevering tijdens laden | 50 W | Voorkomt dat je met net-stroom laadt |
| Naar stand-by na | 15 min | 0 = nooit |
| Bijsturen elke | 5 s | Hoe vaak de batterij wordt bijgestuurd |
| Capaciteit | 0 | 0 = automatisch; alleen invullen als de sensor *Capaciteit* niet klopt |

### Regelsnelheid (tegen pendelen)

Pendelt de batterij, dus schiet het vermogen steeds heen en weer of wisselt hij telkens tussen laden en ontladen? Pas
dan de **Regelsnelheid** aan. Die vind je op het voorbeeld-dashboard onder het tandwiel (⚙️), en op de
apparaatpagina van je batterij onder *Configuratie* (`select.…_regelsnelheid`). Je ziet het effect meteen; Home
Assistant hoeft niet opnieuw te starten.

| Regelsnelheid | Wanneer kiezen? |
|---|---|
| **Rustig** | Pendelt hij bij *Normaal* nog steeds? Dan stuurt hij in nog kleinere stapjes bij en wacht hij langer op de meter. |
| **Normaal** (aanbevolen) | Voor de meeste meters en batterijen. Reageert snel op een grote verbruiker, en stuurt daarna in rustige stapjes bij. |
| **Snel** | Voor een snelle, strakke meter die elke seconde ververst, zoals een Shelly Pro 3EM. |
| **Direct** | Alles in één keer bijsturen, zonder grens. Alleen als het bij jou daarmee al goed ging. |
| **Aangepast** | Je eigen waarden. Dit wordt het vanzelf zodra je een van de schuifjes hieronder verschuift. |

Waarom pendelt een batterij? De Zendure reageert pas na een paar seconden op een nieuwe instelling, en de P1-meter loopt
vaak ook een paar seconden achter. Wie dan in één keer het hele verschil bijstuurt, schiet door. De volgende keer
schiet hij de andere kant op door, en zo blijft hij heen en weer gaan. Bij *Normaal* en *Rustig* gebeurt dit niet:

- per keer wordt maar een deel van het verschil bijgestuurd, en nooit meer dan de *maximale stap*;
- kleine verschillen worden genegeerd (*Normaal* 25 W, *Rustig* 40 W);
- tussen laden en ontladen staat de batterij eerst even stil;
- na elke bijsturing wacht de regeling tot de batterij de nieuwe instelling echt uitvoert, én tot de meter daarna een
  nieuwe waarde heeft gegeven. Hoe vaak je meter ververst, meet de regeling zelf.

Gaat er ineens een grote verbruiker aan, zoals een waterkoker, terwijl de batterij al even stabiel stond? Dan reageert
hij wel meteen.

**P1-meter die maar eens per 10 seconden ververst?** Oudere meters (DSMR 4) geven maar elke 10 seconden een nieuwe waarde,
vaak ook nog het gemiddelde over die 10 seconden. Home Assistant leest ze vaak vaker uit, en krijgt dan steeds dezelfde
oude waarde opnieuw. De regeling ziet zelf hoe vaak je meter ververst (bij de sensor *Regelkwaliteit*, onder *Meter
ververst elke*). Na een bijsturing wacht hij dan op een meterstand die zeker ná de reactie van de batterij is gemeten.
De batterij reageert met zo'n meter wel trager, maar blijft rustig.
💡 Heb je ook een **Shelly (Pro) 3EM** die je hele aansluiting meet (alle fases, op de hoofdkabel)? Kies dan die als
slimme meter bij *Configureren*. Gebruik de sensor met het totale vermogen. Die ververst elke seconde, en dan
reageert de batterij veel sneller.

### Zelf afstellen met schuifjes

Wil je het precies zelf instellen, zoals in Omnibattery? Dat kan op twee plekken:

- **Op je dashboard (het makkelijkst):** de voorbeeld-dashboards hebben een tweede tabblad met een tandwiel (⚙️),
  *Instellingen*. Daar staan de *Regelsnelheid*, de *Regelkwaliteit*, de *afwijking* (zie hieronder), de vijf
  schuifjes (met het getal erbij) en grafieken. Zo zie je meteen wat een aanpassing doet. Gebruik je al een voorbeeld-dashboard van een eerdere
  versie? Plak de nieuwe versie van [`dashboard_met_planner.yaml`](dashboard_met_planner.yaml) dan opnieuw in de
  *Ruwe configuratie-editor*.
- **In Home Assistant:** *Instellingen → Apparaten & diensten → Zendure Lokaal*. Klik op je batterij (bijvoorbeeld
  *SolarFlow 3000 Mix AC+*). In het blok **Configuratie** staan de *Regelsnelheid* en de vijf regelwaarden, als
  invulvakje met het getal erin. (Bij een schuifje verbergt Home Assistant het getal als de kolom smal is, zoals op
  een laptop. Daarom zijn het hier invulvakjes.) Home Assistant zet dat blok altijd onder *Sensoren*; dat kan een
  integratie niet veranderen. Daarom staan de minder belangrijke sensoren onder *Diagnostisch*, zodat
  *Configuratie* zo hoog mogelijk staat.

**Een aanpassing werkt meteen.** Je hoeft niets op te slaan en Home Assistant niet te herstarten: de volgende
bijsturing gebruikt al de nieuwe waarde. Op het dashboard laat je het schuifje los; op de apparaatpagina typ je het getal
en druk je op **Enter** (of klik je ergens anders). Je eigen waarden blijven bewaard na een herstart.

De schuifjes tonen altijd de waarden die nu gebruikt worden. Verschuif je er één, dan springt de Regelsnelheid vanzelf op *Aangepast*. Kies je weer
*Normaal* of *Rustig*, dan krijg je de vaste waarden terug.

| Schuifje | Rustig | Normaal | Snel | Wat doet het? |
|---|---|---|---|---|
| **Regelstap** | 30 % | 50 % | 60 % | Hoeveel van het verschil per keer wordt bijgestuurd. Lager = rustiger, maar trager. (Dit is wat Omnibattery *Kp* noemt.) |
| **Maximale stap** | 400 W | 800 W | 1500 W | Nooit meer dan zoveel watt per bijsturing. Voorkomt grote sprongen. 0 = geen grens. |
| **Dode zone** | 40 W | 25 W | 15 W | Kleinere verschillen worden genegeerd. Hoger = minder vaak bijsturen. |
| **Reactietijd batterij** | 6 s | 5 s | 3 s | Zo lang heeft de batterij nodig om een nieuwe instelling uit te voeren. Daarna wacht de regeling nog tot de meter opnieuw ververst. |
| **Pauze bij wisselen laden/ontladen** | 10 s | 6 s | 4 s | Zo lang staat de batterij stil voordat hij van laden naar ontladen gaat (of andersom). |

**Zo stel je het af:**

- **Pendelt hij?** Zet eerst de *Regelstap* lager (bijvoorbeeld 30 %). Helpt dat niet genoeg, maak dan de *Reactietijd
  batterij* langer (bijvoorbeeld 8 s), en daarna eventueel de *Maximale stap* kleiner.
- **Reageert hij te traag?** Zet de *Regelstap* hoger. Pendelt hij dan, ga dan weer een stapje terug.
- **Stuurt hij steeds een klein beetje bij?** Maak de *Dode zone* groter.
- Verander één ding tegelijk, en kijk een paar minuten naar de sensor *Regelkwaliteit* en de *Gemiddelde
  afwijking* voordat je verder gaat.

### Regelkwaliteit: pendelt hij?

De sensor **Regelkwaliteit** (`sensor.…_regelkwaliteit`) laat zien hoe het regelen gaat:

| Regelkwaliteit | Betekenis |
|---|---|
| **Stabiel** | Alles in orde: de batterij volgt je verbruik rustig. |
| **Pendelt** | De batterij gaat steeds heen en weer (meer, minder, meer ...). Zie hieronder. |
| **Op maximaal vermogen** | Je verbruik of overschot is groter dan de batterij aankan. Dat is geen fout. |
| **Wacht** | Er is nu niets te doen, bijvoorbeeld door de startdrempel, of omdat de accu vol of leeg is. |
| **Niet actief** | De bedrijfsmodus is *Uit* of *Vast vermogen*, of de slimme meter geeft geen waarde. |
| **Verzamelt gegevens** | Net gestart; na ongeveer een halve minuut regelen volgt een oordeel. |

**Pendelt hij 10 minuten lang?** Dan verschijnt er onder **Instellingen → Reparaties** de melding *De batterij pendelt*.
Klik erop en dan op **Verzenden**: de Regelsnelheid gaat dan op *Rustig*. Pendelt hij ook op *Rustig*? Dan krijg je
een melding om te controleren of er nog een ander systeem de batterij aanstuurt. Een pulserende inductiekookplaat
telt niet als pendelen.

### Afwijking: hoe ver zit je meter van nul af?

Onder *Diagnostisch* (en op het dashboard onder het tandwiel) staan twee getallen in watt, over de **laatste 5 minuten**:

| Sensor | Betekenis |
|---|---|
| **Gemiddelde afwijking** | Hoe ver je slimme meter gemiddeld van het richtpunt af zat, afname en teruglevering bij elkaar. Hoe lager, hoe beter. |
| **Grootste afwijking** | De grootste uitschieter. Een waterkoker die aangaat geeft altijd even een piek, tot de batterij heeft bijgestuurd. |

- Alleen als de batterij echt aan het regelen is. Vraagt je huis meer dan de batterij kan leveren (of is het
  overschot groter dan hij kan laden), dan telt dat niet mee: meer kan hij niet. Ook niet als hij stilstaat
  (startdrempel, accu vol of leeg). Is er de laatste 5 minuten niets gemeten, dan staat er *Onbekend*.
- Elke meterstand telt mee, ook als de regeling er nog niet op reageert omdat hij op de batterij wacht.
- Verander je de regelsnelheid, een schuifje of de bedrijfsmodus, dan begint de meting opnieuw. Zo zie je na 5 minuten
  precies wat de nieuwe instelling doet.
- Wat is een goed getal? In de simulatie, met een rustig verbruik, komt de gemiddelde afwijking uit op 10 à 20 W, ook
  met een meter die maar elke 10 seconden ververst. In een echt huis, waar steeds iets aan- en uitgaat, ligt hij hoger.
  Vergelijk vooral je eigen getallen voor en na een aanpassing.

### Rendement: hoeveel krijg je terug?

Onder *Diagnostisch* (en op het dashboard bij *Energie*) staan **Rendement (7 dagen)** en **Rendement (totaal)**:
hoeveel procent van de stroom die de batterij in ging, er ook weer uit kwam.

- **Erin**: stroom van het net en van de zonnepanelen op de batterij. **Eruit**: stroom naar je huis (en naar het
  off-grid stopcontact). De verliezen bij het laden en ontladen, en wat de batterij zelf verbruikt, gaan er dus af.
- Wat er aan het eind nog in de accu zit, telt mee. Anders zou het rendement na een dag laden heel laag lijken. We
  rekenen dan alsof laden en ontladen even zuinig zijn.
- Er staat pas een getal als er minstens 1 kWh in én uit de batterij is gegaan. Tot die tijd: *Onbekend*.
- *Totaal* telt vanaf de eerste keer dat versie 1.4.0 draaide (zie *Sinds* bij de details). Het blijft bewaard na een
  herstart en na een update.
- Stroom van de zonnepanelen op de batterij gaat maar één keer door de omvormer. Komt veel van je stroom daarvandaan,
  dan is je rendement hoger dan bij alleen laden van het net.

---

## Wat zie je in Home Assistant?

Op de apparaatpagina van je batterij staan onder andere:

- **Laadniveau**, **Status** (Laden / Ontladen / Wacht / Stand-by / Vol / Leeg) en **Beschikbare energie**
- **Accuvermogen**, **Vermogen naar huis**, **Vermogen van het net**, **Zonnepanelen** (+ per ingang)
- **Regelkwaliteit**: stabiel of pendelt (zie [Regelkwaliteit](#regelkwaliteit-pendelt-hij))
- Onder *Diagnostisch*: **Doelvermogen** (wat de regeling op dit moment wil), **Netvermogen (P1)** (wat de regeling
  van je meter leest), **Gemiddelde afwijking** en **Grootste afwijking** (zie [Afwijking](#afwijking-hoe-ver-zit-je-meter-van-nul-af)),
  **Rendement (7 dagen)** en **Rendement (totaal)** (zie [Rendement](#rendement-hoeveel-krijg-je-terug)),
  **Temperatuur**, en de tellers **Energie geladen / ontladen / naar huis / van het net /
  zonnepanelen** voor het *Energie*-dashboard. Ze werken net als de andere sensoren, ook op dashboards en in het
  *Energie*-dashboard.
- Per accupakket een eigen apparaat met laadniveau, temperatuur en celspanningsverschil

**Energie-dashboard** (*Instellingen → Dashboards → Energie*):
- *Thuisbatterij* → energie de batterij in: **Energie geladen**, energie de batterij uit: **Energie ontladen**
- *Zonnepanelen* → **Energie zonnepanelen** (alleen als er panelen op de batterij zitten)

### Voorbeeld-dashboard

Het dashboard van de schermafbeelding bovenaan kun je zelf overnemen. Je hebt er niets extra's voor nodig, alleen
standaardkaarten:

1. Ga naar **Instellingen → Dashboards → Dashboard toevoegen → Nieuw dashboard vanaf nul**. Noem het *Thuisbatterij*
   en kies als pictogram `mdi:home-battery`.
2. Open het nieuwe dashboard → ✏️ (bewerken) → **⋮** → **Ruwe configuratie-editor**.
3. Plak de inhoud van [`dashboard_voorbeeld.yaml`](dashboard_voorbeeld.yaml) en klik op **Opslaan**.

Het dashboard heeft twee tabbladen: de batterij, en een tandwiel (⚙️) met alle instellingen.

Heet jouw batterij anders dan *SolarFlow 3000 Mix AC+*? Vervang dan in de tekst `solarflow_3000_mix_ac` door de naam
die jij ziet (Ctrl+H = zoeken en vervangen).

De **Energienerds-planner** (stap 3) zet je er gewoon als extra kaart bij.

---

## Problemen oplossen

| Probleem | Oplossing |
|---|---|
| *Geen batterij gevonden* | Vul het IP-adres handmatig in (Zendure-app → Apparaatinformatie). Staan Home Assistant en de batterij op hetzelfde netwerk? |
| *Kan de batterij niet bereiken* | Klopt het IP-adres? Geef de batterij een vast IP-adres in je router. |
| Status **Gestopt: geen P1-meter** | Je slimme meter geeft geen waarde. Controleer de P1-meter; de batterij gaat vanzelf verder. |
| Batterij **pendelt** (schiet heen en weer, of wisselt steeds tussen laden en ontladen) | Stuurt er echt niets anders de batterij aan, zoals HEMS, een automatisering of Omnibattery (stap 0)? Zo niet: zet de **Regelsnelheid** op *Rustig* (zie [Regelsnelheid](#regelsnelheid-tegen-pendelen)). De sensor *Regelkwaliteit* laat zien of het helpt. |
| Batterij doet rare dingen | Staat HEMS uit in de Zendure-app? Stuurt er echt niets anders de batterij aan (stap 0)? |
| *Configuratiefout* bij het dashboard | Plak in de *Ruwe configuratie-editor* een heel dashboard ([`dashboard_met_planner.yaml`](dashboard_met_planner.yaml)), geen losse kaart. Zie stap 3. |
| *Custom element doesn't exist: zendure-schedule* | Planner koppelen (stap 3), Home Assistant herstarten, pagina verversen met Ctrl+F5. |
| Kaarten tonen *Entiteit niet beschikbaar* | Je batterij heet anders. Vervang in de dashboard-tekst `solarflow_3000_mix_ac` door de naam die jij ziet (Ctrl+H). |
| Geen icoon bij Zendure Lokaal, maar een leeg plaatje | Het eigen icoon verschijnt vanaf Home Assistant 2026.3. Ververs de pagina met **Ctrl+F5**. |
| Meer details nodig | Zendure Lokaal → ⋮ → **Diagnostische gegevens downloaden**, of zet extra logging aan (zie hieronder). |

```yaml
# configuration.yaml – extra logging
logger:
  default: warning
  logs:
    custom_components.zendure_lokaal: debug
```

---

## Voor de techneuten

- Praat via HTTP met de batterij: `GET /properties/report` en `POST /properties/write` (zenSDK).
- Bedrijfsmodi en entiteiten zijn bewust gelijk aan de officiële [Zendure-HA](https://github.com/Zendure/Zendure-HA)-integratie (`off`, `smart`, `smart_discharging`, `smart_charging`, `acMode`, `inputLimit`, `outputLimit`, `socSet`, `minSoc`), zodat de [Energienerds-planner](https://github.com/Mediacj/zendure-schedule) er zonder aanpassing mee werkt.
- De regeling: `vraag = P1 + (vermogen naar huis − vermogen van net)`, met startdrempels en marges. Daarna wordt afgevlakt
  (`regelaar.afvlakken`): per keer gaat een deel van het verschil naar de batterij (*Normaal* 50 %, *Rustig* 30 %, *Snel*
  60 %), begrensd op de maximale stap (*Normaal* 800 W). Er is een dode zone, en bij een richtingwissel staat de batterij
  eerst even stil. Is de laatste bijsturing lang genoeg geleden (2 × wachttijd + 2 s), dan staat de batterij stabiel en
  gaat het hele verschil in één keer, wel binnen de maximale stap.
- Wachttijd = reactietijd van de batterij + het gemeten meterinterval: de mediaan van de tijd tussen de laatste twaalf
  echte waardeveranderingen van de P1-sensor. Een meterstand telt pas als hij minstens zo lang ná de laatste bijsturing
  veranderd is (`last_changed`). Een waarde die langer dan één meterinterval gelijk blijft, geldt als bevestigd.
  Zo reageert de regeling niet op een verouderde of opnieuw gemelde meterstand.
- Afgestemd met simulaties (`regelaar.REGELPROFIELEN`): een meter die elke 1, 5 en 10 s ververst (momentopname of
  gemiddelde), en een batterij die na 3 tot 8 s reageert. Bij een meter van 10 s en een trage batterij daalt de onrust
  daarmee van 220 naar 59 (gemiddelde verandering van het accuvermogen per 5 s, in W). Het aantal richtingwisselingen
  gaat van 13 terug naar de natuurlijke 6 per 25 minuten.
- `tests/test_integratie.py::test_trage_batterij_en_meter_pendelen` laat het verschil zien. De batterij reageert daarin pas
  na 3 s, de P1-meter loopt 2 s achter en het verbruik schommelt ±20 W. De oude regeling (versie 1.0) wisselt dan in 150 s
  70 keer van richting, met uitschieters van −900 tot +3900 W. *Normaal* komt met 8 bijsturingen tot rust tussen −8 en
  +31 W.
- Regelkwaliteit (`regelaar.Regelkwaliteit`) telt hoe vaak per minuut de opdracht aan de batterij met een slag van minstens
  300 W van richting omkeert (gemiddeld over ongeveer een minuut). Vanaf 8 keer per minuut heet dat *Pendelt*. Die grens
  is afgestemd met simulaties van een druk huishouden (waterkoker, magnetron, wolken en een pulserende inductiekookplaat).
  De oude regeling wordt dan bij een achterlopende meter 66 % van de tijd als pendelend herkend. *Normaal* en *Rustig*
  geven hoogstens 2 % vals alarm, en dat in korte stukjes. De melding komt pas na 10 minuten onafgebroken pendelen.
- Uitgeprobeerd en niet overgenomen: het sprong-detectie-idee uit Omnibattery (meteen vol bijsturen als een grote sprong
  bij de volgende meting bevestigd wordt) en een ruisfilter op de meter. In de simulaties scheelde dat hooguit een paar
  procent, en bij een achterlopende meter werd het iets slechter.
- Testen zonder echte batterij: `tests/fake_zendure.py` simuleert een SolarFlow 3000 Mix AC+ (accu, panelen, huisverbruik, P1).

```powershell
pip install pytest-homeassistant-custom-component
pytest
```

Met dank aan [Gielz1986](https://github.com/Gielz1986/Zendure-HA-zenSDK), de makers van de [officiële Zendure-integratie](https://github.com/Zendure/Zendure-HA) en [Energienerds.nl](https://energienerds.nl/) (zie *Gebaseerd op het werk van anderen* bovenaan).
