# Changelog

## 0.5.44 — 2026-12-16

- Efterkontrollen av en obekräftad borttagning låter sig inte längre luras
  av aggregatorns egna scheman med samma tjänst. Den 16 december togs vår
  urladdning 17/12 14:30–20:30 bort, men Gatewayn bekräftade det inte, och
  aggregatorns Fixed Peak Shaving 15:00–22:00 räknades som "kanske vårt
  schema". Därför gick borttagningen inte att bekräfta, och efter omstarten
  stod styrningen avstängd tills urladdningens tid skulle ha gått ut. Nu
  räknas ett överlappande schema med samma tjänst som möjligen vårt bara om
  det har samma start, slut eller längd, eller inte är fullständigt läst.

## 0.5.43 — 2026-12-16

- Prisoptimeringen slutar ta aggregatorns FCR-D Down när aggregatorn tar
  tillbaka tiden. Den 14 december kortades FCR-D Down 15–24 till 19:30–24 för
  en försäljning på 5,5–5,9 kr/kWh, men aggregatorn lade in nya FCR-D
  Down-scheman varje timme från hh:05 över våra, så bara fem minuter såldes.
  Nu märks det (ett nytt FCR-D Down-schema i den tid vi tog, eller FCR-D Down
  som körs där), tiden räknas som FCR-D Down igen så att planen läggs runt
  den, och FCR-D Down tas inte igen på 7 dagar. Loggas med orsak; attributet
  `fcr_override_paused_until` och `override_status`
  `paused_aggregator_took_back` visar läget. Sparas över omstart.
- En borttagning av ett eget gammalt schema som säkerhetskontrollen stoppar
  bara för att en annan tjänst körs (till exempel FCR-D Down) väntar nu tills
  batteriet är ledigt, med status *Ett gammalt schema tas bort när batteriets
  pågående tjänst är klar*. 13–14 december stod prisoptimeringen i stället
  som blockerad i 16 timmar.
- Aktivitetsloggen säger att prisoptimeringen kortade ett FCR-D Down-schema,
  i stället för att logga ett nytt schema och ett som tagits bort "utanför
  integrationen".
- Värmestyrningen väljer fjärrvärmens schema bara efter vad som är billigast.
  Kyla ute tvingar inte längre Standard: natten 14–15 december gick elementen
  på Standard bredvid den billigare värmepumpen. Skydden för lägsta
  innetemperatur och pumpens köldgräns ligger kvar. Inställningen heter nu
  *Pumpens kalla nivå under utetemp* och styr bara när pumpen använder sina
  kalla börvärden (morgon 25, dag 24, natt 19 °C).

## 0.5.42 — 2026-12-14

- Värmestyrningen ger Netatmo 5 minuter att visa ett nytt schema. Netatmo
  ändrar schemat via molnet en till två minuter efter kommandot. Under tiden
  loggades *Väntar med byte till värmeschema Standard*, och om Netatmo samtidigt
  blev otillgängligt och kom tillbaka med det gamla schemat kunde det tolkas
  som en manuell ändring och pausa styrningen i 3 timmar.

## 0.5.41 — 2026-12-14

- Värmestyrningen loggar inte längre *Väntar på select.tallen* varje timme.
  Netatmo är otillgängligt några minuter varje timme; nu loggas det bara om
  schemat eller värmepumpen varit otillgänglig i över 15 minuter. I
  skuggläget 11–14 december var 40 av 47 loggrader sådana.

## 0.5.40 — 2026-12-11

- Ny underenhet **Värme**: prisstyrd värme som var 15:e minut väljer mellan
  luft-luft-värmepumpen och fjärrvärmen efter vad en kWh värme kostar.
  Pumpens kostnad = (elpris + överföring + skatt + påslag, med moms) / COP vid
  utetemperaturen (prognos från väderentiteten). Standardkurvan är Mitsubishi
  FH35 (MUZ-FH35VEHZ) från tillverkarens EN 14825-data, uppskattad under
  −10 °C, med verklighetsfaktor 85 %. Fjärrvärme 831,20 kr/MWh + 25 % moms.
- Styr värmepumpens `climate` (värme med börvärde för tid på dygnet, annars av)
  och fjärrvärmens schema-`select` (Svalt/Standard/No Heating). Standardvärdena
  följer de tidigare automationerna: Svalt dag 22/natt 18 °C, Standard morgon
  25/dag 24/natt 19 °C, Standard under 0 °C ute, värmepump av över 12 °C,
  sommarläge 25/20 °C inne. Allt går att ändra.
- Skydd: lägsta innetemperatur 19,5 °C och pumpens gräns −15 °C ger alltid
  Standard, minsta tid mellan av/på (30 min) och schemabyten (120 min),
  paus i 3 h efter manuell ändring, väntar när Netatmo är otillgängligt.
- Tillval (av): förvärmning före dyra timmar, el från planerad batteriurladdning
  värderas till laddpriset, lastbalansering mot huvudsäkringen.
- Två brytare: *Prisstyrd värme* (räknar och loggar, skuggläge) och *Låt
  värmestyrningen styra* (skickar kommandon). Båda av som standard. Varje
  beslut och kommando loggas med orsak. Sensorer *Värmestyrning* och
  *Brytpunkt elpris för värmepump*. Guide: docs/heating.md.

## 0.5.39 — 2026-12-08

- *Minsta nettovinst för att köra över aggregatorn* begränsar inte längre
  aggregatorns Target SOC. Target SOC sänks och ersätts som före 0.5.37, av
  *Allow changing aggregator schedules* och de vanliga minsta nettovinsterna.
  Gränsen ger bara prisoptimeringen högsta prioritet: när en urladdning i ett
  FCR-D Down-fönster når den får fönstret tas (kortas eller raderas). Med 3,00
  kr/kWh återställde 0.5.37 Target SOC 14–15 och slutade ersätta mål.
- Väntan på att aggregatorns tjänst ska bli klar visas inte längre som att ett
  schema inte kunde skapas.

## 0.5.38 — 2026-12-08

Rättningar efter granskningen av prisoptimeraren 1–8 december.

