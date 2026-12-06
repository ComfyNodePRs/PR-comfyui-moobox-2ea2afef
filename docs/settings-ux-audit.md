# UI/UX-audit van de Settings-pagina (MooBox LM)

Datum: 2026-12-06. Branch: `claude/lora-manager-quick-filters-9cb738` (commit 3fd140a). Dit is een rapport; er is geen broncode gewijzigd.

Getest in de Browser pane tegen `python -m manager.devserver --port 8189` met een lege bibliotheek, op 1024x768 (donker en licht), 1440x900, 768x1024 en 375x812. Alle paden naar code zijn relatief aan de worktree; screenshots staan in `C:\Users\koetje\AppData\Local\Temp\claude\s\644730379808\scratchpad\settings-audit\` (hierna `<shots>`). Die map is tijdelijk: kopieer wat je wilt bewaren.

## Samenvatting

De pagina is technisch netjes (schema-gedreven, goede toetsenbordbediening, zichtbare focusring, tekstcontrast overal ruim boven AA op één badge na). De problemen zitten in structuur, veldbreedte en ontbrekende hulp bij de moeilijke velden. Het gevoel van "te weinig contrast" komt niet van de tekst maar van de scheidingslijnen (1,2 tot 1,3:1), de veldvulling (1,1:1) en toestanden die niet van elkaar te onderscheiden zijn.

Top 10, belangrijkste eerst:

1. **Enter slaat stil op in tabs met één tekstveld.** In "Backups & maintenance" typte ik 6 en drukte op Enter: de waarde stond direct in settings.json, zonder save-balk. In andere tabs doet Enter niets. (hoog)
2. **Templates hebben geen voorbeeld en falen stil.** Een template met een placeholder die voor een model leeg is (bijvoorbeeld `{author}`) is in de backend "onvulbaar": de download belandt dan zonder melding plat in de root. Niets in de UI laat dat zien. (hoog)
3. **Downloads-tab is één lange lijst van 20 velden** (2174 px scrollen op 1024x768, 3171 px op mobiel) met drie keer dezelfde velden per modeltype en de uitleg alleen bij het eerste veld. (hoog)
4. **Velden zijn te smal voor hun inhoud.** Op 1024 px is een invoerveld 287 px; een bestandsnaamtemplate van 40 tekens en elk absoluut pad worden afgekapt, en de priority tags staan in een vak van vier regels van circa 30 tekens. (hoog)
5. **Geen autocomplete in tag- en base-model-velden**, terwijl een typfout stil nooit matcht. De hint bij "Skip downloads for these base models" belooft bovendien dat onbekende namen worden verwijderd; de backend doet dat niet. (hoog)
6. **Zoeken mist veel.** "aria2" en proxyvelden zijn onvindbaar zolang ze verborgen zijn, "nsfw" vindt de SFW-schakelaars niet, keuzelijst-opties worden niet doorzocht. (middel)
7. **Kaarten hebben geen zichtbare begrenzing.** Rijlijnen zijn 1,30:1 (donker) en 1,18:1 (licht); groepen vallen alleen door witruimte uiteen. (middel)
8. **Onduidelijk wat direct werkt en wat op Save wacht.** Thema, opslagmodus van metadata, backups en de voorbeeld-download werken meteen; de rest pas na Save. Dat staat alleen in de introtekst bovenaan. (middel)
9. **Mobiel:** negen tabs in een strook van 1237 px breed op een scherm van 343 px, schakelaars op een eigen regel onder het label, save-balk in twee regels, aanraakdoelen van 22 tot 36 px waar het token 44 px voorschrijft. (middel)
10. **Slordigheden in tekst en toestanden:** tabbeschrijvingen kloppen niet ("Language" bestaat niet; "Content filtering" staat op een andere tab), "Reset tab to defaults…" ziet er uitgeschakeld exact hetzelfde uit als ingeschakeld, "Discard changes" vraagt geen bevestiging. (laag tot middel)

## Wat goed is (behouden)

- Tablijst volgt het WAI-ARIA-patroon: roving tabindex, pijltjestoetsen, Home/End (`ui/src/components/settings/SettingsTabList.vue`). Getest: Tab, pijl omlaag, Tab landt in het paneel.
- Focusring is 2 px `--lm-color-focus` (#ededed) met 2 px offset, goed zichtbaar op alle gemeten vlakken (`<shots>\31-focus-ring-dark.png`).
- Tab in de URL, per tab onthouden scrollpositie, teller met niet-opgeslagen wijzigingen per tab, accentbalk links van een gewijzigd veld.
- Geheimen worden nooit getoond; er is een aparte "Set up… / Change… / Remove"-flow.
- Padvelden controleren bij blur of het pad bestaat, zonder het opslaan te blokkeren.
- Uitgeschakelde knoppen gebruiken gedempte kleuren in plaats van opacity, dus de tekst blijft leesbaar.

## Bevindingen die voor alle tabs gelden

### A1. Enter slaat stil op (hoog)
- Gezien: `<form … @submit.prevent="save">` in `ui/src/pages/SettingsPage.vue` (regel 376-384). Een formulier zonder submitknop wordt door de browser alleen bij Enter verstuurd als er precies één tekstachtig veld in zit. Dat is het geval in "Backups & maintenance" (één getalveld) en waarschijnlijk in "Example images" bij de standaard open-modus (één padveld) en "Library & folders" niet. Bewijs: `<shots>\23-maintenance-enter-saved.jpg` (waarde 6, geen save-balk, `GET /api/lm/settings` gaf 6 terug). Ik heb de waarde daarna teruggezet op 5.
- Probleem: inconsistent en verrassend; bij het padveld voor voorbeeldafbeeldingen start Enter een save met herstart-effect.
- Voorstel: haal de submit-handler van het formulier af en bied één expliciete sneltoets (Ctrl+S of Ctrl+Enter) die overal hetzelfde doet. In `ui/src/config/shortcuts.ts` vond ik geen save-sneltoets.

### A2. Veldbreedte en lange waarden (hoog)
- Gezien: rij-grid `grid-cols-[minmax(0,2fr)_minmax(0,3fr)]` met daarbinnen een vaste Reset-kolom van 4,25rem (`SettingsField.vue` regel 134 en 299), binnen `--lm-page-max-width: 73.75rem` min de tabkolom van 13,75rem. Gemeten: rij 653 px, veld 287 px op 1024 px breed; rij 888 px, veld 428 px op 1440 px. Padvelden met "Browse…" houden circa 135 px over (`<shots>\13-library-dark-recipes-trash.jpg`, `<shots>\14-examples-dark-top.jpg`). Getalvelden zijn bovendien begrensd op 12,5rem, selects niet, dus rechterranden lijnen niet uit.
- Probleem: paden, templates en keuzelijst-teksten worden afgekapt ("Open in the file explorer (on the server", "Civitai, then CivArchive, then the archi", `<shots>\05-downloads-dark-template-error-clipped.jpg`).
- Voorstel: voor de typen `path`, `pathTemplate`, `filenameTemplate`, `list`, `map` en `textarea` het besturingselement over de volle rijbreedte onder label en hint zetten (label boven, veld eronder). Korte besturingselementen (schakelaar, getal, select) blijven rechts. Reset als icoonknop in de labelregel, zodat de vaste kolom vervalt.

### A3. Kaarten en scheidingslijnen (middel)
- Gezien: een kaart is alleen een kop plus `divide-y divide-border` (`SettingsPage.vue` regel 390-406). Gemeten lijnen: #262626 op #0b0b0b = 1,30:1 (donker), #e3e3e3 op #f5f5f5 = 1,18:1 (licht).
- Probleem: op een lange tab is niet te zien waar een groep begint of eindigt; de gevarenkaart met rode linkerrand is de enige met een duidelijke vorm.
- Voorstel: geef kaarten de bestaande `.lm-panel` (surface #141414 met rand) of gebruik `border-border-strong` (#363636, circa 1,6:1) voor de kaartrand en houd de zwakke lijn alleen tussen rijen.

### A4. Direct toegepast tegenover wachten op Save (middel)
- Gezien: de introtekst zegt het, maar in de pagina zelf niet. Direct: thema en dichtheid, "Sync across browsers", opslagmodus metadata, "Move existing files now", backups, "Download all…". Uitgesteld: alles met een accentbalk.
- Voorstel: een kleine neutrale badge "Applies immediately" in de kop van die kaarten, en de introtekst inkorten tot één regel.

### A5. Zoeken (middel)
- Gezien in `searchSettings` (`ui/src/utils/settingsTabs.ts` regel 144-173): doorzocht worden label, hint, sleutel en kaarttitel; velden met `visibleWhen` false worden overgeslagen; opties van keuzelijsten niet.
- Getest: "aria2" geeft 0 resultaten, "nsfw" vindt alleen de Civitai API key, "theme" geeft een treffer met de naam "This UI" en het pad "Interface › Section", en er is geen markering van de gevonden term (`<shots>\22-search-template.jpg`). Het verborgen label is "Search all settings", de placeholder "Filter settings…". Tijdens het zoeken blijft de laatst geopende tab geselecteerd weergegeven.
- Voorstel: verborgen velden wel tonen in de resultaten met de regel "zichtbaar zodra X aan staat" en bij openen het bovenliggende veld markeren; optie-labels en een `keywords`-veld per veld meenemen (nsfw, mature, sfw, key, token); treffers markeren met het bestaande `splitHighlight` uit `ui/src/utils/suggest.ts`; één woord kiezen (Search).

### A6. Opslaan, verwerpen, reset (middel)
- "Discard changes" verwerpt alles direct, zonder bevestiging of Undo (`useSettingsForm.ts` regel 76-80). Voorstel: bij meer dan één wijziging een bevestiging met de lijst, of een toast met Undo.
- "Reset tab to defaults…" is uitgeschakeld visueel identiek aan ingeschakeld: beide #a8a8a8 op #0b0b0b (`lm-btn--ghost text-muted`, `SettingsPage.vue` regel 480). Voorstel: verberg de knop als er niets te resetten valt; de zin ernaast zegt het al.
- "Reset tab" telt de paneelinstellingen niet mee (thema), terwijl de tekst zegt dat "alles in deze tab" standaard is.
- Er wordt per veld maar één fout getoond: `{base_model}/{foo}/` meldt alleen de slash, niet de onbekende placeholder (`<shots>\06-downloads-dark-savebar-error.jpg`).
- De save-balk is sticky en bedekt velden onderaan; op mobiel breekt hij in twee regels en neemt circa 110 px (`<shots>\29-mobile-savebar-error-light.jpg`).
- Na opslaan van een veld met "Restart" is er alleen de bevestiging vooraf. Niet getest of er daarna een blijvende melding is; in de code vond ik alleen de toast "Settings saved". Voorstel: een blijvende strook "Herstart ComfyUI om X toe te passen" tot de server opnieuw gestart is.

### A7. Tablijst (laag)
- Met een teller wordt het label afgekapt: "Backups & main…" (`<shots>\24-tab-label-truncated-count.jpg`). Voorstel: tabkolom 15rem of de teller als stip zonder cijfer.
- Onder 900 px wordt het een horizontale strook met een native scrollbalk (`<shots>\25-narrow-566-maintenance.jpg`, `<shots>\30-tablet-library-light.jpg`). Op 768 px is er nog ruimte voor de verticale lijst; overweeg de grens op circa 700 px.

### A8. Mobiel (middel)
- Tabstrook 1237 px breed in 343 px; er passen tweeënhalve tab in beeld en er is geen rand-vervaging die laat zien dat er meer is (`<shots>\28-mobile-downloads-light.jpg`). Voorstel: op `phone:` een keuzelijst of een knop "Downloads ▾" die een BottomSheet opent (component bestaat: `ui/src/components/BottomSheet.vue`).
- Schakelaars staan op een eigen regel onder label en hint. Voorstel: bij type `toggle` label links en schakelaar rechts op één regel houden, ook smal.
- Aanraakdoelen: tab 36 px, Reset 28 px, schakelaar 40x22 px; `--lm-touch-target` is 44 px. Voorstel: `phone:min-h-touch` op tabs en kleine knoppen, en de schakelaar een klikvlak via het label geven.
- Kop, intro en zoekveld nemen circa 45% van het eerste scherm.

### A9. Badges en knoppen lijken op elkaar (laag)
- "Not configured" (badge, #222222) staat naast "Set up…" (knop, #141414 met rand #262626); beide zijn kleine grijze rechthoeken (`<shots>\16-metadata-dark-top.jpg`). Voorstel: statusbadge zonder vulling, als tekst met icoon.
- Uitgeschakelde knop: tekst #a8a8a8 op #181818 tegenover ingeschakeld #ededed op #141414. De vlakken verschillen 1,03:1; alleen de tekstkleur verraadt de toestand. De reden staat in een `title` (alleen muis). Voorstel: reden als zichtbare hintregel, zoals bij "Set and save an example images folder first."

## Bevindingen per tab

### General
`<shots>\07-general-dark.jpg`
- (laag) Beschrijving "Language, content filtering and where the settings file is stored." Er is geen taalinstelling. Bestand: `ui/src/i18n/settingsUxMessages.ts` regel 9.
- (middel) De tab bevat twee schakelaars en één gevarenkaart; API-sleutels, die de meeste nieuwe gebruikers hier zoeken, staan onder "Civitai & metadata". Voorstel: sleutels naar General ("Accounts"), of General opheffen en de inhoud verdelen over Interface en Backups & maintenance.
- (laag) "Current location" toonde "-" in de devserver. Niet kunnen vaststellen of dat in een echte installatie gevuld is; toon anders "onbekend" met uitleg in plaats van een streepje.
- (laag) Hint bij Portable mode is vier regels in een smalle kolom; de gevolgen (verplaatst caches, logs, stats) horen in de bevestiging, de hint kan één regel zijn.

### Interface
`<shots>\08-interface-dark-top.jpg`, `<shots>\09-interface-dark-highlight-sync.jpg`, `<shots>\10-interface-dark-prompts.jpg`
- (laag) Beschrijving "Content filtering and prompt syntax." Content filtering staat op General; het uiterlijk ontbreekt. Bestand: `settingsUxMessages.ts` regel 11.
- (middel) De kaart "This UI" heeft een eigen opmaak (labels boven, kolom van 22rem) naast de tweekoloms rijen eronder; de titel is vaag en de tekst spreekt van "the new interface". Voorstel: titel "Appearance", zelfde rij-opmaak als de rest. Bestanden: `ui/src/components/ThemeOptions.vue`, `SettingsPage.vue` regel 444-447.
- (laag) "Sync across browsers" is een kaal selectievakje terwijl alle andere aan/uit-keuzes een schakelaar zijn.
- (laag) De themamap staat als platte tekst met "See ui/README.md (Theming)". Voorstel: pad in monospace met Copy- en Open-knop, zoals bij de backupmap.
- (middel) "Send to ComfyUI: excluded node types" en "…title patterns": lege tekstvakken zonder voorbeeld. Voorstel: placeholder met een echt voorbeeld (bijvoorbeeld een nodeklasse en `*Negative*`), en uitleg of patronen jokertekens of regex zijn.

### Library & folders
`<shots>\11-library-dark-other-extra.jpg`, `<shots>\12-library-dark-extra-sidecar.jpg`, `<shots>\13-library-dark-recipes-trash.jpg`
- (middel) "Extra folder paths": vier lege tekstvakken van elk 96 px hoog zonder Browse-knop en zonder padcontrole, terwijl enkelvoudige padvelden die wel hebben. Voorstel: een lijst van padregels met per regel Browse, bestaat-controle en verwijderen, plus "Add folder". `useDirectoryPicker` en `directoriesApi.validate` bestaan al (`SettingsField.vue` regel 61-94).
- (laag) "Restart" staat er drie keer per kaart: in de kaartbeschrijving, als badge op elk veld en in de hint. Voorstel: één badge in de kaartkop.
- (laag) De badge springt soms naar een nieuwe regel ("Extra diffusion model folders"), waardoor rijen ongelijk ogen.
- (middel) Root-keuzelijsten tonen volledige absolute paden in een veld van 287 px. Voorstel: toon de laatste twee padsegmenten en het volledige pad als hint eronder.
- (middel) "Recipes folder" is leeg zonder zichtbaar effectief pad; de hint zegt "<first LoRA root>/recipes". Voorstel: het werkelijke pad als placeholder of regel eronder.
- (laag) "Keep deleted items (days)": de hint is vijf regels. Voorstel: korte hint plus een regel die de huidige waarde uitlegt ("0: alleen 20 seconden Undo").
- (laag) Zeven kaarten op één tab; "Recently deleted" hoort eerder bij Backups & maintenance.

### Downloads
Zie het aparte hoofdstuk.

### Example images
`<shots>\14-examples-dark-top.jpg`, `<shots>\15-examples-dark-download.jpg`
- (middel) Het mapveld is circa 135 px breed naast "Browse…" (zie A2).
- (laag) De keuzelijst "Open folder does" kapt de eerste optie af.
- (laag) "Download all…" en "Clean up folders…" zijn uitgeschakeld maar lijken actief (zie A9); de badge "Idle" naast de knop lijkt een derde knop.
- (laag) De hint bij de map is technisch ("only hash folders inside", "served after a restart if the folder did not exist"). Voorstel: "Kies een lege, eigen map. Bestaat de map nog niet bij het starten van ComfyUI, dan is een herstart nodig."

### Civitai & metadata
`<shots>\16-metadata-dark-top.jpg`, `<shots>\17-metadata-dark-archive.jpg`, `<shots>\18-metadata-dark-updates.jpg`
- (middel) "Use the metadata archive database" en de kaart "Metadata archive database" zeggen allebei "Lookups do not use it yet". Een instelling zonder effect hoort niet tussen de werkende. Voorstel: de schakelaar, de provider-volgorde en de kaart samenvoegen in één kaart met een badge "Experimental", onderaan de tab.
- (laag) De schakelaar verwijst naar "the downloaded database below" terwijl er een veld en een kaartkop tussen staan.
- (laag) "Provider order" kapt beide opties af; een keuzelijst met twee lange zinnen is beter een radiogroep.
- (laag) "Model updates" staat onder "Civitai & metadata"; wie update-instellingen zoekt verwacht ze bij de Updates-pagina. Minstens zoekwoorden toevoegen.
- (laag) "Skip these paths when refreshing metadata": geen Browse, geen voorbeeld (zie tag-autocomplete, mapsuggesties).

### Integrations
`<shots>\19-integrations-dark.jpg`
- (middel) De placeholder van "API base URL" is altijd `https://api.openai.com/v1` (`settingsSchema.ts` regel 106), ook als de provider Ollama is. Met 6,06:1 oogt een placeholder bovendien als een ingevulde waarde. Voorstel: placeholder afleiden van `LLM_PRESETS[llm_provider]` en het veld alleen tonen bij "Custom" of achter "Advanced".
- (laag) Er is geen expliciete "Test connection"; "Load models" doet dat impliciet. Voorstel: hernoemen naar "Test and load models" en het resultaat als statusregel tonen.
- (laag) Proxyvelden verschijnen pas na de schakelaar en zijn tot dan onvindbaar via zoeken (zie A5). Niet visueel getest met de proxy aan.

