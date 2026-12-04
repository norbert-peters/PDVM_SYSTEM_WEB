# PDVM Icons V1

Status: **Entwurf** (2026-12-02). Noch nichts umgesetzt. Grundlage: Klärung mit dem Betreiber vom 2026-12-02 (Abschnitt 2) und die Icon-Sammlung außerhalb des Repositorys (`icons/`, Master `PDVM_master.svg`, Generator `PDVM_Icons.bat`).

## 1. Ziel

Icons sind Daten, kein Quellcode. Das System liefert sie aus der System-Datenbank, der Betreiber (`superadmin`) pflegt sie, und das Frontend rendert sie generisch (Regel 2.2). Drei Klassen werden einheitlich angesprochen:

| Klasse | Zweck | Quelle | Darstellung |
|---|---|---|---|
| **Glyph** | Menüs, Buttons, Tabs | Lucide-Katalog (kuratiert) | SVG, einfarbig oder in einer Palettenfarbe |
| **App-Icon** | Anwendung/Bereich (System, Kasse, ...) | Master-SVG + Buchstabe + Farbschema | parametrisch erzeugtes SVG, hell/dunkel, voll/mini |
| **Individuelles Icon** | Sonderfälle | Upload durch `superadmin` | SVG (bevorzugt) oder PNG, optional einfarbig (`MONO`) |

Nicht Ziel von V1: Icons je Mandant (`msy_icons`, siehe Abschnitt 13, Phase 6), Windows-`.ico`/PWA-Export (optional, Phase 6), Icon-Animationen.

## 2. Entscheidungen

| # | Entscheidung |
|---|---|
| E1 | Alles datengetrieben (Variante B): Katalog, Farbschemen, Master und App-Zuordnungen liegen in `sys_icons`. |
| E2 | Hochladen/Ändern dürfen nur Benutzer mit Rolle `superadmin`. |
| E3 | Glyphen bleiben Lucide (ISC-Lizenz); der Katalog ist eine kuratierte Auswahl, kein Vollimport. `lucide-react` gehört danach nicht mehr ins Laufzeit-Bundle. |
| E4 | Glyphen sind in Palettenfarben darstellbar (`icon_color`), nicht nur `currentColor`. |
| E5 | App-Icon = Buchstabe + Farbschema, **unabhängig vom Theme-Paket**. Der Master erzeugt das Icon. |
| E6 | Hell/Dunkel des Icons ist ein eigener Modus (`ICON_MODE`: `auto` = folgt `THEME_MODE`, `light`, `dark`), unabhängig vom Theme-Paket. |
| E7 | Kleine Darstellung (Mini-Layout): „PDVM“ entfällt, damit der Buchstabe lesbar bleibt. |
| E8 | Schrift der Buchstaben: öffentliche Schrift der Seite (Inter, SIL OFL 1.1), als Pfade abgelegt. |
| E9 | Öffentliche Auslieferung ohne Token ist erlaubt (Login-Logo, Favicon). Mandanten-Icons (falls später) kommen per Blob-URL über Token-`fetch`. |
| E10 | Favicon in V1; `.ico` für Start/Stop-`.bat` bleibt offen (Build-Schritt, nicht DB). |
| E11 | Der Ordner `icons/` bleibt außerhalb von Git; Quellen im Repo sind nur die Seed-Daten und Werkzeuge. |
| E12 | Icon-Picker mit Suche, Kategorien, Tags; Namen und Tags in `DE-DE` und `EN-US`. |

## 3. Icon-Referenz

Menüeinträge, Frames und Apps speichern die Referenz als **ein String-Feld** (`icon`), das bestehende Feld im Menü bleibt unverändert.

| Form | Bedeutung | Beispiel |
|---|---|---|
| `Home` | Lucide-Glyph (Altwerte bleiben gültig) | `Home` |
| `glyph:Home` | Lucide-Glyph, ausdrücklich | `glyph:Home` |
| `app:<key>` | App-Icon | `app:system` |
| `sys:<key>` | individuelles Icon | `sys:kassenlogo` |

Zusatzfelder am selben Objekt (nur bei Glyphen wirksam):
- `icon_color`: Schlüssel eines Farbschemas (`blau`, `rot_a`, ...). Fehlt das Feld, gilt `currentColor` (Theme-Textfarbe).

Eine unbekannte Referenz rendert einen sichtbaren neutralen Platzhalter mit Tooltip (Schlüssel) und wird einmal je Sitzung geloggt; es gibt keinen stillen Fallback auf Text (Regel 2.15).

## 4. Tabelle `sys_icons`

`sys_icons` liegt in der System-DB (Regel 1.7a), hat die PDVM-Standardstruktur samt Basissätzen 000/555/666 (Regel 1.12) und wird über `PDVM_SYSTEM_TABLES` angelegt. Pro Datensatz ein Icon bzw. eine Konfiguration. Der unveränderliche Schlüssel `ROOT.KEY` und `ROOT.KIND` sind Set-Once (`IMMUTABLE`, Regel 2.15).

Gemeinsame Gruppen (Regel 2.13):

```json
{
  "ROOT": {
    "TABLE": "sys_icons", "SELF_GUID": "…", "SELF_NAME": "Speichern",
    "KEY": "Save", "KIND": "glyph", "CATEGORY": "aktion", "ACTIVE": true,
    "HASH": "a1b2c3d4e5f60718", "SOURCE": "lucide", "LICENSE": "ISC"
  },
  "DE-DE": { "LABEL": "Speichern", "TAGS": ["sichern", "diskette"], "STATUS": "approved", "VERSION": "v1.0.0", "APPROVED_BY": "system", "APPROVED_AT": "…" },
  "EN-US": { "LABEL": "Save", "TAGS": ["store", "disk"], "STATUS": "approved", "VERSION": "v1.0.0", "APPROVED_BY": "system", "APPROVED_AT": "…" }
}
```