- Statusen säger nu vilken extern tjänst som stoppar planen. Under veckan
  stod det *Ett externt schema har okänd effekt på batteriet* 72 % av tiden
  utan att säga vilket; det var aggregatorns FCR-D Down varje natt och kväll
  (som sedan 0.5.37 planeras som energineutral). Nu gäller det övriga
  tjänster med okänd energi, t.ex. FCR-D Up och FCR-N.
  Nytt attribut `external_hold` (tjänst, namn, källa, schema, start, slut, om
  den körs nu) och ny orsak *En extern tjänst har batteriet nu* medan den
  körs. Loggboken får en rad per schema, inte en per planeringsvarv.
- Ny sensor *Integrationens besparing idag*: besparingen räknas bara medan
  integrationens egna scheman och styrningar kör batteriet. *Batteriets
  besparing idag* räknar som förut allt batteriet gör, även aggregatorns
  laddning (därför har den varit negativ varje dag i december), och har nu
  uppdelningen `by_this_integration` och `by_others`. Dagsraden i loggboken
  visar båda delarna.
- *Battery activity* sparar inte längre listan med de 30 senaste raderna
  (`recent`) i historiken. Den tog cirka 120 MB i databasen per vecka. Listan
  syns fortfarande live, och varje rad finns kvar i loggboken.

## 0.5.37 — 2026-12-08

Egen gräns för när prisoptimeringen får köra över aggregatorn.

- Ny inställning *Minsta nettovinst för att köra över aggregatorn*
  (kr/kWh, 0 = av, som tidigare). Gäller bara när *Allow changing aggregator
  schedules* är på. Nettovinsten räknas som för *Minsta nettovinst för
  egenförbrukning/export*: vad urladdningen sparar eller säljer för, minus
  energins pris, nätavgift, förluster och cykelkostnad, per levererad kWh.
  Aggregatorns Target SOC sänks eller ersätts bara för urladdningar med minst
  så stor nettovinst, och bara fram till slutet av den sista sådana
  urladdningen; senare mål får aggregatorns värde (sänkta mål återställs).
  Samma gräns gäller när aggregatorns påfyllning skjuts upp till ett billigare
  fönster (prisskillnaden, då ingen extra cykel), när en aggregatorladdning
  flyttas (prisskillnad delat med verkningsgrad, som förut) och efter
  APS-urladdning.
- FCR-D Down (tjänst 123) planeras nu som spärrad men energineutral: batteriet
  lämnar fönstret på samma nivå som det gick in. Tidigare slutade planen vid
  varje FCR-fönster (00–08 och 15–24 hos Fredrik), så prisoptimeringen såg
  aldrig förbi 15:00.
- När gränsen ovan är satt (> 0) får prisoptimeringen också ta aggregatorns
  FCR-D Down-fönster, men bara för en urladdning i fönstret som själv når
  gränsen. Gateway kan flytta och korta ett schema men inte dela det, så
  fönstret kortas i den ände som ger tillbaka mest FCR-tid (det börjar efter
  planens sista åtgärd i det, eller slutar vid den första). Blir under 15 min
  kvar raderas det. Resten blir aggregatorns igen; FCR-D Down flyttar nästan
  ingen energi, så återlämningen ger ingen dyr laddning, och aggregatorns
  Target SOC efteråt hålls nere till billigaste påfyllning som förut. Ett
  fönster som redan körs rörs aldrig. Demand Response syns inte i
  schemalistan i förväg och kan därför inte ersättas.
- Loggboken visar nettovinsten och gränsen vid varje ändring av
  aggregatorns mål, och en rad (en gång per läge) när skillnaden är för liten.
- Attributen `override_min_price_difference_sek_per_kwh`,
  `override_price_difference_sek_per_kwh` och `override_status` (`off`,
  `not_needed`, `allowed`, `price_difference_below_threshold`, dvs. under gränsen) på
  prisoptimeringens status.

## 0.5.36 — 2026-11-20

Solladdning av elbilen, en egen funktion under *EV charging*.

- Ny switch *Solladdning elbil* (av som standard). När bilen är ansluten
  följer laddströmmen solöverskottet (export minus köp plus det bilen redan
  tar), mellan lägsta och högsta ström. Den startar när överskottet räckt till
  lägsta strömmen i *solstart fördröjning* (3 min) och pausar när det inte
  räckt i *solstopp fördröjning* (5 min).
- *Elbil sälj solel hellre från* (1,00 kr/kWh): är priset nu minst så säljs
  överskottet i stället.
- *Elbil målnivå solladdning* (100 %), *Elbil tillåtet nätköp vid
  solladdning* (0 kW, låter den starta och fortsätta med lite köpt el) och
  *Elbil före hembatteri vid solöverskott* (av: hembatteriet tar överskottet
  först).
- Ny sektion *Solladdning* i konfigurationen: nätets effekt (en sensor med
  + köp/− export, eller export- och importsensorer; tomt = Pixiis mätare)
  solproduktion nu (växelriktarens effekt; tomt = energiprognosens) och
  solprognos idag/imorgon (tomt = energiprognosens, t.ex. Solcast).
  Överskottet blir aldrig större än solproduktionen, och hembatteriets
  urladdning dras bort, så export från batteriet räknas aldrig som sol.
- Med solladdning på räknar smartladdningen med solprognosen: prognosens
  överskott kostar bara spotpriset, medan nätel även kostar nätavgiften från
  prisoptimeringens inställningar, så soliga kvartar väljs före samma pris på
  natten.
- Elbilens lastbalansering gäller fortfarande: den lägsta av de två
  strömmarna används. Alla starter, pauser och strömändringar loggas med vem
  och varför.

## 0.5.35 — 2026-11-20

- Elbilsladdning: när laddboxens och bilens enheter är valda hittas alla
  entiteter som behövs automatiskt (kontrollerat live med Easee och MySkoda).
  Övriga entitetsfält är nu märkta *valfritt*. Ett ifyllt fält ersätter just
  den entitet som hittades på enheten. Tomma start-, paus- och strömfält
  betyder laddboxenhetens Easee-actions, tom prissensor betyder
  prisoptimeringens och tomma fasströmmar betyder Pixiis mätning.
- Ny sensor *Elbil laddström* (A) under *EV charging*: laddboxens
  strömgräns från elbilens lastbalansering, med fasutrymme, säkring och
  marginal. Elbilens lastbalansering är separat från batteriets och ändrar
  aldrig batteriet.