### Backups & maintenance
`<shots>\20-maintenance-dark.jpg`
- (hoog) Enter in "Automatic backups to keep" slaat direct op (zie A1).
- (middel) "Restore from a backup…" is een volle rode knop naast de primaire knop. Een zeldzame, gevaarlijke actie krijgt zo evenveel gewicht als de hoofdactie. Voorstel: omlijnde knop met rode tekst; de bevestiging draagt het gevaar.
- (laag) De kaartbeschrijving is een alinea van vier regels met alles wat in een backup zit. Voorstel: één zin plus een uitklapbare lijst "Wat zit erin".
- (laag) "A backup holds your API keys in plain text" staat er twee keer.

### About
`<shots>\21-about-dark.jpg`
- (laag) Kaarttitel "Version and updates", maar er is geen update-informatie (terecht, het pack doet geen update-checks). Voorstel: "Version".
- (laag) De tussenkoppen "Environment" en "Credits and license" (`lm-overline`, gedempt) zijn zwakker dan de waarden eronder; prima, maar de eerste tabel heeft geen tussenkop en de tweede wel.

## Contrast: gemeten waarden

Methode: in de pagina de berekende `color`, `background-color` en randkleur uitgelezen, alfa over de achterliggende lagen gemengd en de WCAG 2.x-verhouding berekend. Alle tabs gescand op tekst onder 7:1, in donker en licht. Pictogrammen, de schakelaarknop en hover-toestanden zijn niet gemeten.