- `KIND` ∈ `glyph`, `app`, `custom`, `scheme`, `master`, `letters`.
- `HASH` = erste 16 Hex-Zeichen von SHA-256 über den Inhaltsgruppen (`GLYPH`/`APP`/`FILE`/`SCHEME`/...); wird vom Schreibpfad gesetzt, nie vom Aufrufer.
- `CATEGORY` ist ein Schlüssel aus dem Dropdown `Icons::kategorie` in `sys_dropdowndaten` (Regel 2.16, `OPTIONS.<Schlüssel>.<Sprache>`; 14 Kategorien).
- Sprachgruppen folgen den Regeln 1.16 bis 1.19 (Freigabefelder wie bei `sys_textvorlagen`; Seeds setzen `approved` mit `APPROVED_BY = "system"`). Pflichtsprachen `DE-DE`, `EN-US`; `TAGS` optional. Eintrag der Tabelle in `i18n_translation_mode_per_table_v1.json` (Modus `MANUAL`) und im Pflichtumfang (`label`).

### 4.1 Gruppen je Art

**`glyph`**: `GLYPH` = `{ "VIEWBOX": "0 0 24 24", "NODES": [["path", {"d": "…"}], ["circle", {"cx": "12", "cy": "12", "r": "3"}]] }`. Die Knotenliste entspricht dem Lucide-`iconNode`-Format (nur `path`, `circle`, `rect`, `line`, `polyline`, `polygon`, `ellipse`; ohne `key`). Das Frontend baut daraus React-Elemente (kein `innerHTML`). `KEY` ist der Lucide-Name in PascalCase (`Save`, `LayoutDashboard`). Alte oder umbenannte Namen stehen in `ROOT.ALIASES` (`Home` → `House`, `Edit` → `SquarePen`, `AlertTriangle` → `TriangleAlert`); bestehende Menüdaten bleiben damit gültig. Ein Alias ist nie der Schlüssel eines anderen Satzes.

**`app`**: `APP` = `{ "LETTER": "S", "SCHEME": "system", "OVERRIDE": { "LIGHT": {"HELL": "#…"}, "DARK": {} } }`. Der Buchstabe ist genau ein Zeichen aus `A-Z`/`0-9`. `OVERRIDE` ist optional und überschreibt einzelne Farbrollen des Schemas (im Seed nicht gesetzt).

**`custom`**: `FILE` = `{ "FORMAT": "svg" | "png", "DATA": "<svg…> bzw. Base64", "WIDTH": 128, "HEIGHT": 128, "MONO": false, "BYTES": 2048 }`. `MONO = true` bedeutet: einfarbige Form, die per CSS-Maske in `currentColor` bzw. `icon_color` gezeichnet wird (nur SVG/PNG mit Alphakanal).

**`scheme`** (37 Farbschemen: 35 Farbpaare aus dem Generator plus die App-Schemen `system` und `kasse`; `KEY` z. B. `blau`, `blau_a` (Akzent), `deep_orange`, `gruen`):
```json
"SCHEME": {
  "LIGHT": { "HELL": "#BBDEFB", "DUNKEL": "#2196F3", "PDVM": "#424242", "BUCH": "#212121" },
  "DARK":  { "HELL": "#1976D2", "DUNKEL": "#0D47A1", "PDVM": "#FFFFFF", "BUCH": "#F1F1F1" },
  "GLYPH": { "LIGHT": "#2196F3", "DARK": "#2196F3" }
}
```
Die Rollen entsprechen dem Master: `HELL` Hintergrund, `DUNKEL` L-Symbol und Trennlinie, `PDVM` Schriftzug, `BUCH` Buchstabe. `GLYPH` ist die Farbe für Glyphen je Modus. Quelle der Werte: die `CREATE_VARIANT`-Zeilen in `PDVM_Icons.bat` (`icons_build_assets_v1.py` liest sie einmalig). `system` (gelb) und `kasse` (grün) haben im Generator nur eine Variante; ihre Dunkelvariante stammt von `gelb_a` bzw. `gruen_a` und kann im Datensatz angepasst werden. Standard der Glyphfarben: die erste Rollenfarbe, die gegen den Referenzhintergrund (`#FFFFFF` hell, `#1E1E1E` dunkel) mindestens 3:1 erreicht (WCAG 1.4.11), sonst eine abgedunkelte bzw. aufgehellte Fassung; die Werte sind überschreibbar.

**`master`** (ein Satz, `KEY = APP_MASTER`): `MASTER` = `{ "VIEWBOX": "0 0 1024 1024", "FULL": "<…>", "MINI": "<…>", "MINI_BELOW_PX": 48, "LETTER_BOX": { "FULL": {"X":330,"Y":392,"W":400,"H":365}, "MINI": {"X":304,"Y":250,"W":520,"H":500} } }`. `FULL` und `MINI` sind SVG-Innenmarkup mit den Platzhaltern `{{HELL}}`, `{{DUNKEL}}`, `{{PDVM}}`, `{{BUCH}}`, `{{LETTER}}`. Alle Texte (Schriftzug „PDVM“ in Inter Regular, das L-Symbol) liegen als **Pfade** vor, es gibt keine `<text>`-Elemente. Das 1024er Raster und die Lage von Hintergrund, Trennlinie und L entsprechen den bisherigen Icons; `MINI` lässt Schriftzug und Trennlinie weg und vergrößert den Buchstaben.

**`letters`** (ein Satz, `KEY = APP_LETTERS`): `LETTERS` = `{ "FONT": "Inter Bold", "LICENSE": "OFL-1.1", "COPYRIGHT": "…", "UNITS_PER_EM": 2816, "CAP_HEIGHT": 2048, "GLYPHS": { "A": {"D": "M…", "W": 1380, "BBOX": [xmin, ymin, xmax, ymax]}, … } }` für `A-Z` und `0-9`. Die Pfade liegen in Schrifteinheiten, y nach unten, Grundlinie bei y = 0 (Oberkanten haben negative y-Werte). Erzeugt von `icons_build_assets_v1.py` aus der Schriftdatei (OFL erlaubt abgeleitete Konturen, Hinweise in `backend/config/icons/LICENSES.md`); zur Laufzeit wird keine Schrift benötigt.

### 4.2 Datendateien (Quelle des Seeds)

Alle Inhalte stehen eingecheckt in `backend/config/icons/`, erzeugt von `backend/tools/icons_build_assets_v1.py` (Entwicklungswerkzeug mit `fonttools`; die Quellen `icons/`, Schriften, npm-Pakete bleiben außerhalb des Repositorys). Das Seed-Werkzeug `seed_icons_v1.py` liest nur diese Dateien.