## 0.5.34 — 2026-11-20

Elbilsladdning med enheter i stället för egna entiteter.

- Under *Elbilsladdning* kan du välja laddboxens enhet och bilens enhet.
  Entiteterna hittas automatiskt: laddboxens status, effekt och dynamiska
  strömgräns, bilens batterinivå, laddgräns, laddswitch och kontakt.
  Start, paus och laddström går via laddboxenhetens egna Easee-actions, så
  inga nya entiteter behöver skapas.
- En entitet du väljer själv går före den som hittades. Vilka som används syns
  i attributet `used_entities` på *EV charging status*.

## 0.5.33 — 2026-11-20

Smart elbilsladdning och lastbalansering av laddboxen (Easee + MySkoda).
Guide: docs/ev-charging.md.

- Egen underenhet *EV charging* under Pixii Gateway med egna switchar och
  nummer, som inte påverkar batteriets inställningar.
- Ny inställningssida *Elbilsladdning* i fyra delar: laddbox (status, effekt,
  valfria start-/pausentiteter och strömstyrning, annars Easee-åtgärder),
  bil (batterinivå, laddgräns, laddswitch, ansluten), pris (egen prissensor
  eller prisoptimeringens) och lastbalansering (fasströmmar, säkring, marginal).
- *Elbil får ladda från hembatteriet* (av som standard): när den är av laddar
  bilen inte medan prisoptimeringen har en planerad batteriurladdning, utom
  under *ladda direkt*-nivån eller när tiden till *klar till* inte räcker.
- *Smart elbilsladdning* (av som standard) startar och pausar laddboxen så att
  bilen når målnivån till *Elbil klar till* i de billigaste prisintervallen.
  Under *Elbil ladda direkt under* eller när tiden inte räcker laddar den
  direkt. Laddtiden räknas från bilens SOC, målet, kapaciteten och den
  effekt som finns i varje kvart: säkringsutrymme minus husets
  förbrukningsprognos, uppmätt fasutrymme just nu och den effekt bilen själv
  tar emot (lärs in under laddningen). Väntar på morgondagens priser när de
  hinner komma. Bilens egen laddgräns sätts till
  målet avrundat uppåt (MySkoda tillåter 50–100 % i steg om 10); lägre mål nås
  genom att laddboxen pausas.
- *Lastbalansering elbil* (av som standard) sätter laddboxens dynamiska
  strömgräns så att varje fas håller sig under säkring minus marginal. Sänker
  direkt, höjer försiktigt, pausar när det inte räcker till minsta ström.
  När Pixiis lastbalansering är aktiv får bilen företräde före batteriets
  nätladdning.
- Varje åtgärd loggas i loggboken med vem och varför; samma orsak syns på
  laddboxens och bilens egna rader.

## 0.5.32 — 2026-11-12

Rättningar efter genomgången 12 november.

- Hela-dagen-planeraren räknade i steg om 0,18 kWh när export var tillåten.
  En kvart med husförbrukning under cirka 0,7 kW gick då inte att planera,
  så urladdningar till huset uteblev eller skrevs med taket "0,7 kW".
  Energistegen förfinas nu efter husets last även när export är tillåten.
  12 november 07:30 hade det gett urladdning 07:45–10:15 i stället för ingen.
- En urladdning till huset som ligger inom ett energisteg från lasten följer
  nu lasten i stället för att få ett fast effekttak.
- När planen inte har någon egen urladdning återställdes alla sänkta
  Target SOC direkt, även till dagens dyraste timme (12 november 08–09 för
  3,50 kr/kWh). Fönstren före ett billigare fönster hålls nu kvar på
  planerad nivå, så att aggregatorns påfyllning väntar till den billigare
  tiden:
  - Har prisoptimeringen själv laddat ur batteriet (ett eget
    urladdningsschema har körts de senaste 24 timmarna och batteriet har
    inte fyllts på sedan dess) väntar påfyllningen till horisontens
    billigaste fönster.
  - Har någon annan tömt batteriet, till exempel aggregatorns Demand
    Response, avgör vinsten i kronor hur länge påfyllningen får vänta.
    Besparingen på den flyttade laddningen måste nå den nya inställningen
    *Minsta besparing per timme som aggregatorns påfyllning skjuts upp*
    (standard 1 kr/h) för varje timmes uppskjutning. En liten vinst flyttar
    laddningen kort, en större får hålla den längre. 0 godtar varje
    billigare fönster.
  Det kräver minst 0,10 kr/kWh lägre pris, färsk SOC, kända priser och att
  det billiga fönstret är minst lika långt. Sådana fönster sänks bara, de
  tas aldrig bort. Kräver som förut *Allow changing aggregator schedules*.
- Aggregatorns Target SOC justeras bara när fönstret börjar inom fyra
  timmar. Tidigare skrevs alla dagens fönster om vid varje SOC-steg (38
  skrivningar natten mot 12 november). Senare fönster behåller aggregatorns
  värde tills de närmar sig, vilket också är säkrare om Home Assistant stannar.
- En urladdning som minsta vinst filtrerar bort lämnade kvar laddningen som
  var till för den. Planen görs nu om utan den urladdningen, högst tre gånger.
- Battery activity: när batteriet går åt motsatt håll mot vårt eget schema
  (12 november 07:50 laddade det ur 9,3 kW mitt i vår laddning) anges det
  som "not started by this integration" i stället för prisoptimeringen.

## 0.5.31 — 2026-11-11

- När batteriet är nästan tomt visar Gateway samma låg-SOC-notis (bara
  händelse 65536) som *Warning* i stället för *Info*. Det stoppade
  planeringen i 4,5 timmar 10 november och igen 11 november, så ingen
  laddning kunde planeras. Warning med bara den händelsen godtas nu när
  uppmätt användbar SOC är högst 15 %. Varning vid högre SOC, larm, andra
  händelser eller fel på elnätet stoppar som förut.
- Efterkontrollen som avgör ett obekräftat SOC-stopp efter passets slut
  rapporterade "reconciliation_failed" fast den lyckades. Den räknas nu som
  lyckad och loggas.

## 0.5.30 — 2026-11-11

Rättningar efter genomgången av 9–11 november.