| Onderdeel | Klasse of token | Donker | Licht | Norm | Oordeel |
|---|---|---|---|---|---|
| Gedempte tekst, hints | `text-muted`, `--lm-color-muted` | #a8a8a8 op #0b0b0b = 8,28 | #555555 op #f5f5f5 = 6,84 | 4,5 | goed |
| Neutrale badge | `.lm-badge` | #a8a8a8 op #222222 = 6,69 | #555555 op #ececec = 6,31 | 4,5 | goed |
| Waarschuwingsbadge "Restart" | `.lm-badge--warning` | boven 7 | #9a4507 op #ede2d9 = 5,09 | 4,5 | goed |
| Gevarenbadge "Moves files" | `.lm-badge--danger` | #f87171 op #2c1919 = 6,01 | #c62828 op #f0e1e1 = **4,42** | 4,5 | licht: net onvoldoende |
| Gevarenknop | `.lm-btn--danger` | #1a0b0b op #f87171 = 6,92 | #ffffff op #c62828 = 5,62 | 4,5 | goed |
| Placeholder | `--lm-color-placeholder` | #9a9a9a op #1c1c1c = 6,06 | #646464 op #ffffff = 5,92 | 4,5 | goed, maar lijkt op een waarde |
| Uitgeschakelde knoptekst | `.lm-btn:disabled` | #a8a8a8 op #181818, circa 7,5 (berekend) | #555555 op #efefef = 6,48 | geen eis | leesbaar, toestand onduidelijk |
| Veldrand | `--lm-color-field-border` | #707070 op #0b0b0b = 3,97 | #7d7d7d op #f5f5f5 = 3,78 | 3 | goed |
| Veldvulling tegenover pagina | `--lm-color-field` | #1c1c1c op #0b0b0b = 1,15 | #ffffff op #f5f5f5 = 1,09 | geen eis | alleen de rand draagt het veld |
| Rijlijn, tabkolomlijn | `border-border`, `--lm-color-border` | #262626 op #0b0b0b = **1,30** | #e3e3e3 op #f5f5f5 = **1,18** | geen harde eis | te zwak als enige groepering |
| Focusring | `--lm-color-focus`, 2 px, offset 2 px | #ededed op #0b0b0b, ruim boven 15 | #111111 op #f5f5f5, ruim boven 15 | 3 | goed |
| Actieve tab | `bg-accent text-on-accent` | #0b0b0b op #ffffff = 19,68 | niet apart gemeten | 4,5 | goed |
| Reset tab, aan en uit | `lm-btn--ghost text-muted` | beide #a8a8a8 op #0b0b0b = 8,28 | beide #555555 op #f5f5f5 = 6,84 | n.v.t. | **geen verschil tussen toestanden** |