| Datei | Inhalt | Größe (roh / gzip) |
|---|---|---|
| `icon_catalog_v1.txt` | kuratierte Lucide-Liste (Quelle, von Hand gepflegt): ID, Kategorie, Bezeichnung DE/EN, Tags DE | – |
| `glyphs_lucide_v1.json` | 315 Glyphen mit Knoten, Aliasen, Bezeichnungen und Tags (EN-Tags aus Lucide) | 121 / 28 KB |
| `color_schemes_v1.json` | 37 Farbschemen | 17 / 1 KB |
| `app_master_v1.json` | Master-Layouts | 1,6 / <1 KB |
| `app_letters_v1.json` | Buchstaben A-Z, 0-9 | 12 / 5 KB |

Die Gesamtmenge liegt bei etwa 36 KB gzip und damit deutlich unter dem Bundle-Budget (Abschnitt 8).

## 5. App-Icon erzeugen (Server)

`icon_compose.compose_app_svg(master, letters, letter=, colors=, layout=)` (reine Funktion, Phase 1) ist die **einzige** Implementierung; `icon_service` (Phase 2) lädt die Sätze und ruft sie auf:

1. Satz `app:<key>` laden, Schema und optionale Überschreibungen auflösen, Farben des Modus (`light`/`dark`) wählen.
2. Master-Layout wählen: `full` oder `mini`.
3. Farbwerte gegen `^#[0-9A-Fa-f]{6}$` prüfen (kein Einschleusen von Markup); Platzhalter ersetzen.
4. Buchstabenpfad aus `letters` skalieren und in der `LETTER_BOX` des Layouts mittig setzen (Breite aus `W`).
5. Ergebnis ist ein in sich geschlossenes SVG ohne externe Verweise; byteweise deterministisch (gleiche Eingabe, gleicher Hash).

Layouts: `full` = Hintergrund, „PDVM“, Trennlinie, L, Buchstabe (wie die heutigen Icons). `mini` = Hintergrund, L/Linie, größerer Buchstabe, **ohne** „PDVM“. Ob statt des Schriftzugs ein kleiner Balken erscheint, entscheidet die Gestaltung des Masters (nur Datenänderung). Das Frontend wählt `mini`, wenn die Darstellungsgröße unter `MINI_BELOW_PX` liegt.

## 6. Farben und Modus

- **Palette für Glyphen:** `icon_color` verweist auf ein Schema; die Farbe liefert `SCHEME.GLYPH.<MODE>`.
- **Modus:** `ICON_MODE` (`auto`/`light`/`dark`, Standard `auto`) steht beim Benutzer in `msy_systemsteuerung` neben `THEME_MODE` und wird über denselben Schreibweg gespeichert. Der wirksame Modus ist `ICON_MODE`, bei `auto` der aufgelöste `THEME_MODE`.
- **Wechsel ohne Neuaufbau:** Das Frontend setzt je Schema die CSS-Variable `--icon-color-<key>` auf `:root` (Wert aus den Daten, wie `useTheme` Blöcke injiziert). Glyphen nutzen `color: var(--icon-color-<key>)`; ein Moduswechsel ändert nur die Variablen. App-Icons wechseln die Variante (Abschnitt 8).
- **Theme-Guard (Regel 4.2):** Farben stehen ausschließlich in Daten; im CSS/TSX gibt es keine Farbliterale, `backend/test_frontend_theme_guard.py` bleibt unverändert.
- **Kontrast:** Glyphfarben sollen gegen die Hintergründe der Theme-Pakete mindestens 3:1 erreichen (WCAG 1.4.11). Prüfung als Audit-Werkzeug (Phase 6), nicht als Speicherblocker in V1.

## 7. Backend-API

Router `backend/app/api/icons.py` ohne SQL (Regel 1.1); Logik in `backend/app/core/icon_service.py`. Gelesen wird über `PdvmDatabase` mit der System-DB (ohne Session möglich, wie `frame_runtime_service.resolve_pool_scope`).

| Endpunkt | Zugriff | Inhalt |
|---|---|---|
| `GET /api/icons/manifest` | öffentlich | Versionshash, Bundle-Hash, Schemen (Glyphfarben), App-Zuordnungen (`letter`, `scheme`, `hash`), individuelle Icons (`hash`, `format`, `mono`, `width`, `height`), `mini_below_px`. Klein (heute etwa 2 KB), `ETag`/304, `Cache-Control: no-cache`. |
| `GET /api/icons/bundle/{hash}.json` | öffentlich | Glyphen-Knoten (`glyphs`), Aliase (`aliases`) und die fertig erzeugten App-SVGs (`apps`: Schlüssel → `light`/`dark` → `full`/`mini`). Master und Buchstaben sind nicht enthalten (erzeugt wird nur auf dem Server). Inhaltsadressiert, `Cache-Control: public, max-age=31536000, immutable`; ein veralteter Hash liefert 404 (der Client holt das Manifest neu). Mit `Accept-Encoding: gzip` die vorab komprimierte Fassung (`Vary: Accept-Encoding`). |
| `GET /api/icons/file/{hash}` | öffentlich | Datei eines individuellen Icons (`image/svg+xml` oder `image/png`), unveränderlich gecacht. |
| `GET /api/icons/app/{key}.svg?mode=&layout=&v=` | öffentlich | erzeugtes App-SVG für Verbraucher ohne Bundle (`<link rel="icon">`, Loginseite vor dem Laden, Exportwerkzeuge). Mit `v` = App-Hash aus dem Manifest unveränderlich gecacht, sonst `max-age=300`; `mode`/`layout` außerhalb der Werte → 400. |
| `GET /api/icons/catalog?language=` | angemeldet | Picker-Daten: Referenz, Art, Kategorie, Label und Tags in der gewünschten Sprache (Tags der anderen Sprache angehängt, damit die Suche beide findet), Kategorien; `ETag` aus Version und Sprache (nur beim Öffnen des Pickers). |
| `POST /api/icons/upload` | `superadmin` | Multipart: `key`, `label_de`, `label_en`, `category`, `tags_de`, `tags_en`, `mono`, `file`. Legt ein individuelles Icon an oder ersetzt das mit gleichem Schlüssel; schreibt über den Gateway. 400 bei ungültiger Datei, 403 ohne Rolle. |