- En egen urladdning vars borttagning gatewayn inte bekräftade kunde inte
  efterkontrolleras om aggregatorns Target SOC-fönster började samma minut.
  Fönstret räknades som "något på samma plats", så alla prisskrivningar stod
  still i 13 timmar 10–11 november (nattladdningen skapades aldrig och
  aggregatorns mål 08–09 gick inte att sänka). Ett fullt läst schema med en
  annan tjänst hindrar inte längre efterkontrollen.
- När SOC-vaktens stopp av en pågående urladdning inte bekräftades hoppades
  efterkontrollen över för gott, så senare urladdningar som planen inte längre
  ville ha kunde inte tas bort förrän Home Assistant startades om
  (11 november, efter aggregatorns DR). Stoppet skickas fortfarande aldrig
  igen, men när passets tid är slut avgörs det med en ren läsning.
- En nekad ändring av ett aggregatormål loggas en gång så länge orsaken
  består, i stället för varje planeringsvarv (cirka 300 rader i systemloggen).

## 0.5.29 — 2026-11-09

- Gatewayens notis om låg SOC (status *Info* med bara händelse 65536) räknas
  inte längre som osäker. Den ligger kvar tills batteriet laddats upp igen och
  stoppade prisoptimeringen i 7 timmar 8 november, just när den behövde
  planera laddning. Varning, larm eller någon annan händelse stoppar som förut,
  och elnätets status måste alltid vara normal. En rad i aktivitetsloggen när
  notisen tas emot.
- Gränsen på fyra flyttade aggregatorladdningar per dygn stoppar bara fler
  flyttar, inte hela prisoptimeringen.
- Aggregatorns Target SOC-fönster raderas (ersätts) bara när första
  urladdningen i cykeln börjar inom 4 timmar, eller när fönstret börjar inom
  nästa planeringsvarv. Längre fram sänks fönstret i stället, vilket går att
  ångra, och egna pass inne i fönstret skrivs först när det får ersättas.
  7 november raderades två fönster cirka 20 timmar i förväg och sedan
  planerades urladdningen bort.
- En skriven urladdning för eget bruk behålls när planen bara ändrar dess tak
  (till exempel 10 kW ↔ 0,7 kW) men inte tiden. Den täcker husets last i båda
  fallen, och en omskrivning kostar en obekräftad borttagning och en paus.
- När en sänkning av ett aggregatormål nekas tillfälligt skickas inte
  aggregatorns gamla värde tillbaka i samma varv.
- Laddningar loggas inte längre med "net profit 0.00": texten säger att
  vinsten räknas på urladdningen som använder energin.

## 0.5.28 — 2026-11-08

Rättningar efter genomgången av prisoptimeraren 8 november (inget var bokat
trots billig natt och dyr morgondag).

- Under aggregatorns Target SOC eller en annan tjänst får nya scheman inte
  skapas, men borttagning tillåts. Tidigare togs den gamla urladdningen bort
  och den nya vägrades, så inget var bokat (8 november 14:35). Nu väntar hela
  ändringen tills batteriet är ledigt när något nytt måste skapas. Status
  visar *Nytt schema skrivs när batteriets pågående tjänst är klar*
  (`waiting_for_priority`, räknas inte som stopp i notisen efter 3 h), med en
  rad per upptagen period i aktivitetsloggen. Behöver inget skapas tas
  scheman som lämnat planen bort som förut.
- Egna scheman som planen fortfarande innehåller tas inte bort bara för att
  varvet skriver en del av planen (första cykeln, en upptagen period eller ett
  vägrat aggregatormål). Det hände 7 november 10:15, 10:38 och 23:40.
- Urladdningar som ligger direkt efter varandra skrivs i samma varv. Medan ett
  eget schema kör får inget nytt skrivas, och efteråt hade nästa kvart redan
  passerat 5-minutersgränsen (7 november föll 17:45–18:00 bort). Samma gräns
  styr vilka aggregatorfönster som får ersättas.
- Efterkontrollen av en borttagning som Gateway inte bekräftade läser
  schemalistan direkt och körs igen efter 20 s. Tidigare kunde skrivningarna
  vänta upp till 15 minuter (7 av 17 fall tog 5–15 min).
- Integrationens egna Target SOC-scheman (till exempel manuella) behandlas
  inte längre som aggregatorns och sänks eller raderas aldrig av
  prisoptimeringen.
- Aggregatorns Target SOC ändras bara när skillnaden är minst 3
  procentenheter (cirka 0,7 kWh). 48 av 98 ändringar 6–8 november var 1–2
  enheter. Ett mål som vi sänkt återställs alltid helt till aggregatorns
  värde, även när skillnaden är liten.

## 0.5.27 — 2026-11-05

- Med **Allow changing aggregator schedules** på planerar prisoptimeringen som
  om aggregatorns Target SOC-fönster inte fanns. Den hittar alla laddningar och
  urladdningar som klarar minimivinsten och sänker sedan varje mål som står i
  vägen till planerad nivå, eller ersätter fönstret där planen använder tiden.
  Aldrig under minsta SOC, ett mål per planeringsvarv. Tidigare hölls bara
  fönstren mellan första urladdningen och nästa laddning.
- Energi som finns kvar i slutet av horisonten värderas aldrig högre än vad det
  kostar att köpa tillbaka den till horisontens lägsta pris. Ett fullt batteri
  sparas därför inte i onödan. 5 november gav det 9 urladdningar (1,1–1,9
  kr/kWh, cirka 7 kr) i stället för en kvart.

## 0.5.26 — 2026-11-05

- Dygnsplaneraren lägger minimivinsten på urladdningen i stället för på
  laddningen och aggregatorns påfyllning, alltså samma sak som filtret för
  skrivna åtgärder kontrollerar. Tidigare hoppade den över nattladdningen när
  batteriet var fullt, och då räknades varje urladdning mot medelpriset och
  ströks. Den 5 november gav det 0 åtgärder trots 2,78 kr i natt och 5,1–5,5 kr
  i morgon kväll. Nu planeras urladdning 15–19 i morgon (1,1–1,5 kr/kWh).
- Lagrad energi som inte fylls på igen inom horisonten räknas till samma värde
  som planen ger energi som finns kvar i slutet. Energi som bara skulle köpas
  för att sluta fullare värderas lägre med minimivinsten, så planen laddar
  aldrig bara för att ha mer kvar i slutet.