Conclusies:
- Eén echte AA-overtreding: de gevarenbadge in het lichte thema (4,42). Oplossing: `--lm-color-danger-soft` in `ui/src/themes/default-light.css` lichter maken (alfa 0,10 naar circa 0,07) of de badgetekst donkerder (#b32222 haalt het).
- De rest is structuur: lijnen en vlakken die groepen moeten maken zitten rond 1,2:1. Zie A3.
- Toestanden: uitgeschakeld tegenover ingeschakeld en placeholder tegenover waarde verschillen te weinig. Zie A6 en A9. Voorstel voor de placeholder: cursief of `--lm-color-placeholder` naar circa 4,6:1 (#868686 op #1c1c1c), zodat hij leesbaar blijft maar niet als waarde oogt.

## Downloads-tab opruimen

Screenshots: `<shots>\01-downloads-dark-top.jpg` tot en met `<shots>\04-downloads-dark-priority-tags.jpg`, `<shots>\26-downloads-1440.jpg`, `<shots>\27-downloads-light.jpg`.

### Wat er nu mis is
- Vier kaarten, 20 zichtbare velden (21 met workflows), 2174 px hoog op 1024x768.
- "Download queue" mengt drie onderwerpen: de wachtrij (aantal parallel, backend, aria2c), wat wordt overgeslagen (eerdere versies, base models) en routering (onbekende base model).
- Mappentemplate, bestandsnaamtemplate en priority tags bestaan elk per modeltype en staan in drie verschillende kaarten. Wie LoRA's wil inrichten scrolt langs negen velden waarvan zes niet over LoRA's gaan.
- De uitleg met placeholders staat alleen bij het LoRA-veld (`settingsSchema.ts` regel 183 en 193). Bij checkpoints en embeddings zie je niets.
- De bestandsnaam-hint begint met "Also {hash_short}…", wat alleen te volgen is als je de hint twee kaarten hoger hebt gelezen.
- Presets voor mappentemplates zitten in een native `datalist`. Die filtert op de huidige waarde, dus bij een ingevuld veld zie je ze nooit.
- "Sorting rules" bevat instellingen die de templates voeden (base-model-namen, fallbackmap, priority tags) plus "Auto-organize exclusions", dat over een bibliotheekactie gaat en niet over downloads.
- Labels zijn lang en dubbelzinnig: "Unknown base model checkpoints go to", "Skip versions that were downloaded before".
- De hint "unknown names are dropped by the backend" bij "Skip downloads for these base models" klopt niet: `_list` in `manager/core/settings.py` (regel 53-56) bewaart elke naam, en `manager/core/download.py` regel 813 vergelijkt exact (hoofdletterongevoelig). Een typfout blijft dus staan en matcht nooit.

### Voorgestelde indeling

1. **Queue** (kort)
   - Parallel downloads (getal)
   - Download engine: Built-in / aria2 (segmented control in plaats van select), met het aria2c-pad eronder zodra aria2 gekozen is
2. **Skip and route**
   - Skip versions I downloaded before (schakelaar)
   - Skip these base models (chips met autocomplete)
   - Checkpoints with an unknown base model go to: Checkpoints / Diffusion models (segmented)
3. **Where files go** (de kern)
   - Bovenaan een segmented control: LoRAs | Checkpoints | Embeddings | Workflows (alleen als workflows aan staan)
   - Daaronder voor het gekozen type: mappentemplate, bestandsnaamtemplate, priority tags, en het live voorbeeld
   - Eén rij placeholder-chips die voor beide templatevelden geldt; klikken voegt in op de cursor
   - Knop "Copy to the other types"
   - Niet-opgeslagen wijzigingen per type tonen als stip op het segment
4. **Shared naming rules**
   - Base model folder names als tabel met twee kolommen (base model, mapnaam) in plaats van "A = B"-tekst
   - Fallback folder when no tag matches (schakelaar plus mapnaam)
5. **Auto-organize exclusions** verhuist naar "Library & folders", of blijft hier onderaan als ingeklapte kaart.

Effect: de tab krimpt van 20 naar circa 11 gelijktijdig zichtbare velden, en alles over één modeltype staat bij elkaar. Het schema (`settingsSchema.ts`) en de opgeslagen sleutels veranderen niet; alleen `settingsTabs.ts` en een nieuw paneel voor kaart 3.

Bestanden: `ui/src/config/settingsTabs.ts` (kaarten), `ui/src/config/settingsSchema.ts` (hints, labels), `ui/src/i18n/b2bMessages.ts` en `settingsUxMessages.ts` (teksten), nieuw `ui/src/components/settings/TemplatesPanel.vue`.

## Live template-voorbeelden

### Hoe het nu werkt
- Velden: `download_path_templates.{lora,checkpoint,embedding,workflow}` (type `pathTemplate`) en `download_filename_templates.{lora,checkpoint,embedding}` (type `filenameTemplate`), gedefinieerd in `ui/src/config/settingsSchema.ts` regel 178-196. Standaard: map `{base_model}/{first_tag}` (workflow leeg), bestandsnaam leeg.
- Opslag: als objecten `download_path_templates` en `download_filename_templates` in settings.json via `POST /api/lm/settings`; `buildPatch` in `ui/src/utils/settingsModel.ts` voegt het gewijzigde subveld samen met de rest van het object.
- Placeholders: map `{base_model}`, `{author}`, `{first_tag}`, `{model_name}`, `{version_name}`; bestandsnaam daarbij `{hash_short}` en `{original_name}` (`settingsModel.ts` regel 182-183, gelijk aan `manager/core/templates.py`).
- Validatie in de browser: verboden tekens, slashes, onbekende placeholder; één fout tegelijk.
- Backend (`manager/core/templates.py`):
  - `values(row, data, settings, library)` bouwt de waarden. `base_model` loopt via `base_model_path_mappings`; `first_tag` via de priority tags met aliassen, anders de fallbackmap, anders de eerste tag; `hash_short` is de eerste 10 tekens van de sha256; `clean()` vervangt `/ \ : * ? " < > |` door `_`.
  - `fill(template, found, names=False)` geeft `None` zodra één placeholder onbekend is **of een lege waarde oplevert**.
  - `folder_for(...)` geeft dan `None`; `manager/core/download.py` regel 871 doet `folder_for(...) or ""`, dus de download gaat plat in de root. Bij de bestandsnaam (regel 875-876) valt hij terug op de originele naam.
- Gevolg voor de gebruiker: een template als `{base_model}/{author}` werkt voor de meeste modellen en zet de rest stil in de root. Dat is nergens zichtbaar.
- De workflow-template wordt niet door `templates.folder_for` gebruikt (`TYPE_WORDS` kent alleen loras, checkpoints, embeddings); ik vond hem alleen terug in `manager/core/fileops.py` regel 1201. Niet verder nagegaan.

### Bestaat er al iets om te hergebruiken?
- Er is **geen** preview-endpoint. `POST /api/lm/{prefix}/apply-filename-template` met `dry_run` (`manager/http/fileops_routes.py` regel 116, gebruikt door `ui/src/components/TemplateDialog.vue`) rekent met de **opgeslagen** template over **bestaande bestanden**; ongeschikt voor een concept dat nog niet is opgeslagen.
- Wel herbruikbaar: de pure functies `templates.values`, `templates.fill` en `templates.folder_for`. Ze importeren geen ComfyUI en doen geen netwerkverkeer.

### Voorstel
Een kleine lokale route, bijvoorbeeld `POST /api/lm/{prefix}/template-preview`:
- Invoer: `path_template`, `filename_template`, en optioneel de conceptwaarden van `priority_tags`, `base_model_path_mappings`, `unsorted_fallback_enabled`, `unsorted_fallback_folder`, plus `file_paths` (gekozen voorbeeldmodellen) of `limit` (standaard 3).
- Werking: neemt de opgeslagen settings, legt de conceptwaarden eroverheen, leest per rij de sidecar en roept `values`, `fill(..., names=True)` en `folder_for` aan. Alleen lezen, geen schrijfacties, geen internet.
- Uitvoer per model: `model_name`, de `values`-map, `folder` (tekst, leeg of null), `filename` (tekst of null), en bij null de lijst placeholders die leeg of onbekend waren.

Waarom een route en geen TypeScript-kopie van `fill`: `first_tag` (aliassen, fallback) en `clean` zouden dubbel bestaan en uit elkaar gaan lopen. Met de route is de preview per definitie gelijk aan wat de download doet. Dit past binnen de regels van het pack: lokale HTTP-route, geen internet, geen schrijven naar modelbestanden.

Lege bibliotheek: de route geeft niets terug; de UI gebruikt dan één vast voorbeeld dat duidelijk als voorbeeld gemarkeerd is (base model "Illustrious", auteur "example_author", tags "character, style", modelnaam "Example LoRA", versie "v1.0", hash "a1b2c3d4e5", originele naam "example_lora_v1"). Daarvoor is een kleine TS-functie die alleen placeholders vervangt genoeg.

### Weergave
Onder de twee templatevelden van het gekozen modeltype:

```
Voorbeeld                                     [ Ander model kiezen ▾ ]
Detail Tweaker XL (v1.0)
  loras / SDXL / concept / Detail Tweaker XL-v1.0.safetensors
          └ {base_model} └ {first_tag}  └ {model_name}-{version_name}

Pony Style Pack (v2)
  ⚠ loras / Pony Style Pack-v2.safetensors
    {author} is leeg voor dit model: het bestand komt zonder submap in de root.
```

- Pad in monospace, volledige breedte, `wrap-anywhere`; de root gedempt, ingevulde placeholders met een zachte accentachtergrond zodat je ziet welk deel waar vandaan komt.
- Drie voorbeelden: de twee laatst toegevoegde modellen plus, als die bestaat, één waarvoor de template niet vulbaar is. Dat laatste is de waardevolste regel.
- Onbekende placeholder: in het invoerveld blijft de bestaande fout; in de preview staat de placeholder letterlijk in gevarenkleur met "Onbekende placeholder".
- Lege template: "Plat in de root" respectievelijk "Originele bestandsnaam blijft", in plaats van de huidige losse regel "Flat (no subfolder)".
- Gewijzigd door `clean()`: als een waarde tekens verloor, een regel "`AC/DC` wordt `AC_DC`".
- "Ander model kiezen" hergebruikt het zoekpatroon van `SearchCombobox.vue` (scope is de bibliotheek).
- Verversen bij elke wijziging met 250 ms debounce en het afbreken van het vorige verzoek (`AbortSignal`, patroon uit `ui/src/utils/suggest.ts`). Geen timers.
- Toegankelijkheid: de preview in een `aria-live="polite"`-gebied; waarschuwingen als tekst met icoon, niet alleen kleur.

Niet getest: ik had geen modellen in de devserver, dus het gedrag met echte sidecars is uit de code afgeleid.

## Tag-autocomplete en verwante velden

### Welke velden bevatten tags, base models of paden

| Veld (sleutel) | Inhoud | Nu | Risico zonder hulp |
|---|---|---|---|
| `priority_tags.lora/checkpoint/embedding` | tags met aliassen `tag(a|b)`, op volgorde | tekstvak, 4 regels | typfout matcht nooit; volgorde lastig te zien |
| `download_skip_base_models` | base-model-namen | tekstvak | exacte vergelijking, typfout blijft staan |
| `base_model_path_mappings` | `Base model = map` per regel | tekstvak | sleutel moet exact de base-model-naam zijn |
| `auto_organize_exclusions` | padpatronen met jokertekens | tekstvak | geen voorbeeld, geen mapkeuze |
| `metadata_refresh_skip_paths` | paden | tekstvak | geen Browse |
| `send_to_workflow_exclusions.node_classes` | nodeklassen | tekstvak | geen bron in de manager om uit voor te stellen |

### Wat bestaat er al in `ui/`
- `createModelApi(prefix).searchTags(q, limit, signal)` naar `GET /api/lm/{prefix}/search-tags` (hoofdletterongevoelig, gesorteerd op aantal), `topTags(limit)` en `baseModels(limit)` in `ui/src/api/endpoints.ts` regel 183-193. Lokaal, geen internet.
- `ui/src/utils/suggest.ts`: `splitHighlight`, `moveActive`, een kleine LRU-cache en een suggester die het vorige verzoek afbreekt; `SUGGEST_DEBOUNCE_MS` en `SUGGEST_MIN_CHARS`.
- `ui/src/components/SearchCombobox.vue`: het volledige ARIA-comboboxpatroon (pijlen, Enter, Escape, Tab). Het is verweven met zoekgeschiedenis en scopes en dus niet rechtstreeks in te zetten, maar opmaak en toetsafhandeling zijn het voorbeeld.
- `ui/src/utils/searchTokens.ts` (`tokenCompletions`): vult het laatste woord aan; hetzelfde idee is nodig voor "de entry onder de cursor".
- `ui/src/components/PriorityTagChips.vue` en `ui/src/composables/usePriorityTags.ts`: gaan de andere kant op (priority tags voorstellen bij het taggen van een model).
- De tag-editor in `ModelDrawer.vue` (regel 1217-1241) is een kaal invoerveld plus die chips; ook daar ontbreekt autocomplete op bestaande tags.

Niet hergebruiken: de autocomplete van de canvaskant (`web/autocomplete.js`, `web/tags.js`). Die hangt met document-brede listeners aan tekstvakken in ComfyUI en gebruikt de gedownloade taglijst voor prompts. Andere data (prompttags, geen bibliotheektags), andere bundel, en de lm-ui praat volgens AGENTS.md alleen via de lokale routes met de manager.

### Aanpak
1. **Eén nieuwe composable** `ui/src/composables/useValueSuggestions.ts`: krijgt een ophaalfunctie `(query, signal) => Promise<{ value, count }[]>` en levert `options`, `active`, `open`, `onKeydown`. Bouwt op de suggester en `moveActive` uit `utils/suggest.ts`.
2. **Eén nieuw component** `ui/src/components/ChipListInput.vue`: geordende chips met verwijderknop, invoerveld met listbox eronder, `splitHighlight` voor de markering, aantal modellen per suggestie rechts. Toetsen: Enter of komma voegt toe, Backspace in een leeg veld pakt de laatste chip, Alt+pijl verplaatst een chip (volgorde is betekenisvol bij priority tags).
3. **Priority tags**: chips per entry; een chip toont de tag en, indien aanwezig, de aliassen kleiner erachter; klikken opent een kleine editor voor de aliassen. Suggesties uit `searchTags` van de bijbehorende bibliotheek (lora naar `loras`, checkpoint naar `checkpoints`, embedding naar `embeddings`); bij een leeg veld `topTags(40)` minus wat er al staat. Een tag die in de bibliotheek niet voorkomt krijgt een gedempte markering "0 modellen", zonder te blokkeren. De opgeslagen waarde blijft dezelfde kommatekst (`parse` en `format` naast `validatePriorityTags` in `ui/src/utils/tags.ts`), dus geen migratie. Een schakelaar "Als tekst bewerken" houdt plakken van een hele lijst mogelijk.
4. **Skip base models**: dezelfde chips, suggesties uit `baseModels(100)` van loras, checkpoints en embeddings samengevoegd (eenmalig bij openen van de tab, lokaal gefilterd). Hint corrigeren.
5. **Base model folder names**: tabel met per rij een base-model-combobox (zelfde bron) en een mapveld; knop "Voeg alle base models uit mijn bibliotheek toe". Opslag blijft het object.
6. **Padlijsten** (`metadata_refresh_skip_paths`, `auto_organize_exclusions`, extra mappen): de padregel-lijst uit de Library-bevinding, met `useDirectoryPicker`.
7. **Nodeklassen**: de manager heeft geen lijst van nodeklassen; alleen een voorbeeld-placeholder. Niet verder onderzocht of de bridge er een kan leveren.

Geen van deze punten vraagt een nieuwe backend-route of netwerktoegang. Listeners horen op het component zelf en worden bij unmount opgeruimd; geen document-brede listeners en geen timers.

## Voorgestelde volgorde

Omvang: S = tot een halve dag, M = een halve tot anderhalve dag, L = twee tot vier dagen. Inclusief tests; schattingen zijn grof.

| # | Punt | Omvang | Bestanden |
|---|---|---|---|
| 1 | Enter-submit weghalen, één save-sneltoets (A1) | S | `SettingsPage.vue`, `config/shortcuts.ts` |
| 2 | Tekstfouten: tabbeschrijvingen, hint skip base models, "Version and updates", placeholder API base URL | S | `settingsUxMessages.ts`, `b2bMessages.ts`, `settingsSchema.ts` |
| 3 | Gevarenbadge licht thema naar 4,5:1; Reset-tab verbergen als er niets te resetten is; Restore-knop omlijnd | S | `default-light.css`, `SettingsPage.vue`, `BackupsPanel.vue` |
| 4 | Brede velden onder het label voor pad, template, lijst, map, tekstvak; Reset als icoon (A2) | M | `SettingsField.vue` |
| 5 | Kaarten een zichtbare begrenzing geven (A3) | S | `SettingsPage.vue`, eventueel `app.css` |
| 6 | Downloads-tab herindelen met typekiezer, zonder preview | M | `settingsTabs.ts`, nieuw `TemplatesPanel.vue`, i18n, `tests/settingsTabs.test.ts` |
| 7 | Live template-voorbeelden: route plus paneel | L | `manager/core/service.py`, `manager/http/fileops_routes.py`, `templates.py` (alleen aanroepen), `TemplatesPanel.vue`, Python- en JS-tests |
| 8 | `ChipListInput` plus suggesties voor priority tags en skip base models | L | nieuw component en composable, `SettingsField.vue`, `utils/tags.ts` |
| 9 | Base-model-tabel en padregel-lijsten | M | `SettingsField.vue` of nieuwe veldcomponenten |
| 10 | Zoeken: verborgen velden, opties, trefwoorden, markering (A5) | M | `utils/settingsTabs.ts`, `SettingsPage.vue`, `settingsSchema.ts` |
| 11 | Mobiel: tabkiezer, schakelaar op één regel, aanraakdoelen, compacte save-balk (A8) | M | `SettingsTabList.vue`, `SettingsField.vue`, `SettingsPage.vue` |
| 12 | "Applies immediately"-badges, Discard met Undo, blijvende herstartmelding (A4, A6) | M | `SettingsPage.vue`, `useSettingsForm.ts`, `settingsTabs.ts` |
| 13 | Verplaatsingen tussen tabs (sleutels naar General, Recently deleted, experimenteel archief) | S | `settingsTabs.ts`, i18n |

Punten 1 tot en met 5 zijn los van elkaar en samen ongeveer twee dagen; ze nemen de meeste dagelijkse ergernis weg. Punt 6 is de voorwaarde voor 7 en maakt 8 eenvoudiger te plaatsen.

## Wat ik niet kon of wilde testen

- Geen modellen in de devserver: suggesties, root-keuzes met echte paden, de templatedialoog en het gedrag van `fill` met echte sidecars zijn uit de code afgeleid.
- Bevestigingsflows met gevolgen op schijf (Portable mode, Recipes folder, sidecar-migratie, Restore, opslaan met Restart-effect) heb ik niet uitgevoerd. De bevestiging van "Reset tab to defaults…" heb ik niet geopend omdat er niets te resetten was.
- De flow van geheimen (Set up, Change, Remove) alleen in de code gelezen.
- Verborgen toestanden niet visueel bekeken: aria2 gekozen, proxy aan, other models aan, workflows en wildcards aan, URI-open-modus.
- Licht thema: alle tabs gemeten op tekstcontrast, maar alleen Downloads, mobiel en tablet als screenshot vastgelegd. Dichtheid Compact, tekstgrootte S/L/XL en eigen accentkleuren niet getest.
- Laadfout- en opslagfoutmeldingen niet opgewekt.
- Geen schermlezer, geen Firefox of Safari, geen echt aanraakscherm (de mobiele weergave is emulatie met muisklikken).
- Contrast van pictogrammen, de schakelaarknop en hover-toestanden niet gemeten.
- Het screenshot op 1440 px is door de smalle Browser pane verkleind en daardoor grof.