- **Öffentlich:** Icons enthalten keine vertraulichen Daten; dies ist Teil der Regel (Abschnitt 12). Begrenzung je IP (300 je Minute) und feste Allowlist der Pfadform (Hash 16 Hex-Zeichen, Schlüsselmuster) wie bei `public_frame_service`; Fehler im Datenzugriff liefern ein einheitliches 503 ohne Details. Antworten tragen `X-Content-Type-Options: nosniff`; SVG-Dateien zusätzlich `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; sandbox`.
- **Schreiben:** nur über `central_write_service`. Für `sys_icons` ruft der Gateway `icon_service.guard_write` (vor dem Schreiben) und `after_write` (danach) auf, wie bei `text_template_service`; `delete_record_central` ruft `guard_delete` (Rolle `superadmin`). Der Guard verlangt bei übergebener Session die Rolle `superadmin`, bereinigt Dateien, validiert je `KIND` (Abschnitt 11), setzt `HASH` neu und prüft Unveränderlichkeit von `KEY`/`KIND` und die Eindeutigkeit von `KEY` je Art unter aktiven Sätzen. Freigabefelder je Sprache (Regel 1.19): der schreibende `superadmin` gilt als Freigeber, geänderte Bezeichnungen/Tags erhöhen die Patch-Version. `after_write` und jeder Schreibzugriff in `PdvmDatabase` leeren den Icon-Cache. Seeds ohne Session gelten als vertrauenswürdig, werden aber gleich geprüft. Schreibpfade reichen die Session (`gcs`) durch.
- `test_architecture_guard.py` (Router ohne SQL, Schreiben über Gateway) und `test_icons.py` (Abschnitt 13) sichern das ab.

## 8. Performance und Synchronisation

Ziel: **keine Anfrage je Icon** und nie unnötig Daten neu laden.

1. **Katalog nicht in der GCS.** Er ist global und sitzungsunabhängig; ein Sitzungs-Cache würde ihn je Benutzer im Speicher duplizieren. Stattdessen Modul-Cache im `icon_service` (Muster `frame_runtime_service`: TTL-Fallback 30 s, `invalidate_icon_cache()` bei Schreibzugriff). Der Inhaltshash im Manifest erkennt Änderungen auch bei mehreren Backend-Prozessen.
2. **Zwei kleine Anfragen beim Start:** Manifest (revalidiert per ETag, 304) und Bundle (immutable, kommt danach aus dem Browser-Cache). Gemessen in Phase 2 mit den Seed-Daten: Manifest etwa 2 KB, Bundle etwa 16 KB gzip (Glyphen, Aliase und alle App-SVGs); das Budget von 60 KB ist weit unterschritten, die App-SVGs bleiben im Bundle.
3. **Kompression:** Das Bundle wird beim Aufbau des Stands einmal gzip-komprimiert und bei `Accept-Encoding: gzip` vorab komprimiert ausgeliefert (kein Rechenaufwand je Anfrage, keine globale Middleware in `main.py`).
4. **Frontend-Cache:** TanStack Query (`staleTime` lang, Schlüssel = Manifest-Hash). Fertige Daten-URLs der App-Icons werden je (`key`, `mode`, `layout`) einmal gebildet und gemerkt.
5. **Picker lädt den Katalog erst beim Öffnen** (`/catalog`), nicht beim Start.
6. **Keine Listenabfrage über den View-Service** für `sys_icons`, weil sonst alle Binär-/Pfaddaten gelesen würden. Manifest, Bundle und Katalog haben eigene, schlanke Lesepfade.
7. **GCS** hält nur die Benutzerwahl `ICON_MODE` (neben `THEME_MODE`). Ein künftiger Mandanten-Katalog (`msy_icons`) würde wie das Layout beim Login in die GCS geladen und im Abschnitt 7 der GCS-Spezifikation als Cache dokumentiert.
8. **Synchronisation bei Änderung:** Schreiben → `after_write` → Cache leeren → neuer Manifest-Hash → Clients holen beim nächsten Manifest-Abruf (Sitzungsbeginn, Fokuswechsel) das neue Bundle. Sofortiges Live-Update im offenen Browser ist nicht Teil von V1.

## 9. Frontend

- API: `frontend/src/api/icons.ts` (Regel 2.3).
- Zustand: `IconProvider`/`useIcons()` (Regel 2.1) lädt Manifest und Bundle, löst `ICON_MODE`/`THEME_MODE` auf und setzt die Variablen `--icon-color-<key>`.
- Komponente `PdvmIcon` (`icon`, `size`, `color`, optional `title`) ersetzt `renderMenuIcon` (der Name bleibt als dünner Wrapper für bestehende Aufrufer):
  - **Glyph:** `<svg>` aus den Knoten, `stroke="currentColor"`, Farbe über `color: var(--icon-color-<key>)`.
  - **App-Icon:** `<img>` mit Daten-URL des erzeugten SVG; Layout `mini` bei `size < MINI_BELOW_PX`.
  - **Individuell:** `<img src="/api/icons/file/{hash}">`; bei `MONO` CSS-`mask-image` mit `background-color: currentColor` bzw. `icon_color`.
- Größe über den Parameter `size` (Standard 16 px) und Farbe über `icon_color`; die Block-Variablen `--block-menu-icon-*` (THEMING 5.8) werden nicht eingeführt, weil sie im Token-Schema nicht vorgesehen sind (`test_frontend_theme_guard.py`). Struktur-CSS (`styles/components/pdvm-icon.css`) ohne Farbliterale.
- Favicon: die Komponente `AppFavicon` setzt `<link rel="icon">` auf das Mini-App-Icon (SVG, wirksamer Modus). Im Menübereich gilt `ROOT.ICON` des aktuellen Menüs, sonst das App-Icon der aktiven Anwendung (`MenuFavicon` in `App.tsx`), vor der Anmeldung und ohne passendes Icon `app:system`.
- `MENU_ICON_OPTIONS` ist entfernt (Regel 2.16); der Menü-Editor nutzt den `icon_picker` (Phase 4). Die Emoji-Zuordnung `iconMap` im `Dashboard.tsx` ist entfernt.
- `lucide-react` wird von der Laufzeit nicht mehr importiert; der Eintrag in `package.json` bleibt, weil `icons_build_assets_v1.py` die Aliase aus dem Paket liest (Verschieben nach `devDependencies` braucht eine Aktualisierung der Lockdatei).

## 10. Zuordnung