## 0.5.25 — 2026-11-04

- Automatisk solladdning tar bort APS ur Gatewayens prioritetslista så fort den
  inte själv har en aktiv lease (SOC-gräns, inget överskott, väntar, smart
  solladdning väntar eller Gatewayens egen APS kör). Tidigare låg APS kvar hela
  dagen, och Gatewayens egna APS-inställningar laddade då ur batteriet mot
  husets förbrukning mellan aggregatorns scheman. APS läggs in igen precis före
  nästa lease, och båda stegen syns i aktivitetsloggen.
- Prisoptimering med fullt batteri och aggregatorns Target SOC-timmar: när den
  första provplanen (alla timmar hållna) inte ger någon urladdning, eftersom
  energin då värderas till medelpriset, provas en plan där batteriet fylls i det
  billigaste aggregatorfönstret och timmarna före det hålls. Kvällstopp före en
  billig natt laddas då ur.

## 0.5.24 — 2026-11-02

Rättningar efter den uppföljande granskningen av 0.5.22 (N1–N4, N6, N7). N5 och
N8 försvann med F6, som görs om i en egen PR.

- N1: En obekräftad DELETE av ett eget prisschema vars intervall har passerat
  avskrivs som `expired_reserved` bara när den nyckelade GET:en saknar läsbart
  svar eller visar samma, inaktiva schema. Ett läsbart svar med annan start,
  längd eller andra värden, eller en tjänst som kör med tid kvar, behåller
  konflikten (`recovery_readback_contradicts_ended_interval`). Bevisad frånvaro
  avskriver fortfarande identiteten.
- N6: Avstängning av styrbehörighet som redan är av kör ingen städning och tar
  inte längre bort en tidigare städvarning. Aktivitetsloggen säger att
  behörigheten redan var av och listar det som fortfarande är olöst.
- N2: Dygnsplanen räknar bara solöverskottet ovanför **Solar export buffer** som
  lagrat, som solregulatorn gör. Starttröskeln jämförs fortfarande med hela
  överskottet.
- N3: Automatisk solladdning räknas som ett flöde som sker av sig självt när
  inget skrivet schema tar över. Planen kan inte längre "välja" att vänta eller
  ta bara en del, inte heller där en urladdning föll bort på minsta vinst.
- N4: En skriven laddning som lagrar solöverskott får inget importpåslag i den
  senare urladdningens vinstkontroll; bara importerad energi får det.
- N7: Dygnsplanen väljer 100–400 energinivåer utifrån kapacitet, intervallängd
  och effekt (och små huslaster utan export), med begränsad beräkningsmängd. Låg
  effekt med stora batterier och kvartspriser blir inte längre osynligt.
  `whole_day_plan` visar `energy_levels` och `resolution_limited`; en kvarvarande
  begränsning skrivs i aktivitetsloggen.
- Oförändrat för 18,4 kWh / 10 kW med export på: 100 nivåer.
- Ingen ny fysisk Gateway-validering har gjorts i denna version.

## 0.5.23 — 2026-11-02

- Solladdning och effekttoppsutjämning journalför nu originalprioriteten innan
  de lägger till APS i Gatewayen. Appens egen prioritetsändring återställs vid
  avstängning, omstart och avstängd styrbehörighet, även utan startad laddlease.
  Pågående scheman och externt ändrad prioritet skrivs inte över.
- Återhämtning efter tillfälliga fel fortsätter när funktionen är avstängd.
  Fasstödet samordnas med APS så att en äldre prioritetslista inte återinförs.
  Aktivitetsloggen visar ägare, originalprioritet och återställningsutfall.
- Prisoptimeringen kan hålla tillbaka dyr återladdning efter verifierad faktisk
  APS-urladdning, även utan en egen planerad prisurladdning. Ett dyrare
  aggregatormål kan sänkas till uppmätt/prognostiserad SOC tills ett senare
  billigare aggregatorschema med tillräcklig laddtid och effekt.
- Funktionen kräver prisoptimering, schemaskrivning och tillstånd att ändra
  aggregatorns scheman. SOC-reserv, prisfördel, färska mätvärden och ledtid
  kontrolleras. Redan aktiva mål eller mål inom ledtiden ändras inte.
- Återladdningsunderlaget sparas över omstart, gäller högst 24 timmar och
  avslutas vid uppmätt återladdning. Tidigare sänkta mål återställs när
  förutsättningarna för uppskjutning försvinner, även utan tillgängliga priser.
  Återaktivering väcker prisplaneringen direkt.
- Regressionstester täcker båda prisplanerarna, verklig uppstartsåterhämtning,
  lagringsfel och samspelet mellan regulatorerna. 1 622 tester passerar lokalt.

Begränsningar:

- En APS-prioritet som redan fanns före uppgraderingen saknar ofta sparat
  original. Den tas inte bort automatiskt; ursprunglig konfiguration måste
  bekräftas separat. Uppdateringen gör inget globalt Idle-stopp.
- Äldre återställningslogik för aggregatormål kan fortfarande återställa ett
  historiskt original trots en senare extern måländring. Full återställning
  efter misslyckad aktiveringslagring är också fortsatt separat arbete.
- Ingen ny fysisk Gateway-validering har genomförts i denna version.

## 0.5.22 — 2026-10-29

- F3c: Regressionstester täcker en laddgräns under 0,05 kW och en filtrerad
  laddning före urladdning; engelska prisplanstexter har rättats.
- F7b: Dygnsplanens omspelning begränsar automatisk solladdning till verkligt
  överskott och urladdning till faktisk energi över minsta SOC. Standardplanens
  prisbedömning följer externa segment. Omspelningen skapar inte laddning från ett nollval under
  minsta SOC. Jämförelsekostnadens externa påfyllning förtydligas.
- F4: Ett eget schema som snart ska börja raderas inte medan det fortfarande
  kan behövas för planens styrning.
- F7: Dygnsplanens SOC och ekonomi räknas från de åtgärder som faktiskt skrivs.
- F6 skjuts upp till en separat PR. Standardplaneraren dimensionerar åter
  laddning efter ledigt batteriutrymme och effektgräns; prognostiserad last
  begränsar fortfarande faktisk urladdning utan tillåten export.
- F5: Dygnsplanen räknar bara med solladdning som någon faktiskt utför.