| Ort | Feld | Wert |
|---|---|---|
| Menüeintrag (`sys_menudaten`, GRUND/VERTIKAL) | `icon`, optional `icon_color` | Glyph, App- oder individuelles Icon |
| Anwendung | App-Icon mit dem Anwendungsnamen (`params.app_name`) in Kleinbuchstaben als Schlüssel, z. B. `administration` | Namenskonvention; kein Zusatzfeld. Mehrere Anwendungen können dasselbe Menü nutzen, deshalb steht die Zuordnung nicht im Menüsatz. `ROOT.ICON` eines Menüs bleibt als optionale Überschreibung möglich |
| Startmenü-Eintrag einer Anwendung (`open_app_menu`) | `icon` | `app:<key>` |
| Dialog-/Frame-Tab | `ICON`, optional `ICON_COLOR` am Tab-Element (`ROOT.TAB_ELEMENTS`) | Referenz wie bei Menüeinträgen; das Backend reicht sie in `tab_modules` weiter, das Frontend zeigt sie über `PdvmTabLabel` |
| Browser-Tab/Favicon | `ROOT.ICON` des Menüs, sonst App-Icon der aktiven Anwendung, sonst `app:system` | – |
| Kopfzeile unter dem Header | App-Icon der aktiven Anwendung neben dem Anwendungsnamen | – |
| Login, Header | feste Referenz `app:system` | – |

Die Auswahl erfolgt im Menü-Editor und in Frames über die neuen Controls (Abschnitt 11). Die Zuordnung steht nie im Code.

## 11. Verwaltung, Upload, Validierung

**Rechte:** Nur `superadmin` legt an oder ändert `sys_icons`-Sätze (`security.require_superadmin_user` am Upload-Endpunkt, `guard_write` im Gateway). Lesen und Verwenden darf jeder.

**Controls (Regel 2.15, Control-Typ-Registrierung wie in `PdvmInputControl`; freigegeben in Regel 1.10a):**
- `icon_picker`: Auswahl einer Referenz (Glyph, App, individuell) mit Suche (Name, Stichwort und Alias in beiden Sprachen, ohne Akzente), Art (Symbole/Apps/Eigene) und Kategorie; Vorschau am Feld, Entfernen-Schaltfläche. `CONFIGS.icon_picker.kinds` (Liste aus `glyph`, `app`, `custom`) schränkt die Arten ein. Gespeichert wird die vollständige Referenz (`glyph:Save`, `app:system`, `sys:<key>`); Altwerte werden erkannt und im Katalog markiert.
- `icon_color`: Auswahl eines Farbschemas als Farbfelder (Daten aus dem Manifest, Beschriftung aus dem Katalog). `CONFIGS.icon_color.source` = `glyph` (Standard, Farbe der Glyphen im wirksamen Modus, mit „Keine (Textfarbe)“) oder `scheme` (App-Farben, z. B. `APP.SCHEME`).
- `icon_upload`: Datei auswählen (`FILE.DATA`): liest SVG als Text bzw. PNG als Base64, prüft Typ und Größe (64 KB) und zeigt eine Vorschau. Bereinigung, Prüfung und Formaterkennung erledigt der Schreib-Guard beim Speichern; das Control schreibt wie jedes andere Control nur in den Datensatz.
- Der Katalog (`GET /api/icons/catalog`) wird erst geladen, wenn Picker oder Farbauswahl ihn brauchen (TanStack Query, 5 Minuten, Schlüssel mit Manifestversion und Sprache). Feste Texte stehen in `i18n/uiTexts.ts` (Deutsch und Englisch).

**Verwaltung (`seed_icon_dialogs_v1.py`):** Menüeintrag „Icons“ (Admin-Administration, `roles: ["superadmin"]`) öffnet den Dialog `Icons` mit der View (Schlüssel, Art, Kategorie, Aktiv, Quelle) und dem Frame `Icons Edit` (Tabs Icon, Deutsch, English, Datei, App-Icon). Controls `SYS_*` nach Regel 1.10 (`SYS_ROOT_KEY`, `SYS_ROOT_HASH`, `SYS_DE_DE_LABEL`, `SYS_KIND`, `SYS_DATA`, `SYS_SCHEME` u. a.), Art-Dropdown `Icons::art`. Schlüssel und Art sind nach der Anlage unveränderlich (`IMMUTABLE`), Hash, Format, Maße, Version und Freigabestatus sind schreibgeschützt. Neue individuelle Icons und neue App-Icons entstehen über „Neuer Satz“ im Dialog; der Schreib-Guard ergänzt dabei Vorgaben (Art `custom`, aktiv, Quelle, `SELF_NAME` aus dem Schlüssel), wandelt Stichwörter (Komma-getrennt) in Listen, setzt den App-Buchstaben in Großbuchstaben und entfernt leere Inhaltsgruppen anderer Arten. Farbschemen, Master und Buchstaben sind im Dialog nur in Metadaten (Aktiv, Bezeichnung) änderbar; ihre Inhaltsgruppen bearbeitet der JSON-Dialog „Systemtabellen (JSON) pflegen“. `POST /api/icons/upload` bleibt als Schnittstelle für Skripte bestehen.

**Menü-Editor:** Das Feld `icon` verwendet den `icon_picker` (Vorschau am Feld), darunter erscheint für Glyphen die Farbwahl `icon_color`; bei einem App- oder individuellen Icon entfällt die Farbe. Die frühere feste Liste `MENU_ICON_OPTIONS` im Code ist entfernt (Regel 2.16).

Die Pflege der `sys_icons`-Sätze (Liste, Bearbeiten, Historisierung) läuft über Dialog/View/Frame; neue Felder stehen in `sys_control_dict`.

**Validierung beim Speichern (Guard):**
- `KEY`: `^[A-Za-z][A-Za-z0-9_-]{0,63}$`; eindeutig unter aktiven Sätzen; unveränderlich.
- **SVG:** höchstens 64 KB, höchstens 1000 Elemente, Tiefe 16. Das SVG wird nicht durchgereicht, sondern neu aufgebaut. Erlaubte Elemente: `svg`, `g`, `path`, `rect`, `circle`, `ellipse`, `line`, `polyline`, `polygon`, `defs`, `linearGradient`, `radialGradient`, `stop`, `clipPath`, `mask`; erlaubte Attribute: Geometrie- und Darstellungsattribute (kein `class`). Entfernt werden still: `title`, `desc`, `metadata` und alles in fremden Namensräumen (`inkscape:`, `sodipodi:`); `style`-Attribute werden in erlaubte Darstellungsattribute umgesetzt. Abgelehnt (400) werden: jedes andere Element (`script`, `style`, `foreignObject`, `image`, `a`, `text`, `use`, Animationen), `on*`-Attribute, `href` außer `#id` (nur an Verläufen), `url()` außer `url(#id)`, `javascript:`, `data:`, `DOCTYPE`/`ENTITY`, ein falsches Wurzelelement und eine fehlende `viewBox` (oder Breite/Höhe in Pixeln). Gespeichert wird der bereinigte Text; `width`/`height` entfallen, Maße stehen in `FILE.WIDTH/HEIGHT`.
- **PNG:** höchstens 64 KB, höchstens 256 × 256 px; Signatur, Chunk-Aufbau und Prüfsummen (CRC) werden geprüft, `IHDR` zuerst, `IEND` zuletzt. Das Format wird am Inhalt erkannt, nicht am Dateinamen.
- **App:** `LETTER` ein Zeichen aus `A-Z0-9`; `SCHEME` verweist auf einen aktiven `scheme`-Satz; Farbwerte `#RRGGBB`.
- **Historisierung:** Entfernen setzt `gilt_bis` (Regel 1.23); Referenzen auf nicht mehr vorhandene Icons zeigen den Platzhalter (Abschnitt 3). Eine „Verwendet in“-Prüfung vor dem Entfernen ist nicht Teil von V1.

## 12. Architekturkonformität

| Regel | Umsetzung |
|---|---|
| 1.1 | Router ohne SQL; Lesen über `PdvmDatabase`, Schreiben über `central_write_service` |
| 1.7a, 1.12, 1.13 | Tabelle `sys_icons` (System-DB), Basissätze 000/555/666, Neuanlage nach Standardalgorithmus |
| 1.16–1.19 | Sprachgruppen `DE-DE`/`EN-US`, Freigabefelder, Einträge in den I18N-Konfigurationen |
| 2.1–2.3 | `IconProvider`, `api/icons.ts`, generisches Rendering |
| 2.2 | Frontend rendert nur die gelieferten Referenzen |
| 2.15 | Controls `icon_picker`, `icon_color`, `icon_upload` über Frames; kein stiller Fallback |
| 2.16 | Kategorien in `sys_dropdowndaten`; keine Optionsliste im Code |
| 4.2 | Keine Farbliterale in CSS/TSX; Größe/Farbe über `block_menu_icon` |
| 4.3 | `MENU_SYSTEM.md`: Referenzformat und `icon_color` |
| Öffentlichkeit | `/api/icons/*` (Lesen) ist bewusst ohne Token, weil Icons nichts Vertrauliches enthalten dürfen; Einschränkung durch IP-Begrenzung, Allowlist und Header |

Regel 1.25 ist seit Abschluss von Phase 2 verbindlich; die Tests stehen in der Tabelle von Abschnitt 5 der Architekturregeln. Frontend-Darstellung: Phase 3 umgesetzt.

## 13. Umsetzungsplan

Jede Phase endet mit lauffähigem Stand und Tests; die Reihenfolge ist abhängig (P1 → P2 → P3 → P4 → P5).

### Phase 0: Entscheidungen und Regeln (dieser Stand)
- Spezifikation, Regel 1.25 (Entwurf), Menü-Spezifikation ergänzt.
- Abnahme der Annahmen aus Abschnitt 14.

### Phase 1: Master und Datenbasis (umgesetzt 2026-12-02)
- Master (Texte als Pfade, `FULL`/`MINI`, Platzhalter, Buchstabenfelder) und Buchstaben-Pfade: erzeugt von `backend/tools/icons_build_assets_v1.py` (Abschnitt 4.2) statt von Hand in Inkscape; Sichtprüfung mit Inkscape (volle und Mini-Variante, 256 und 32 px).
- Tabelle `sys_icons` in `PDVM_SYSTEM_TABLES`, Basissätze 000/555/666, Dropdown `Icons::kategorie`, I18N-Konfigurationseinträge (`i18n_translation_mode_per_table_v1.json`, `i18n_language_release_model_v1.json`).
- `seed_icons_v1.py`: 37 Schemen, Master, Buchstaben, Apps `system` (S) und `kasse` (K), 315 Lucide-Glyphen (alle bisherigen `MENU_ICON_OPTIONS` und die in `sys_menudaten` verwendeten Namen, über Aliase auch `Home`, `Edit`, `AlertTriangle`) mit DE/EN-Labels, Kategorien und Tags; Lizenzvermerke in `backend/config/icons/LICENSES.md` und im Satz (`ROOT.LICENSE`). In `pdvm_system` angewandt: 356 Icon-Sätze plus Basissätze; Wiederholung ändert nichts.
- Gemeinsame Bausteine: `app/core/icon_records.py` (Satzformen, `HASH`, Strukturprüfung `validate_icon_daten`, in Phase 2 vom Guard genutzt) und `app/core/icon_compose.py`.
- **Abnahme:** `seed_base_records.py --db pdvm_system` meldet für `sys_icons` keine Änderung; `backend/test_icons_data.py` (18 Tests: Schemen und Glyphfarben, Katalog und Aliase, Zusammensetzen aller Buchstaben/Layouts/Modi, Ablehnung ungültiger Eingaben, Seed-Sätze, Datenbudget) grün. Die Gesamttestlauf zeigt vier Fehler außerhalb dieser Arbeit (`test_dialog_frame_control_guardrails.py` zwei, Passwort-Tests zwei).

### Phase 2: Backend (umgesetzt 2026-12-02)
- `icon_service.py`: Stand aus den aktiven Sätzen (Manifest, Bundle, Dateien, Katalog, erzeugte App-SVGs) mit Modul-Cache (30 s, Invalidierung bei jedem Schreibzugriff auf `sys_icons`), Schreib-Guard, `guard_delete`, Upload (`save_custom_icon`); `icon_files.py`: SVG-Bereinigung und PNG-Prüfung; `api/icons.py`: Endpunkte aus Abschnitt 7 mit IP-Begrenzung, einheitlichem 503 und Sicherheits-Headern; Gateway-Anbindung in `central_write_service.py` (`create`/`update`/`delete`). Router in `main.py` unter `/api/icons` eingebunden. Kategorien kommen aus dem Dropdown `Icons::kategorie` (Rückfall auf die eingebauten Werte).
- Gegen die Entwicklungsdatenbank geprüft (temporärer Server): Manifest 2,3 KB mit 304 bei passendem `ETag`, Bundle 16,7 KB gzip mit `immutable`, App-SVG 1 KB, Katalog und Upload ohne Token 401.
- **Abnahme:** `backend/test_icons.py` (56 Tests: Dateiprüfung mit Angriffsmustern, Stand und Budget, Katalog je Sprache, Guard mit Rollen/Unveränderlichkeit/Eindeutigkeit/Freigabe, Gateway und Löschen, Cache-Invalidierung, alle Endpunkte mit Headern, 304, 429, 503, Upload mit Anlegen und Ersetzen) grün; `test_architecture_guard.py` und `test_router_sql_free.py` grün. Regel 1.25 ist verbindlich. Im gesamten Lauf bleiben die vier bekannten Fehler außerhalb dieser Arbeit.