## 0.5.21 — 2026-10-29

- F2c: Stabil sensororsak vid återställningsfel och tydlig varning när tjänst 120
  kvarstår utan sparad avstängning av styrbehörigheten.
- F3b: Granskningsuppföljning för säker leaseåterställning, korrekt policyloggning
  och kontroll av orsaken i prisoptimeringens loggbok.
- F3c: Separata läsfel för tjänst 120 och fasjournalen, tydliga återställningsorsaker
  samt säker avlastning och avisering vid journalfel.
- F2/F2b: Avstängd styrbehörighet släpper mätarbegränsningen även när
  styruppdateringar blockeras, med säker hantering av misslyckade försök.
- F10: Nedstängning stoppar kommunikationen även om ett tidigare steg misslyckas.
- F3: Kvarvarande tjänst 120 och fasstöd städas upp efter omstart när styrning är av.
- F8: Varningen för stillastående prisoptimering följer den faktiska stopptiden.
- F9: Ändrade aggregatormål läses om innan prisplaneringen fortsätter.
- F1: Fasstödet följer automationspolicyns gränser.
- D1: Dokumentationen för prisoptimering och energiprognos har uppdaterats.

## 0.5.20 — 2026-10-28

- Fix: the whole-day plan showed exports (and their money) that the export
  minimum then kept from being written. On 29 Oct it showed a 17:00-18:15
  export and 89 kr, while only two 15-minute house-load discharges were
  written: the aggregator's 20-21 Target SOC buys the energy back at 4.36
  kr, so selling at 7.1-7.35 nets only about 1.3-1.5 kr/kWh, below the
  2 kr export minimum. A refill by a fixed aggregator Target SOC now
  carries the same minimum-profit hurdle as the plan's own grid charges, so
  the plan, its segments and its expected money match what is written.
- Change: when the plan has no charge of its own after a discharge, the
  aggregator Target SOC windows are now held (lowered) up to the cheapest
  later aggregator refill in the horizon, not only up to the last
  discharge. On 29 Oct only 18-19 was held, so the 20-21 window refilled
  at 4.36 kr and the export did not pay; holding 20-21 lets the 22-23
  window refill at 3.58 instead. Only when "Allow changing aggregator
  schedules" is on.
- Test: the planner settles an ended, unconfirmed own DELETE end to end.

## 0.5.19 — 2026-10-28

- Fix: when the Gateway did not confirm the removal of one of our own price
  schedules and the read-only post-check could not settle it before that
  schedule started, every price write stayed blocked indefinitely
  (`scheduler_ownership_store_invalid`, Control Recovery "required"). On 28
  Oct this hit a 15:30-15:45 charge and blocked tomorrow evening's export.
  Once a one-shot schedule's whole interval has passed (plus 5 minutes) it
  cannot run again, so its outcome no longer matters: the identity is kept
  reserved (`expired_reserved`, never reused or re-sent) and the block lifts.
  Nothing is sent to the Gateway; the activity log says why.

## 0.5.18 — 2026-10-26

- Fix: the 25-hour day when summer time ends stopped price optimization
  for about 35 hours (`price_interval_invalid`, Sat 24 Oct 13:10 until Mon
  00:00), and "Battery savings" showed 0.00 kr for that Sunday. A price list
  where an interval ends before it starts, the repeated hour appears twice at
  the same instant, or that hour is missing is now mended instead of
  rejected.
- Fix: a refused change of an aggregator Target SOC was planned around until
  that window ended, even when the reason was only momentary (the ownership
  check right after an unconfirmed removal). On 23 Oct this replaced the
  17:00–19:45 discharge with "nothing planned" for the evening peak. Only
  lasting reasons are kept now; others are tried again on the next pass.
- Every new reason for "blocked" is written to the Home Assistant log at
  once.
- "Nothing planned" no longer says the best price pair is below your minimum
  when it is above it; it then says that SOC limits, house load or fixed
  aggregator windows leave no room.
- "Next price-optimized charge/discharge" no longer flips between a time and
  unknown at every planning pass.

## 0.5.17 — 2026-10-23