### Phase 3: Frontend-Darstellung (umgesetzt 2026-12-02)
- `api/icons.ts`, `contexts/IconContext.tsx` (`IconProvider` in `main.tsx` über der App, damit Login und Mandantenauswahl ohne Sitzung funktionieren; Manifest per TanStack Query mit Revalidierung bei Fokus nach 5 Minuten, Bundle inhaltsadressiert und unbegrenzt gehalten, beim Aktualisieren bleiben die alten Icons stehen), `utils/iconRef.ts` (Referenz-Parser, Altwerte wie `file-text` und Aliase), `components/common/PdvmIcon.tsx`, `AppFavicon.tsx`, `styles/components/pdvm-icon.css`. `renderMenuIcon` ist ein Wrapper um `PdvmIcon` (mit `icon_color` aus dem Menüeintrag).
- Modus: der wirksame Modus folgt `ICON_MODE`, bei `auto` dem `data-theme` auf `:root` (per `MutationObserver`, daher auch vor der Anmeldung). Backend: `ICON_MODE` wird neben `THEME_MODE` in `msy_systemsteuerung` gespeichert (`POST /api/layout/preferences/icon`), `GET /api/layout/resolved` liefert `icon_mode`; `ThemeContext` übernimmt den Wert beim Laden des Themes (`syncIconMode`), lokal in `localStorage` gespiegelt. Einstellung im Design-Editor („Meine Einstellungen“, Feld „App-Icons“).
- Eingesetzt: Login-Logo und Header (`app:system`), Dashboard (Icon aus dem Menü statt Emoji), Menüs (Horizontal/Vertikal/Editor-Vorschau), Favicon.
- `MINI_BELOW_PX` auf 48 angehoben (Datenänderung am Master, `seed_icons_v1.py --refresh`): bei 32 und 40 px ist „PDVM“ nicht lesbar; Header (40 px) zeigt damit das Mini-Layout, Login (72 px) das volle.
- **Bundle (Produktions-Build, vorher/nachher):** Hauptbündel 2 448 KB → 1 652 KB (gzip 627 KB → 481 KB), 1 766 → 205 Module, weil `lucide-react` nicht mehr importiert wird (Gewinn rund 800 KB bzw. 146 KB gzip).
- **Abnahme:** `tsc` fehlerfrei, `vite build` erfolgreich; `test_frontend_theme_guard.py` grün; zusätzliche Backend-Tests in `test_icons.py` (`ICON_MODE`: Standard und ungültige Werte, Speichern wie `THEME_MODE`, Validierung). Sichtprüfung im Browser mit einer temporären Prüfseite gegen die Entwicklungsdatenbank (nicht eingecheckt): Glyphen inklusive Aliase, Palettenfarben, App-Icons hell/dunkel in 96/64/32 px (voll) und 24/16 px (mini), unbekannte Referenzen als Platzhalter mit Konsolenwarnung, Moduswechsel ohne Neuladen, Favicon als Mini-SVG, Login mit Logo. Nicht geprüft: die angemeldeten Ansichten (Menü, Header, Design-Editor), weil dafür keine Zugangsdaten vorlagen.

### Phase 4: Verwaltung und Auswahl (umgesetzt 2026-12-03)
- Controls `icon_picker`, `icon_color`, `icon_upload` an allen Stellen der Control-Typ-Registrierung (`PdvmInputType`/`normalizeInputType`, `normalizePicType` im Dialog, `SIMPLE_FIELD_TYPES`, `PdvmFrameForm`); Komponenten `PdvmIconPicker` (mit Auswahlfenster), `PdvmIconColorInput`, `PdvmIconUpload`, Hook `useIconCatalog`, Stile in `PdvmIconControls.css` (nur Variablen), Texte DE/EN in `uiTexts.ts`. Das Manifest liefert zusätzlich `swatch` (App-Farben je Modus) je Farbschema.
- Verwaltung: `seed_icon_dialogs_v1.py` (Controls `SYS_*`, Dropdown `Icons::art`, Frame, View, Dialog, Menüeintrag nur `superadmin`); in `pdvm_system` angewandt. Schreib-Guard um Vorgaben und Aufbereitung für Dialogsätze erweitert (Abschnitt 11); das Dateiformat folgt dem Inhalt.
- Menü-Editor nutzt den Picker und `icon_color`; `MENU_ICON_OPTIONS` entfernt.
- Neuanlage (Regel 1.13): Der Seed legt in `sys_icons` 555 die ROOT-Vorgaben und die leeren Gruppen `DE-DE`, `EN-US`, `FILE`, `APP` an und in 666 `TEMPLATES` die gleichnamigen Vorlagen (der Platzhalter `TEMPLATES: {}` des Standard-Seeders entfällt). Der Name aus dem Anlegen-Fenster wird vom Guard als Schlüssel (`ROOT.KEY`) übernommen. Der Dialog legt den Satz zuerst leer aus der Vorlage an und speichert danach den Inhalt: der leere Satz (ohne Inhalt und Bezeichnung, Satz noch nicht vorhanden) wird vom Guard als inaktiver Platzhalter (`ACTIVE: false`) akzeptiert; erst das folgende Speichern wird voll geprüft.
- **Abnahme:** `test_icons.py` (u. a. Dialogsätze, Formaterkennung, App-Buchstabe, Manifest-`swatch`) und `test_icons_data.py` (Konsistenz des Verwaltungs-Seeds: Namen, Schreibschutz, Konfiguration, Frame-Tabs, View-Spalten, Menürolle) grün; `audit_system_data.py` ohne Befund zu den neuen Controls; `tsc` und `vite build` fehlerfrei (Hauptbündel 1,66 MB, gzip 484 KB); der Frame lädt über den Runtime-Dienst mit allen Feldern, Typen, Vorgaben und Optionen (Art 6, Kategorie 14). Im Browser mit einer temporären Prüfseite (nicht eingecheckt, Token zu Prüfzwecken selbst ausgestellt) geprüft: Picker mit Suche (englische Oberfläche findet „diskette“, „kasse“), Auswahl, Farbfelder beider Quellen, Upload von SVG, Ablehnung von Textdatei und zu großer Datei, schreibgeschützter Zustand. **Nicht geprüft** (keine Zugangsdaten, kein Mandanten-Session): der Dialog „Icons“ selbst (Neuanlage, Speichern über den Schreib-Guard mit echter Sitzung) und der Menü-Editor.

### Phase 5: Zuordnung und Migration (umgesetzt 2026-12-03)
- App-Icons der Anwendungen (`seed_icons_v1.py`, `APPS`): `administration` (A, `blau`), `benutzerdaten` (U, `teal_a`), `testbereich` (B, `hellgruen_a`), `personalwesen` (P, `deep_purple`), `finanzwesen` (F, `amber_a`), zusätzlich `system` (S) und `kasse` (K). Die Hell/Dunkel-Angabe der ursprünglichen Dateinamen (`..._Light_...`, `..._Dark_...`) entfällt: beide Varianten stecken im Farbschema, gewählt wird nach `ICON_MODE`.
- Zuordnung: `tools/seed_menu_app_icons_v1.py` setzt `icon: app:<key>` an allen Menüeinträgen mit `open_app_menu` ohne eigenes Icon (Startmenü, Testmenü); das Favicon und die Kopfzeile (`StichtagsBar`, Prop `headingIcon`) verwenden das App-Icon der aktiven Anwendung (`MenuContext.currentApp`).
- Tab-Icons: `ICON`/`ICON_COLOR` an den Tab-Elementen von Dialogen und Frames (`dialog_runtime_config` → `tab_modules`, Frontend `PdvmTabLabel` für Dialog-Tabs, Frame-Edit-Tabs und Menü-Edit-Tabs). `seed_icon_dialogs_v1.py` setzt sie für Dialog und Frame „Icons“ (nachträglich auch an vorhandenen Sätzen, vorhandene Werte bleiben). Der Platzhalter `tab_icon` im Entwurf von `element_list_service` ist damit gegenstandslos.
- Bestandsdaten: `tools/check_icon_references_v1.py` (nur lesend) prüft `icon`/`icon_color` aller Menüeinträge sowie `ICON`/`ICON_COLOR` der Tab-Elemente gegen den Katalog: 74 Referenzen, 0 unbekannt (Altwerte wie `Home`, `file-text` gelten über Aliase). Mandanten-Datenbanken haben keine Menütabellen (`sys_menudaten` ist die einzige), weitere Prüfungen entfallen.
- Offen: Die Element-Editoren für Tabs (Dialog-/Frame-Editor) bieten das Feld `ICON` noch nicht an; bis dahin wird es im JSON-Editor („Systemtabellen (JSON) pflegen“) gesetzt. Eine Erweiterung wäre ein Control `icon_picker` im Frame der Tab-Elemente (reine Datenänderung).
- Dokumentation: `MENU_SYSTEM.md`, `THEMING_SYSTEM.md` 5.8, `backend/SERVICE_ARCHITECTURE.md`, `backend/tools/README.md`, GCS-Spezifikation (Einstellung `ICON_MODE`), Regeltabelle in Abschnitt 5 der Architekturregeln.

### Phase 6: Optional
- `msy_icons` (Mandanten-Icons) mit Blob-URL über Token-`fetch`, Mandanten-Manifest in der GCS, Rollen- und Rechtefrage dazu.
- Kontrast-Audit der Glyphfarben gegen alle Theme-Pakete.
- Build-Schritt `.ico`/PWA aus dem Server-Renderer (für Start/Stop-`.bat`-Verknüpfungen).
- „Verwendet in“-Prüfung beim Entfernen.

## 14. Annahmen und offene Punkte

Annahmen (gelten, bis sie widerrufen werden):
1. Die Anwendung wird über den Anwendungsnamen (`app_name` in Kleinbuchstaben = App-Icon-Schlüssel) mit ihrem Icon verbunden, nicht über `MEINEAPPS` je Benutzer und nicht über das Menü (Menüs können von mehreren Anwendungen geteilt werden).
2. Die Schrift ist **Inter Bold** (Seitenschrift). Das ändert die Buchstabenform gegenüber den heutigen monospace-Icons; Alternative `Fira Code Bold` (`--font-mono`) erhält die Optik.
3. Glyphen-Standardfarben werden aus den Rollenfarben des Schemas abgeleitet (mindestens 3:1 gegen `#FFFFFF`/`#1E1E1E`) und sind pro Schema überschreibbar.
4. Die I18N-Pflichten (1.16–1.19) gelten für Icon-Bezeichnungen wie für Textvorlagen; eine Erleichterung wäre eine bewusste Ausnahme.
5. `ICON_MODE` ist reine Benutzerwahl; ein Mandanten-Standardwert ist nicht vorgesehen.

Offen:
- Der Umfang des Lucide-Katalogs (315 Glyphen, 14 Kategorien) ist ein Vorschlag; Streichungen und Ergänzungen laufen über `icon_catalog_v1.txt` und `seed_icons_v1.py --refresh`.
- Die Dunkelvarianten von `system` und `kasse` sind abgeleitet (Abschnitt 4.1) und warten auf deine Gestaltung.
- Gestaltung des Mini-Layouts: ohne „PDVM“, ohne Balken; der Buchstabe füllt etwa 62 % der Höhe (Box 620 × 640 von 1024), der L-Winkel liegt eng am Rand, damit das Icon auch bei 16 px (Browser-Tab, Edge-Seitenleiste) lesbar bleibt. Ein kleiner Balken wäre eine reine Datenänderung am Master.
- Bundle-Budget ≤ 60 KB gzip: mit den Seed-Daten gemessen etwa 16 KB (Phase 2).
- Ob die `.ico`-Erzeugung für lokale Start/Stop-`.bat` später gebraucht wird.