- Fix: an aggregator Target SOC that price optimization had lowered was never
  raised again when a later plan kept more energy in the battery, and the
  aggregator's own value was forgotten at every restart. Lowered targets are
  now remembered (with the aggregator's value) across restarts, and raised
  back to the planned level, never above the aggregator's own value, with a
  logbook entry "Raised aggregator Target SOC …". A target this integration
  never lowered is never raised.

## 0.5.16 — 2026-10-23

- Fix: with the whole-day planner, a lowered aggregator Target SOC followed
  the planner's full trajectory, including discharges that are never written
  because they stay below your minimum profit. On 23 October the 20–21 and
  22–23 targets were lowered to 76 % and 71 % for such a discharge; the
  aggregator's Target SOC could then have emptied the battery to the grid at
  about 1.2–1.4 kr/kWh, below your export minimum. Targets now follow only the
  actions that are written: energy that is kept back stays in the battery.

## 0.5.15 — 2026-10-23

- Fix: when the battery ran an aggregator schedule, Battery activity said
  "Who: aggregator schedule (source 7) … (this integration)". It now says
  the schedule was not created by this integration, and that only price
  optimization may lower or replace an aggregator Target SOC, with "Allow
  changing aggregator schedules" on.

## 0.5.14 — 2026-10-23

- Fix: when price optimization removed one of its own schedules and the
  Gateway did not confirm the removal at once, the battery activity log said
  "External schedule removed from the Gateway … This integration did not
  remove it". Our own records are now recognised in every state, so that line
  no longer appears for them.
- The removal is now logged with its reason when it is sent ("Removing …
  (no longer in the plan): the Gateway did not confirm it"), and a removal
  that the read-only post-check confirms counts in the deleted schedules
  counter.

## 0.5.13 — 2026-10-23

- Fix: lowering an aggregator Target SOC was refused every time with
  "scheduler LIST response exceeded the entry limit". The check that no other
  schedule shares the target record read the whole Gateway history through
  the normal schedule list, which allows 100 entries. It now reads that scope
  separately (up to 5000 entries) and no longer marks the schedule list as
  stale when it is too large.
- Fix: that failed list also made the schedule list count as stale, which
  blocked all new price schedules for about an hour without saying why
  (`price_create_safety_blocked`). A blocked write now logs which safety
  checks stopped it, once, and shows them in the attribute `blocked_details`.
- Fix: with the whole-day planner, a discharge is only written when its own
  profit reaches your minimum (self-use or export). A 19:00 slot that netted
  0.21 kr/kWh against a 1.00 kr minimum was written before.
- Fix: a discharge before a charge the plan itself makes is valued against
  that charge price instead of an average price.
- The large plan and schedule-list attributes are no longer stored in the
  recorder (they exceeded 16 KB, so Home Assistant dropped all of them). They
  are still on the entities for dashboards.

## 0.5.12 — 2026-10-22

- Fix: when an aggregator Target SOC could not be changed, price
  optimization dropped everything planned after it and tried again on every
  pass ("Could not lower aggregator Target SOC … (refused); nothing after it
  was scheduled", twice every 15 minutes). The reason was never shown. Now
  the reason is logged once (logbook and Home Assistant log), the target is
  kept as the aggregator set it and the plan is made around it right away,
  so the rest of the plan is still scheduled.
- Fix: with the whole-day planner, a discharge before a fixed aggregator
  Target SOC window is now valued against buying the energy back in that
  window (what the plan itself assumes), not against the price at planning
  time. That made every evening action show a negative profit while the plan
  total was positive.

## 0.5.11 — 2026-10-22

- Fix: with the whole-day planner, a discharge showed its gross saving as
  profit and the sell price as what the energy cost, so the net per kWh could
  exceed the price. A discharge now shows one full cycle: what it saves minus
  what its energy cost (the plan's grid charges, or the latest known price
  for energy already in the battery) after losses and cycle cost. Charges
  show no profit of their own. The plan's total is unchanged.
- The calendar no longer shows a net figure for charges, and the expected
  energy of a discharge without export is what the house is expected to
  take, not power × time.

## 0.5.10 — 2026-10-22

- Every event in the price optimization calendar now shows the plan's money.
  A discharge shows its expected profit in the title (for example
  "+5,60 kr") and in the description, with net profit per kWh, the price and
  what the energy cost. A charge shows how much energy it buys and what it
  costs; its profit is counted on the discharge that uses it.
- Created schedules keep their figures even after the plan is recalculated.
  `schedule_timeline` gains `expected_profit_sek`, `net_profit_sek_per_kwh`,
  `price_sek_per_kwh`, `reference_price_sek_per_kwh`, `energy_kwh` and
  `charge_cost_sek`.

## 0.5.9 — 2026-10-22

- Fix: the manual-control buttons (Start charging, Start discharging, Start
  target SoC, Start adaptive peak shaving) could stay "unavailable" after a
  restart. Their availability was only checked once at start-up, often while
  control authority was still held off. They now follow authority within
  about 30 seconds.
- New: **Start battery calibration** button, with **Calibration endpoint SoC**
  (default 90 %) and **Calibration duration** (default 2 h). It follows
  Pixii's documented `batterycalibration` service: discharge, then charge to
  the endpoint. It is refused if another service runs or any schedule lies in
  the window; an aggregator Target SoC may only be overridden when changing
  aggregator schedules is allowed. Price optimization, solar charging and APS
  wait while it runs, also across a restart, and the logbook records it.

## 0.5.8 — 2026-10-22

- Fix: the post-check from 0.5.7 never ran after a restart. A restart with an
  unconfirmed command switches control authority and the automatic
  controllers off, and price optimization only ran its checks while switched
  on. The read-only post-check now runs even with the switches off.
- The post-check can also prove a removal when the Gateway does not answer
  the keyed check: a complete schedule list, read after the problem was
  seen, with nothing at that schedule's time counts as proof that it is gone.
  Nothing is ever sent again.
- Switches that were on before such a restart are remembered and turned back
  on once every unconfirmed command is settled, each through its normal
  switch path. The logbook says what came back. Turning a switch by hand in
  the meantime replaces the remembered state. A journal read from backup or
  with mismatching copies still never resumes on its own.
- The panel's "Kontrollera resultat" also handles an unconfirmed removal.
- New attribute `delete_post_check_reason` on the price status shows why a
  post-check has not settled yet.

## 0.5.7 — 2026-10-22

- Fix: when the Gateway never confirmed the removal of an own price schedule
  (timeout), every later price write stayed blocked
  (`price_create_safety_blocked`, "Efterkontroll krävs"). Price optimization
  now settles this itself with one read-only check, never a second delete:
  if the schedule is gone the block is lifted, if it is still there and
  unchanged it is treated as an own schedule again. Anything else stays
  blocked. The logbook says what the check found.
- Fix: a narrow schedule-list read (calendar, panel, Gateway check) running at
  the same time as a full refresh could drop schedules from the inventory the
  planner and activity log use. The refresh now notices this, reads again,
  and never publishes a list with missing schedules as complete.
- Fix: right after a restart the activity log could say a running schedule
  was "not started by this integration" before the schedule list was read.
  It now waits for the list.
- Moving an aggregator charge schedule to a cheaper hour now also requires
  **Allow changing aggregator schedules**, like every other change to
  aggregator schedules.

## 0.5.6 — 2026-10-22

- Price calendar: discharges without export now read "max N kW". That power
  is a ceiling (the battery follows the house load up to it), unlike export
  and charging, which run at the stated power.

## 0.5.5 — 2026-10-22

- Fix: price optimization could not remove its own future schedules when the
  plan changed (`price_delete_service_mismatch`). The delete path only
  accepted Target SoC records, but price schedules are Demand Response or
  Fixed Peak Shaving. Every new plan with a different first action was
  blocked by this since the first version.
- With **Allow changing aggregator schedules** on, the price plan may now use
  the time of an aggregator Target SOC schedule itself. When it does (for
  example to discharge in the day's most expensive hour), that aggregator
  schedule is deleted and replaced by the plan's own schedule. Only windows
  needed within the next planning passes are deleted; later ones are lowered
  until then. Off: aggregator schedules are never touched.
- Activity log: an aggregator schedule removed by price optimization is
  logged with that cause instead of "removed outside this integration".

## 0.5.4 — 2026-10-22

- The whole-day planner now honours **Allow changing aggregator schedules**,
  like the standard planner: aggregator Target SOC schedules between a planned
  discharge and the next planned charge are lowered to the planned level (never
  below the minimum SOC) instead of being treated as a refill that undoes every
  sale. Before, the whole-day planner always planned around them, so with an
  aggregator refilling every other hour it only used the battery after the last
  refill of the day.
- Whole-day planner: a discharge that only exceeds the expected house load by
  less than one energy step of the planner (rounding) now follows the house
  load (Fixed Peak Shaving) instead of becoming a fixed export of that power.

## 0.5.3 — 2026-10-22

- Activity log: external schedules now show the Gateway's source ID, for example
  "external schedule (source 7)", instead of "schedule of unknown source". When
  the ID equals the configured managed aggregator source ID, the schedule is
  named "aggregator schedule".

## 0.5.2 — 2026-10-21

- Logbook entries now fill Home Assistant's **What happened** with who caused the
  activity and why (price, expected profit and minimum for price schedules,
  the external source for foreign schedules, the reason for stops).
- Fix: price optimization no longer blocks with `price_schedule_identity_ambiguous`,
  and no longer treats its own schedule as an unknown external window, while
  one of its own schedules is in the Gateway list. The Gateway list carries no
  owner, so an OWNED record (proven by its keyed readback) now matches the one
  complete, consistent one-shot entry with exactly its start, duration and
  service. Two identical entries still block.

## 0.5.1 — 2026-10-21

- Battery activity no longer reports this integration's own price, solar or
  APS schedules as external schedules of unknown source.
- The scheduler card lists upcoming schedules first, marks ended ones, and
  names schedules created by this integration (for example *Prisoptimering*).
- **Battery savings today** gains a `this_week_sek` attribute (Monday to today).

## 0.5.0 — 2026-10-21

- **Energy forecast** (Configure → Energy forecast): household consumption is
  learned per hour of the week (bootstrapped from up to 70 days of Home Assistant
  statistics; medians of the last six weeks, a daily temperature regression and
  a high 80th-percentile value). Optional Solcast or Open-Meteo solar forecast with
  intraday correction from the inverter's production.
- New switch **Smart solar charging**: solar charging waits and the surplus is
  sold while the price now is clearly higher than later today, only when the
  conservative solar forecast still fills the battery to Solar maximum SoC with
  a safety margin. Anything uncertain charges at once.
- Price optimization limits self-consumption discharge to the forecast household
  load. New switch **Plan for high consumption** uses the high forecast.
- New switch **Use whole-day planner**: a dynamic-programming plan over the full
  price horizon with consumption and solar. Always calculated and shown in
  `whole_day_plan` for comparison; used only when switched on.
- Adjacent identical price intervals are merged into one schedule.
- New sensors: Household consumption, Consumption forecast next 24 h, Solar
  forecast remaining today and Battery savings today (with daily logbook entry).
- Notification when price optimization has been stopped longer than
  **Notify when price optimization is stopped for** (default 3 h).
- Swedish `reason_text` attribute on the status sensors.
- New **Battery activity** sensor and logbook entries for everything the battery
  does and why: each service start with its cause (integration feature, external
  Gateway schedule or unknown), charge/discharge changes, external schedules
  added or removed, each new price plan or why nothing was planned, and why solar
  charging or adaptive peak shaving stopped.

## 0.4.2 — 2026-10-21

- Activity log entries for actions actually taken, shown on each feature's status
  sensor: price schedules created or removed (time, power, price, expected profit),
  aggregator Target SOC lowered, restored or deleted, SOC-guard stops, control
  authority cleanup, solar charging start, adaptive peak shaving start and limit
  changes, and load-balancing limit changes.
- Price optimization no longer shows a transient "planning" state on every pass.

## 0.4.1 — 2026-10-21

- Shorter switch names so they fit: **Allow creating schedules**, **Allow grid
  export** and **Allow changing aggregator schedules** (entity IDs unchanged).

## 0.4.0 — 2026-10-21

- New opt-in switch **Allow price optimizer to adjust aggregator Target SOC**
  (off by default). When on, future one-shot aggregator Target SOC schedules
  between the optimizer's planned discharge and its next planned charge are
  lowered to the planned state of charge (never below the price minimum SOC),
  or deleted if the Gateway keeps the old target. Changes are journaled,
  verified by readback, limited to one per planning pass and restored when no
  longer needed.

## 0.3.9 — 2026-10-21

- Price optimization plans past one-shot external Target SOC schedules: it reads
  each target, assumes that level after the window and keeps planning instead of
  stopping at the next external schedule. Stored energy sold before such a window
  is valued at the window's price; energy charged in the same gap keeps its own.
- While a known external schedule runs, owned schedules that start after its end
  may be written. Unknown external activity still blocks writes.
- New attribute `busy_until` shows when such a running external schedule ends.

## 0.3.8 — 2026-10-21

- Price optimization plans with the remaining known prices instead of waiting for
  next-day data, and replans when it is published. New attribute
  `next_day_prices_available`.
- Turning production authority off first stops integration-owned APS/solar leases,
  deletes future price schedules and stops a running price interval while Gateway
  writes are still allowed. Anything left is reported in a persistent notification.

## 0.3.7 — 2026-10-21

First standalone public distribution of the community integration (beta).

- Add HACS metadata, installation/configuration guides, original project icon,
  MIT license, issue templates, offline CI, Hassfest and HACS validation.
- Package only integration runtime files and the license. Publish from a clean
  history; private installation reports and original operational journals are excluded.
- Move regression tests to minimal anonymized protocol/journal fixtures.
- Align the reported integration version, package version and Python baseline.
- Include the setting-backed switch routing correction from private development.
- Block remaining price-plan writes if its selected price entity is removed mid-operation.
- Include exact owned price-interval DELETE handling, physical idle verification,
  conservative identity reservations and explicit archival recovery.

Hardware status: own discharge and output stop were observed in a finite 300 W
zero-export trial. Natural SOC boundary crossing and priority handoff remain
unverified. Output stopped, but the identity was not proven absent; the priority
part was deferred. No physical FCR/FFR validation is claimed.

## Earlier private development

Versions through 0.3.6 introduced monitoring, scheduler inventory, simulator,
native entities, guarded controllers and price planning. The public repository
starts with the current source; private deployment history is not distributed.
