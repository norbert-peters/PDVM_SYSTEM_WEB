# PDVM Hilfe und Tooltips V1

Status: Spezifikation mit Umsetzungsplan (Entscheidungen des Betreibers vom 2026-12-06 eingearbeitet); **Phase 0 und Phase 1 umgesetzt (2026-12-06), Phase 2 umgesetzt (2026-12-06), Phase 3 umgesetzt (2026-12-07), Phase 4 umgesetzt (2026-12-09), Phase 5 umgesetzt (2026-12-09), Phase 6 umgesetzt (2026-12-09)**, Phase 7 (optional) offen
Datum: 2026-12-06
Bezug: `ARCHITECTURE_RULES.md` (Regeln 1.1, 1.7a, 1.10, 1.12, 1.16 bis 1.20, 1.23, 1.26, 2.15, 2.16), `PDVM_ICONS_SPEC_V1.md`, `PDVM_TEXTVORLAGEN_SPEC_V1.md`, `PDVM_BERECHTIGUNGEN_KONZEPT_V1.md`, `PDVM_TABELLENTYPEN_UND_I18N_STRUKTUR_SPEC_V1.md`

## 1. Ziel

Jedes Eingabefeld, jeder Dialog, jede View, jeder Frame und jede Anwendung hat ein „?“ mit einer Hilfe. Menüeinträge und Aktionsschaltflächen haben einen Tooltip. Alle Texte stehen **in der Datenbank**, sind in Deutsch und Englisch pflegbar und können je Mandant ersetzt oder ergänzt werden. Die Hilfetexte bestehen aus **Blöcken** (Titel, Überschriften, Text, Hinweis, Wichtig, Achtung, Tipp, Listen, Bilder) und erscheinen überall im gleichen Layout. Am Ende bilden sie zusammen die **Anwendungshilfe** (Basis → Hilfe).

## 2. Entscheidungen

| Nr. | Thema | Entscheidung |
|---|---|---|
| 1 | Format | **Block-Modell** (JSON), kein HTML, kein RTF, kein Markdown |
| 2 | Übersetzung | **Kein Übersetzungsdienst.** Die Sprachen stehen im Editor nebeneinander und werden von Hand übersetzt. |
| 3 | Maschinelle Freigabe | entfällt (kein Status `machine`) |
| 4 | Mandant | Mandantentext **ersetzt** den Systemtext **oder ergänzt** ihn, wählbar je Text und Sprache |
| 5 | Fehlende Hilfe | Das „?“ bleibt sichtbar. Wer die Rolle hat, kann darüber sofort einen Text anlegen. |
| 6 | Sichtbarkeit | Hilfe nur zu Objekten, die der Benutzer sehen darf (Abschnitt 8) |
| 7 | Sprachen | `DE-DE` und `EN-US`. Kein Italienisch (auch kein `uiTexts`-Wörterbuch). `EN-EN` wird auf `EN-US` umgestellt. |
| 8 | Bilder | Ja, mit den vorhandenen Bausteinen des Icon-Systems (Abschnitt 7) |
| 9 | Editor | **Eigener Blockeditor** aus vorhandenen Bausteinen, keine neue Bibliothek |
| 10 | Tooltips | nur für **Menüeinträge** und **Aktionsschaltflächen**; Eingabefelder haben **nur** die Hilfe (kein Tooltip) |
| 11 | Erstbefüllung | Entwürfe der deutschen Texte (und, soweit Bezeichnungen vorliegen, englische) erzeugt das Entwicklerteam; der Betreiber prüft jeden Dialog und korrigiert |
| 12 | Freigabe | Jeder mit der Rolle `sys_hilfe` darf Systemtexte freigeben |
| 13 | Rollen | `sys_hilfe` (System) und `man_hilfe` (Mandant) |

## 3. Begriffe

- **Ziel** (`TARGET_TYPE` + `TARGET_UID`): das Objekt, zu dem ein Text gehört.
- **Hilfe**: formatierter Text aus Blöcken, in `sys_beschreibungen` / `msy_beschreibungen`.
- **Tooltip**: ein kurzer Text ohne Formatierung, in `sys_tooltipdaten` / `msy_tooltipdaten`.
- **System-Text**: gilt für alle Mandanten. **Mandanten-Text**: gilt nur im Mandanten und ersetzt oder ergänzt den Systemtext.
- **Entwurf / freigegeben**: Ein Text ist erst nach Freigabe für normale Benutzer sichtbar (Abschnitt 5.3).

Ziele der Hilfe (`TARGET_TYPE`):

| Typ | `TARGET_UID` | Beispiel |
|---|---|---|
| `control` | UID in `sys_control_dict` | Hilfe zu einem Eingabefeld (gilt in jedem Frame, in dem das Control vorkommt) |
| `frame` | UID in `sys_framedaten` | Hilfe zu einer Maske (und zum Dialog-Reiter, der sie enthält) |
| `frame_tab` | `<Frame-UID>:<Reiternummer>` (1 bis 99) | Hilfe zu einem Reiter innerhalb einer Maske; Sichtbarkeit wie `frame`; nicht per `help:`-Link ansprechbar |
| `view` | UID in `sys_viewdaten` | Hilfe zu einer Liste (und zum Dialog-Reiter, der sie enthält) |
| `dialog` | UID in `sys_dialogdaten` | Hilfe zu einem Dialog |
| `app` | UID des Katalogsatzes in `sys_anwendungen` | Hilfe zu einer Anwendung |
| `menu` | UID in `sys_menudaten` | Hilfe zu einem Menü |
| `chapter` | frei vergebene UID | allgemeines Kapitel (Einführung, Glossar) |

Ziele der Tooltips: `menu_item` (Eintrag in `sys_menudaten`, UID des Eintrags) und `action` (Control vom Typ `action`).

Feste Schaltflächen des Renderers (z. B. „Speichern“) behalten ihre Texte in `frontend/src/i18n/uiTexts.ts` (Regel 2.15); sie sind kein Ziel dieser Spezifikation.

## 4. Datenmodell

Tabellen: `sys_beschreibungen` und `sys_tooltipdaten` (System-DB, Regel 1.7a) sowie **neu** `msy_beschreibungen` und `msy_tooltipdaten` (Mandanten-DB). Alle haben die PDVM-Standardstruktur samt Basissätzen 000/555/666 (Regel 1.12).

**Schlüssel:** Ein Datensatz je Ziel. Die UID ist `uuid5(NS_HILFE, "<TARGET_TYPE>:<TARGET_UID>")`; der Mandantensatz trägt **dieselbe UID** wie der Systemsatz. Damit ist der Zugriff ein Punktzugriff, das Überschreiben braucht keine Zuordnungstabelle, und gebündelt liest man mit `uid = ANY(...)`.

### 4.1 Hilfesatz (`*_beschreibungen`)

```json
{
  "ROOT": {
    "TABLE": "sys_beschreibungen", "SELF_GUID": "…", "SELF_NAME": "help: control: ASY_EMAIL",
    "RECORD_TYPE": "help", "TARGET_TYPE": "control", "TARGET_UID": "…"
  },
  "DE-DE": {
    "TITLE": "E-Mail-Adresse",
    "BLOCKS": [
      {"ID": "b1", "TYPE": "p", "TEXT": "Hier steht die **Anmelde-Adresse** des Benutzers."},
      {"ID": "b2", "TYPE": "warning", "TEXT": "Eine Änderung wirkt sofort bei der nächsten Anmeldung."}
    ],
    "STATUS": "approved", "VERSION": "v1.0.0", "APPROVED_BY": "<Benutzer-UID>", "APPROVED_AT": "2026340.60000",
    "DRAFT": {
      "TITLE": "E-Mail-Adresse", "BLOCKS": [ … ], "STATUS": "review",
      "UPDATED_BY": "<Benutzer-UID>", "UPDATED_AT": "2026341.50000"
    }
  },
  "EN-US": { "TITLE": "Email address", "BLOCKS": [ … ], "STATUS": "approved", … }
}
```

- **Sprachgruppen** wie bei `sys_icons` und `sys_textvorlagen` (Regeln 1.16 bis 1.19): je Sprache `STATUS` (`new`, `review`, `approved`; **`machine` kommt nicht vor**), `VERSION` (`vN.N.N`), `APPROVED_BY`, `APPROVED_AT`. Pflichtsprache ist nur `DE-DE`; `EN-US` ist wünschenswert.
- **Entwurf und freigegebene Fassung** liegen nebeneinander (`DRAFT` bzw. Hauptgruppe): Speichern schreibt nur den `DRAFT`. Normale Benutzer sehen weiter die freigegebene Fassung; die Freigabe kopiert den `DRAFT` in die Hauptgruppe, setzt `APPROVED_BY/AT` und erhöht die Patch-Version (erste Freigabe `v1.0.0`) und entfernt den `DRAFT`.
- **Mandantensatz:** je Sprache zusätzlich `MODE` = `replace` (ersetzt den Systemtext) oder `append` (wird hinter den Systemtext gestellt).
- **Kapitel** (`RECORD_TYPE` = `chapter`): zusätzlich `ROOT.PARENT` (UID des Elternkapitels oder leer), `ROOT.SORT` und `ROOT.APP` (optional: Kapitel gehört zu einer Anwendung und ist nur sichtbar, wenn diese verfügbar ist).
- **Bilder** (`RECORD_TYPE` = `image`): siehe Abschnitt 7.

### 4.2 Tooltipsatz (`*_tooltipdaten`)

```json
{
  "ROOT": {"TABLE": "sys_tooltipdaten", "TARGET_TYPE": "menu_item", "TARGET_UID": "…", "SELF_NAME": "tooltip: menu_item: …"},
  "DE-DE": {"TEXT": "Öffnet die Benutzerverwaltung", "STATUS": "approved", "VERSION": "v1.0.0", "APPROVED_BY": "…", "APPROVED_AT": "…"},
  "EN-US": {"TEXT": "Opens user management", "STATUS": "approved", …}
}
```

Ein Tooltip hat höchstens 200 Zeichen und keine Formatierung. Der Mandantentext **ersetzt** den Systemtext (kein `append`). Freigabe wie bei der Hilfe, ohne `DRAFT`-Fassung (Speichern mit „Freigeben“ in einem Schritt ist möglich).

### 4.3 Blöcke

Jeder Block hat `ID` (`^[a-z][a-z0-9]{0,11}$`, eindeutig im Text, bleibt beim Verschieben und beim Kopieren der Struktur erhalten) und `TYPE`:

| `TYPE` | Inhalt | Darstellung |
|---|---|---|
| `h1`, `h2`, `h3` | `TEXT` | Überschrift in drei Stufen (der Seitentitel ist `TITLE`) |
| `p` | `TEXT`, optional `VARIANT` = `normal` / `lead` / `small` | Absatz |
| `note` | `TEXT`, optional `TITLE` | Hinweis (Rahmen in Info-Farbe) |
| `important` | `TEXT`, optional `TITLE` | Wichtig |
| `warning` | `TEXT`, optional `TITLE` | Achtung (Warnfarbe) |
| `tip` | `TEXT`, optional `TITLE` | Tipp (Erfolgsfarbe) |
| `ul`, `ol` | `ITEMS` (Liste von Texten, eine Ebene) | Liste |
| `image` | `REF` (UID eines Bildsatzes), `ALT`, optional `CAPTION`, `WIDTH` (25/50/75/100 %) | Bild |
| `code` | `TEXT` | Festbreitentext (Pfade, Werte) |
| `divider` | – | Trennlinie |

- **Kein HTML.** Der Renderer baut die Blöcke als React-Elemente; Eingaben werden nie als HTML eingesetzt. Dadurch gibt es keine Bereinigung von Markup und keine Skript-Einschleusung.
- **Auszeichnung im Text** (nur in `TEXT`, `TITLE`, `ITEMS`, `CAPTION`): `**fett**`, `*kursiv*`, `` `code` ``, `[Text](help:<Typ>/<UID>)` (interner Link) und `[Text](https://…)` (nur `https`, öffnet in neuem Fenster mit `noopener noreferrer`). Alles andere bleibt Text.
- **Grenzen** (Datei `backend/config/help_policy_v1.json`, einzige Quelle): höchstens 200 Blöcke je Text, 5000 Zeichen je `TEXT`, 50 Einträge je Liste, 200 Zeichen je Tooltip. Der Guard lehnt unbekannte Typen und Felder, fehlende oder doppelte `ID`s und zu lange Texte mit 400 ab.
- **Hinweisbezeichnungen** (die Standardüberschrift „Hinweis“, „Wichtig“, „Achtung“, „Tipp“) kommen aus `uiTexts` (Deutsch, Englisch).

### 4.4 `help_policy_v1.json`

Einzige Quelle für: Sprachen des Hilfesystems (`DE-DE`, `EN-US`; Italienisch bleibt in der I18N-Policy, wird aber hier nicht angeboten), Blocktypen, Grenzen, Bildgrenzen. In die I18N-Konfigurationen werden die vier Tabellen aufgenommen: Modus `MANUAL`, Entscheidung gesperrt, Pflichtumfang `hilfe` (Regel 1.17: Pflicht `DE-DE`, `EN-US` optional) und Freigabemodell (Regel 1.19, ohne `machine`).

## 5. Auflösung

### 5.1 Leseweg

1. Satz des Ziels im Mandanten (`msy_…`, gleiche UID) und im System (`sys_…`) laden (zwei Punktzugriffe, bei einem Frame gebündelt).
2. Sprache wählen: Sitzungssprache; fehlt sie oder ist sie nicht freigegeben, gilt `DE-DE` (der Renderer zeigt dann den Hinweis „nur auf Deutsch vorhanden“).
3. Fassung wählen: normale Benutzer sehen nur freigegebene Fassungen; Benutzer mit der Rolle sehen zusätzlich den `DRAFT` (mit Kennzeichen „Entwurf“).
4. Zusammensetzen: Der Mandantentext mit `MODE = replace` ersetzt den Systemtext; mit `append` folgt er nach dem Systemtext unter der Überschrift „Ergänzung des Mandanten“. Gibt es nur einen der beiden Texte, gilt dieser.

### 5.2 Fehlt der Text

Das „?“ bleibt sichtbar (Entscheidung 5). Ohne Text zeigt das Fenster „Noch keine Hilfe vorhanden“; wer die Rolle hat, sieht zusätzlich die Schaltfläche „Hilfe anlegen“.

### 5.3 Freigabe

- Speichern setzt den `DRAFT` mit `STATUS = review` (neue Texte aus der Erstbefüllung: `new`).
- „Freigeben“ ist für `sys_hilfe` bei Systemtexten und für `man_hilfe` bei Mandantentexten möglich; jeder Inhaber der Rolle darf freigeben, auch den eigenen Entwurf (Entscheidung 12). `APPROVED_BY` ist der freigebende Benutzer, `APPROVED_AT` die Serverzeit.
- Der Server setzt die Freigabefelder; ein Aufrufer kann sie nicht vorgeben.

## 6. Rollen und Rechte

| Rolle | Art | Vergabe | Recht |
|---|---|---|---|
| `sys_hilfe` | Systemrolle (`PERMISSIONS.ROLES`) | `superadmin` | `hilfe.system` = `w`: `sys_beschreibungen`, `sys_tooltipdaten` |
| `man_hilfe` | Mandantenrolle (`asy_rechte`) | `admin` und `superadmin` | `hilfe.mandant` = `w`: `msy_beschreibungen`, `msy_tooltipdaten` |

- `superadmin` hat beide Rechte. Bezeichnungen der Rollen und Rechte (Deutsch, Englisch) kommen in den Katalog (`seed_access_v1.py`, Regel 1.26).
- **Lesen** ist keine Tabellenberechtigung, sondern die Sichtbarkeit des Ziels (Abschnitt 8): Der Dienst liest mit den System- und Mandantenpools der Sitzung und prüft das Ziel selbst.
- Die Oberfläche zeigt „Bearbeiten“, „Hilfe anlegen“, „Freigeben“ nur mit der Rolle; durchgesetzt wird das im Gateway (Guard), nicht im Frontend.
- Wer nur `man_hilfe` hat, ändert nie Systemtexte; wer nur `sys_hilfe` hat, ändert keine Mandantentexte (außer er ist `superadmin`).

## 7. Bilder

Es wird kein zweiter Bildmechanismus gebaut; die Bausteine des Icon-Systems werden wiederverwendet:

- **Speicher:** Bildsätze (`RECORD_TYPE = image`) in `sys_beschreibungen` bzw. `msy_beschreibungen`, Gruppe `FILE` (`FORMAT`, `DATA`, `WIDTH`, `HEIGHT`) und `ROOT.HASH` (16 Hex-Zeichen SHA-256) wie bei `sys_icons`. Listen und Hilfeabfragen laden Bildsätze nie mit (Filter nach `RECORD_TYPE`).
- **Prüfung:** `icon_files` (SVG-Bereinigung, PNG-Prüfung mit Aufbau und CRC, Formaterkennung am Inhalt) wird mit anderen Grenzen wiederverwendet: SVG wie bei Icons (neu aufgebaut, nur erlaubte Elemente); **PNG höchstens 400 KB und 1600 × 1200 px** (Icons: 64 KB, 256 × 256). Weitere Grenze: höchstens 30 MB Bilder je Tabelle (Schutz vor Überfüllung). Die Grenzen stehen in `help_policy_v1.json`. JPEG ist nicht Teil von V1.
- **Hochladen:** Control `icon_upload` wird zu einem allgemeinen Datei-Control erweitert (Konfiguration `kinds`, `max_bytes`) oder, wenn das nicht passt, als `help_image_upload` abgeleitet; die Prüfung bleibt im Schreib-Guard (`help_service.guard_write`). Hochladen dürfen `sys_hilfe` (System) und `man_hilfe` (Mandant).
- **Auslieferung:** `GET /api/help/image/{uid}` nur für angemeldete Benutzer (Bilder können Oberflächen mit Daten zeigen), unveränderlich gecacht über den Hash (`?v=<hash>`), `X-Content-Type-Options: nosniff`, bei SVG die abgeschottete Content-Security-Policy wie bei Icons. Das Frontend lädt Bilder mit Token und zeigt sie als **Blob-URL** (wie bei den Mandanten-Icons beschlossen); Ersatzdarstellung ist der `ALT`-Text.
- Ein Bild eines Mandanten steht in `msy_beschreibungen` und ist nur im Mandanten sichtbar; die Auflösung prüft zuerst den Mandanten, dann das System.

## 8. Sichtbarkeit

Ein Hilfetext oder Tooltip wird nur geliefert, wenn der Benutzer das Ziel sehen darf (Entscheidung 6; Rollen mit `hilfe.*` sehen alle Ziele, um sie pflegen zu können):

| Ziel | Prüfung |
|---|---|
| `app` | Anwendung für den Benutzer verfügbar (`access_service`, Katalog ∧ Mandantenfreigabe ∧ Recht `app.<key>`) |
| `menu`, `menu_item` | Eintrag nach `filter_menu_group_by_rights` sichtbar |
| `dialog`, `view`, `frame` | Leserecht auf die Tabelle des Ziels (`ROOT.TABLE` bzw. `ROOT_TABLE`; Tabellenrecht `r`, Regel 1.26) |
| `control` | Leserecht auf `CONTROL.TABLE` |
| `chapter` | für alle sichtbar, außer das Kapitel hat `ROOT.APP` (dann wie `app`) |

Bei Verstößen antwortet die API wie bei nicht vorhandenen Sätzen (404), damit die Existenz nicht verraten wird. Im Modus `audit` wird nur protokolliert (Regel 1.26).

## 9. Backend-API

Router `backend/app/api/help.py` ohne SQL (Regel 1.1), Logik in `backend/app/core/help_service.py` (Lesen, Auflösen, Sichtbarkeit, Block-Validierung, Guard, Cache), Schreiben nur über `central_write_service`.

| Endpunkt | Zugriff | Inhalt |
|---|---|---|
| `GET /api/help/{type}/{uid}?language=` | angemeldet, Ziel sichtbar | aufgelöste Hilfe: `title`, `blocks`, `source` (`system`, `mandant`, `both`), `language`, `fallback`, `has_draft`, `can_edit` (`system`/`mandant`); `ETag` aus den Versionen |
| `GET /api/help/{type}/{uid}/edit` | Rolle | alle Fassungen beider Ebenen, alle Sprachen, `DRAFT` und Freigabefelder |
| `PUT /api/help/{scope}/{type}/{uid}` | Rolle des Geltungsbereichs | Entwurf speichern (`scope` = `system`/`mandant`, je Sprache `blocks`, `title`, bei Mandant `mode`) |
| `POST /api/help/{scope}/{type}/{uid}/approve` | Rolle des Geltungsbereichs | Sprache freigeben |
| `DELETE /api/help/mandant/{type}/{uid}` | `man_hilfe` | „Zurück auf Standard“: Mandantensatz entfernen (`gilt_bis`, Regel 1.23) |
| `GET /api/help/tooltips?targets=…&language=` | angemeldet | gebündelt Tooltips (nur zur Nachladung; normalerweise liefern Menü- und Frame-Antworten sie mit) |
| `PUT /api/help/tooltip/{scope}/{type}/{uid}` | Rolle | Tooltip beider Sprachen speichern (mit oder ohne Freigabe) |
| `POST /api/help/image`, `GET /api/help/image/{uid}` | Rolle / angemeldet | Abschnitt 7 |
| `GET /api/help/toc?language=` | angemeldet | Inhaltsverzeichnis der Anwendungshilfe (Abschnitt 11) |
| `GET /api/help/search?q=&language=` | angemeldet | Suche über freigegebene, für den Benutzer sichtbare Texte |
| `GET /api/help/coverage` | Rolle | Ziele ohne Text, mit Entwurf, ohne englischen Text (für die Erstbefüllung und Pflege) |

Der Gateway ruft für die vier Tabellen `help_service.guard_write` (Rolle des Geltungsbereichs, Block- und Längenprüfung, Eindeutigkeit der `ID`s, Freigabefelder und Version setzen, `DRAFT`-Logik) und `after_write` (Cache leeren) auf, `guard_delete` beim Entfernen, wie bei `icon_service` und `text_template_service`. Seeds ohne Session sind vertrauenswürdig, werden aber gleich geprüft.

## 10. Frontend

- **`PdvmHelpButton`** (das „?“): im Eingabefeld (ersetzt den heutigen Hilfetext, der nur den Tooltip zeigt) und in der Kopfzeile von Dialog, View, Frame und Anwendung. Die Ziel-Angabe (`type`, `uid`) liefern die vorhandenen Laufzeitantworten (Frame, Dialog, View, Menü) mit; es entsteht keine Extra-Abfrage je Feld. Der Button bleibt außerhalb der Tab-Reihenfolge (`tabIndex = -1`, wie jetzt).
- **`PdvmHelpModal`**: Anzeige (Titel, Blöcke) und, mit Rolle, Reiter „Bearbeiten“. Die Hilfe wird erst beim Öffnen geladen (TanStack Query, `staleTime` 5 Minuten, Schlüssel mit `type`, `uid`, Sprache).
- **`PdvmHelpRenderer`**: setzt Blöcke in React-Elemente um (kein `dangerouslySetInnerHTML`); die Auszeichnung im Text wird von einem kleinen eigenen Parser in Elemente übersetzt. Gemeinsames Layout in `help.css`: Überschriften in drei Stufen, Absatzvarianten, Hinweis, Wichtig, Achtung, Tipp als Rahmen aus den vorhandenen semantischen Variablen (`--color-info`, `--color-warning`, `--color-error`, `--color-success` mit `-bg`/`-border`/`-text`), Listen, Bilder mit Beschriftung, Code. Keine Farbliterale (Theme-Wächter).
- **`PdvmHelpEditor`** (eigener Blockeditor): Blockliste mit Einfügen (Typ wählen), Verschieben, Duplizieren, Löschen; Inline-Auszeichnung mit Schaltflächen (Fett, Kursiv, Code, Link); **Parallelansicht Deutsch | Englisch** (Blöcke gleicher `ID` stehen nebeneinander; „Struktur aus Deutsch übernehmen“ legt die englischen Blöcke mit gleichen Typen und `ID`s an); Vorschau; Schaltflächen „Entwurf speichern“, „Freigeben“, bei Mandant zusätzlich „Ersetzen/Ergänzen“ und „Zurück auf Standard“; Bilder hochladen und einfügen. Feste Texte in `uiTexts` (Deutsch, Englisch).
- **Tooltip-Control** (`tooltip_text`, neuer Control-Typ nach Regel 2.15 mit den vier Stellen: `PdvmInputType`/`normalizeInputType`, `normalizePicType`, `SIMPLE_FIELD_TYPES`): zwei Felder Deutsch | Englisch am Datensatz eines Menü-Eintrags (Menü-Editor) bzw. einer Aktion (Control-Pflege); schreibt wie das Passwort-Control **sofort** über `PUT /api/help/tooltip/...` und braucht die Rolle. Das Ziel gibt der Host über `tooltipTarget` (Menü-Editor: Eintrags-UID mit Menü-UID, Control-Pflege: UID des Aktions-Controls); ohne gespeicherten Satz zeigt das Control einen Hinweis.
- **Tooltips im Betrieb:** Menüeinträge (`MenuRenderer`, `title`) und Aktionsschaltflächen erhalten den aufgelösten Text aus dem Menü- bzw. Frame-Laufzeitpaket (Aktionen in Dialogen über `GET /api/help/tooltips`). Eingabefelder haben **keinen** Tooltip mehr; die Tooltip-Felder (`field.tooltip`, `help_text`) sind seit Phase 4 im Frontend entfernt. Damit auch Tastaturbenutzer die Hilfe erreichen, zeigt das Feld bei Fokus einen kurzen Hinweis „Hilfe: Taste F1“ (F1 öffnet das „?“ des fokussierten Feldes); das ersetzt den Tab-Stopp.
- Der Menü-Handler `show_help` (heute Platzhalter) öffnet die Anwendungshilfe (Abschnitt 11).

## 11. Anwendungshilfe (Basis → Hilfe)

- **Route** `/help` und `/help/:type/:uid` (Direktlink; das „?“ kann mit „In der Anwendungshilfe öffnen“ an die passende Stelle springen). Aufruf über den Menüpunkt Basis → Hilfe (Menüeintrag in den Daten, Befehl `show_help`).
- **Inhaltsverzeichnis** (`GET /api/help/toc`), nur mit sichtbaren Zielen, gebaut aus den Daten:
  1. **Allgemein** – freie Kapitel (`chapter`), sortiert nach `SORT`, verschachtelt über `PARENT`.
  2. **Anwendungen** – je verfügbarer Anwendung deren Hilfe, darunter die Menüs und ihre Einträge (Dialoge und Views mit ihrer Hilfe).
  3. **Felder einer Maske** – Beim Dialog erscheint am Ende automatisch der Abschnitt „Felder dieser Maske“ mit der Hilfe jedes Feldes in der Reihenfolge des Frames (Überschrift = Bezeichnung des Controls, danach seine Blöcke); es müssen keine Feldtexte doppelt gepflegt werden.
- **Suche** über die freigegebenen, sichtbaren Texte der Sprache (serverseitiger Index je Sprache und Geltungsbereich, im Speicher, beim Schreiben ungültig). Für Rolleninhaber optional „Entwürfe einbeziehen“.
- **Druck:** eigene Druckansicht (`@media print`) für ein Kapitel oder eine Anwendung; Export als PDF ist Phase 7 (optional).
- Pflege der Kapitel direkt in der Anwendungshilfe („Neues Kapitel“, „Kapitel verschieben“; Rolle `sys_hilfe` bzw. `man_hilfe`), siehe Phase 6 (Abweichung: kein eigener Dialog mit Menüeintrag).

## 12. Erstbefüllung

Werkzeug `backend/tools/seed_help_drafts_v1.py` (Dry-Run Standard, Backup und Snapshot Pflicht, idempotent: vorhandene Texte bleiben):

- erzeugt für jedes Ziel einen **Entwurf** (`DRAFT`, `STATUS = new`, `UPDATED_BY = system`), nie eine Freigabe;
- **Controls:** Bezeichnung, Typ in Alltagssprache („Auswahlfeld“, „Ja/Nein“, „Datum und Uhrzeit“, …), Pflicht-, Schreibschutz- und Unveränderlichkeits-Hinweise aus den Control-Eigenschaften, Auswahlwerte bei Dropdowns, Schaltflächen bei Aktionen (`CONFIGS.action`);
- **Dialoge, Views, Frames:** Zweck aus Titel und Tabelle, Reiter, Spalten, Aktionen;
- **Anwendungen und Menüs:** Aufbau aus Menüstruktur und Katalog;
- **Englisch** nur dort, wo Bezeichnungen in Englisch vorliegen (Kataloge); sonst leer, der Editor zeigt „Struktur aus Deutsch übernehmen“;
- die wenigen vorhandenen Tooltips/Hilfetexte (`CONTROL.TOOLTIP`, `configs.tooltips`, der Testsatz `help: SYS_TEST`) werden als Entwurf übernommen.

Die Texte sind Vorschläge. Der Betreiber prüft Dialog für Dialog (Liste „Entwürfe zur Prüfung“ über `GET /api/help/coverage`) und gibt frei. **Der Aufwand liegt in der Prüfung**: ungefähr 45 Frames, 28 Dialoge, 23 Views, 9 Anwendungen, 14 Menüs und 330 Controls.

## 13. Performance und Synchronisation

- **Tooltips** reisen mit den Menü- und Frame-Antworten (ein gebündelter Zugriff je Antwort in `sys_` und `msy_`); keine Abfrage je Schaltfläche.
- **Hilfetexte** werden beim Öffnen geladen (ein Satz je Ebene); der Antwort-`ETag` spart die Übertragung bei unveränderten Texten.
- **Cache** je Prozess mit Epoche (Muster `access_service.invalidate_access`): `after_write` der vier Tabellen erhöht die Epoche, alle Sitzungen und Indizes laden neu; mehrere Backend-Instanzen gleichen sich über die TTL (60 s) an.
- **Inhaltsverzeichnis und Suchindex** liegen im Speicher je Sprache, Geltungsbereich und sichtbarer Anwendungsmenge; Aufbau beim ersten Zugriff.
- Bildsätze werden nie in Listenabfragen geladen; Auslieferung über Hash mit langem Cache.
- Bei etwa 450 Zielen je Tabelle (mit Bildern wenige weitere Sätze) ist die Datenmenge klein; die Messung folgt in Phase 1 (Ziel: Auflösung einer Hilfe unter 20 ms warm).

## 14. Sicherheit

- Keine HTML-Einbettung: Blöcke werden als Elemente gerendert, Links nur `help:` und `https:`.
- Schreiben nur über den Gateway mit Rollenprüfung im Guard; Freigabefelder setzt der Server; Eingaben werden validiert (Typen, Längen, `ID`s, Bildformate).
- Bilder: Inhaltsprüfung wie bei Icons, Auslieferung nur angemeldet, `nosniff`, bei SVG CSP und Sandbox.
- Hilfe zu nicht sichtbaren Zielen und Entwürfe sind für normale Benutzer nicht abrufbar (404).
- Mandantentexte sind nur im Mandanten sichtbar und ändern nie Systemtexte.

## 15. Architekturkonformität

- **Neue Regel 1.27** „Hilfe und Tooltips“ in `ARCHITECTURE_RULES.md` (Texte nur in `sys_`/`msy_beschreibungen` und `…_tooltipdaten`, Blockmodell, Rollen, Gateway-Schreibweg, Sichtbarkeit); Testtabelle um `test_help_*.py` ergänzen.
- Regel 1.1 (Router ohne SQL, Schreiben über Gateway), 1.7a/1.12 (System- und Mandantentabellen mit Basissätzen), 1.16 bis 1.19 (Sprachen, Pflichtumfang, Modus, Freigabe), 1.20 (Mandanten-DB-Update für die neuen Tabellen), 1.23 (`gilt_bis`), 1.26 (Rollen, Rechte, Sichtbarkeit), 2.15/2.16 (Control-Typen, Auswahlen aus Daten) werden eingehalten.
- Die vier Stellen für `msy_`-Tabellen wie bei `msy_textvorlagen`: Gateway-Guard, Tabellenzuordnung in `pdvm_datenbank`, Wartung/Provisionierung (`mandant_db_maintenance`, `mandant_db_provisioning_service`), Aktualisierung bestehender Mandanten.
- Abweichung von `PDVM_TABELLENTYPEN_UND_I18N_STRUKTUR_SPEC_V1.md` (Typ `infos_text` mit `TEXTS.<text_key>.values.<Sprache>`): Die Hilfetexte nutzen Sprachgruppen je Satz wie `sys_icons` und `sys_textvorlagen`, weil sie strukturierte Blöcke statt einzelner Zeichenketten sind und die Freigabe je Sprache gilt. Die I18N-Prüfwerkzeuge (`phaseC_*`) werden dafür angepasst.
- Bereinigung beim Umstieg: `EN-EN` → `EN-US` in `sys_tooltipdaten` (umgesetzt, `migrate_help_tables_v1.py`; der Resolver liest Altsätze mit `EN-EN` weiter). Der Testsatz `help: SYS_TEST` in `sys_beschreibungen` (altes Textmodell mit dem Schlüssel `"VALUES:"`) blieb **bis Phase 5** bestehen, weil das Control `SYS_TABLE` ihn über `CONFIGS.help` referenzierte; mit der Erstbefüllung entfiel die Referenz, der Satz ist beendet (`gilt_bis`, 2026-12-09).

## 16. Umsetzungsplan

Jede Phase endet mit Tests, Doku und (bei Datenänderungen) Backup, Dry-Run, `--apply --confirm-backup`.

### Phase 0: Grundlagen (umgesetzt 2026-12-06)
- Spezifikation freigegeben; Regel 1.27 in `ARCHITECTURE_RULES.md`.
- `help_policy_v1.json` mit Loader `help_policy.py` (Konsistenzprüfung gegen die I18N-Policy); Einträge der vier Tabellen in den I18N-Konfigurationen (Modus `MANUAL`, `decision_locked`; `sys_beschreibungen` von `MACHINE_ASSISTED` auf `MANUAL`).
- Rollen `sys_hilfe`, `man_hilfe` und Rechte `hilfe.system`, `hilfe.mandant` im Katalog (`seed_access_v1.py`, Bezeichnungen Deutsch/Englisch); `sys_beschreibungen` und `sys_tooltipdaten` sind aus dem Recht `system.tabellen` herausgenommen (jede Tabelle hängt an genau einem Recht).
- Tabellen `msy_beschreibungen`, `msy_tooltipdaten` samt Basissätzen 000/555/666: `STANDARD_MANDANT_TABLES` (Wartung/neue Mandanten), `mandant_help_tables_update_v1.py` (bestehende Mandanten; angewandt auf `pdvm_standard`, `mandant`, `zentral_test_1`); `sys_tooltipdaten` in `PDVM_SYSTEM_TABLES`.
- Datenbereinigung `EN-EN` → `EN-US` (`migrate_help_tables_v1.py`, auch in den Basissätzen von `sys_tooltipdaten`).
- **Abnahme:** Tabellen in allen Mandanten-DBs vorhanden, Rollen im Katalog, `test_help_phase0.py` und die übrigen Tests grün.

### Phase 1: Backend-Kern (umgesetzt 2026-12-06)
- `help_blocks` (Block- und Linkprüfung), `help_records` (UID-Schema, Schreibregeln, Zusammensetzen), `help_visibility` (Ziele und Sichtbarkeit), `help_service` (Cache, Auflösen, Pflegen, Gateway-Guards) und Router `api/help.py`.
- Gateway-Anbindung: `central_write_service` ruft `guard_write`/`guard_delete` für die vier Tabellen; `PdvmDatabase` leert den Cache nach jedem Schreibzugriff.
- Freigabe: Ein Satz je Ziel mit freigegebener Fassung und `DRAFT` je Sprache; die Freigabe ist die einzige Möglichkeit, die freigegebene Fassung zu ändern, die Freigabefelder setzt der Server. **Abweichung von Abschnitt 4.2:** Tooltip-Sätze nutzen dieselbe Entwurfsmechanik; „Speichern und freigeben“ ist ein Aufruf (`approve: true`), der zwei Schreibzugriffe ausführt.
- API-Stand: Lesen, Pflegedaten, Entwurf speichern, Freigeben, Zurücksetzen, Tooltips (Speichern und gebündelt lesen). Noch nicht: Bilder (Phase 3), Inhaltsverzeichnis, Suche (Phase 6) und `coverage` (Phase 5).
- Sichtbarkeit von Menüeinträgen: `roles`, `open_app_menu` und im Modus `enforce` `right` des Eintrags (ohne Prüfung der übergeordneten Zweige; die Menü-Endpunkte liefern ohnehin nur sichtbare Einträge).
- **Messung** (Entwicklungsdatenbank, System- und Mandanten-DB lokal): Auflösung kalt etwa 2 ms, warm unter 0,5 ms (Ziel 20 ms warm).
- **Abnahme:** `test_help_phase1.py` (Auflösung, Rollen, Sichtbarkeit, Freigabe, Validierung, Cache, API) grün; Ablauf Entwurf → Freigabe → Mandanten-Ergänzung → Zurücksetzen gegen die echten Datenbanken geprüft.

### Phase 2: Anzeige (umgesetzt 2026-12-06)
- `components/help/`: `helpInline` (Inline-Auszeichnung ohne HTML, Links nur `https://` und `help:<Typ>/<UID>`), `PdvmHelpRenderer` + `help.css` (nur Theme-Variablen; Bilder noch Platzhalter mit Alternativtext bis Phase 3), `PdvmHelpModal` (TanStack-Query-Abruf `GET /api/help/{Typ}/{UID}`, Zustände laden/Fehler/„Noch keine Hilfe vorhanden“, Hinweis bei Rückfall auf Deutsch, Entwurfskennzeichen, interne Links mit „Zurück“, Esc) und `PdvmHelpButton`.
- `PdvmInputControl`: Prop `helpTarget`; „?“ und **F1** im fokussierten Feld öffnen die Hilfe, die aktuelle Validierungsmeldung erscheint oberhalb; mit Ziel entfällt der Tooltip am Feld; ohne Ziel bleibt das bisherige Hilfefenster (Login-Frames ohne Sitzung: `PdvmFrameForm dbHelp={false}`). Der „?“-Knopf ist unabhängig von `readOnly`/`disabled` bedienbar; auch das Info-Fenster eines Dialogs (`PdvmDialogInfoModal`, alle Felder schreibgeschützt) übergibt das Control-Ziel (`controlHelpTarget`).
- Ziele: Control je Feld in Frame-Formularen und Dialog-Feldern (aufgelöste Control-UID), Dialog und Frame (aktiver Reiter) im Dialogkopf, View im View-Kopf, Anwendung im Anwendungskopf (`GET /api/access/me` liefert `app_uids`).
- **Hierarchie in der Oberfläche (Nachtrag 2026-12-07):** „?“ je Ebene an festen Orten: Anwendung (Anwendungskopf) → Dialog (Dialogkopf) → **Dialog-Reiter** (rechtes Ende der Dialog-Reiterleiste; Ziel `view` bzw. `frame` des aktiven Reiters, ohne Modul-GUID kein Knopf) → **Frame-Reiter** (rechtes Ende der Reiterleiste im Frame, Ziel `frame_tab`; nur wenn der Frame mehr als einen Reiter hat) → Feld. Der „?“-Knopf im View-Kopf erscheint nur noch bei allein stehender View, nicht eingebettet im Dialog; der Frame-Knopf neben dem Dialogknopf entfällt.
- Menüs und Aktionen (Tooltips) folgen in Phase 4; der Dialog-Kopf-Knopf für Frames erscheint nur im Reiter mit Frame-Modul.
- **Abnahme:** `tsc --noEmit` und Theme-Wächter grün; Sichtprüfung im Browser (Hell/Dunkel, Tastatur) durch den Betreiber.

### Phase 3: Pflege (umgesetzt 2026-12-07)
- **Editor:** `PdvmHelpEditor` (Modal-Reiter „Bearbeiten“, nur mit Rolle; im leeren Ziel „Hilfe anlegen“). Parallelansicht Deutsch | Englisch: Blöcke gleicher `ID` stehen in einer Zeile, Typ/Absatzart/Bild/Breite gelten für die Zeile, Texte je Sprache (`helpEditorModel.ts`). Einfügen, Verschieben, Duplizieren, Löschen, Typwechsel, Inline-Schaltflächen (Fett, Kursiv, Code, Link), „Struktur aus Deutsch übernehmen“, Vorschau je Sprache. Leere Übersetzungen werden nicht als Blöcke gespeichert; gesendet werden nur Sprachen mit Änderung.
- **Entwurf/Freigabe:** „Entwurf speichern“ und „Freigeben“ (speichert bei Änderungen zuerst, gibt dann alle Sprachen mit Entwurf frei); Statuszeile je Sprache (freigegeben `vX`, Entwurf). Im Editor schließt Esc das Fenster nicht (Schutz vor Datenverlust).
- **Mandant:** Geltungsbereich-Auswahl (bei beiden Rollen), „ersetzt“ oder „ergänzt“ den Systemtext, „Systemtext als Vorlage übernehmen“, „Zurück auf Standard“.
- **Bilder:** `help_images.py` (Prüfung mit `icon_files` und den Grenzen der Hilfe: PNG ≤ 400 KB und 1600 × 1200 px, SVG ≤ 64 KB, ≤ 30 MB je Tabelle), Bildsätze `RECORD_TYPE = image` mit inhaltsadressierter UID `uuid5(NS_HILFE, "image:<HASH>")` (gleiches Bild = gleiche UID, unveränderlich; der Guard bindet UID und Inhalt). `POST /api/help/image` (Rolle des Geltungsbereichs), `GET /api/help/image/{uid}` (angemeldet; erst Mandant, dann System; `Cache-Control: private, immutable`, `nosniff`, bei SVG abgeschottete CSP); das Frontend lädt mit Token und zeigt die **Blob-URL** (`HelpImage`, Ersatz: Alternativtext). Das Löschen nicht mehr benutzter Bilder ist nicht Teil von V1 (Phase 7).
- `icon_files.inspect_png` nimmt optionale Grenzen entgegen (Icons unverändert 64 KB / 256 × 256).
- **Abnahme:** `test_help_phase3.py` (Bildprüfung, UID-Bindung, Upload und Auslieferung, Rollen, Speichergrenze); Ablauf gegen die echten Datenbanken geprüft (Bild hochladen, Reiter-Hilfe mit Bild anlegen und freigeben, Mandanten-Ergänzung mit eigenem Bild, Zurücksetzen; Testsätze danach gelöscht). Sichtprüfung des Editors im Browser durch den Betreiber.

### Phase 4: Tooltips (umgesetzt 2026-12-09)
- **Struktur und Migration:** `sys_tooltipdaten` trägt je Ziel einen Satz nach Abschnitt 4.2 (Phase 1). `tools/migrate_tooltips_phase4_v1.py` (Dry-Run Standard, idempotent, `--snapshot`) überführt die 72 `tooltip`-Texte der Menüeinträge (`menu_item`, `CONTEXT_UID` = Menü-UID, `DE-DE` freigegeben von `migration`) und die 3 `CONTROL.TOOLTIP` der Aktions-Controls (`action`) und entfernt danach das Feld `tooltip` an allen Menüeinträgen bzw. `CONTROL.TOOLTIP` an Aktions-Controls. Englische Texte entstehen mit der Pflege (Menü-Editor, Control-Pflege) oder der Erstbefüllung. Die Feld-Tooltips der Eingabefelder (Satz `frame_tooltips_405fa88b`, `CONFIGS.tooltips`) werden **nicht** mehr gelesen; ihre Texte übernimmt Phase 5 als Hilfeentwurf der Controls.
- **Auslieferung:** `GET /api/menu/start` und `/app/{name}` (Parameter `language`) setzen `tooltip` jedes Eintrags (`menu.attach_tooltips`: ein gebündelter Zugriff je Tabelle, ohne zweite Sichtbarkeitsprüfung, da die Antwort bereits nach Rollen, Rechten und Anwendungen gefiltert ist; Klone von Template-Einträgen tragen den Tooltip ihrer Vorlage über `tooltip_ref`; ein Fehler lässt das Menü unberührt). `GET /api/frames/{uid}/runtime` setzt `tooltip` nur an Aktionsfeldern (mit Sitzung; das Paket bleibt mandantenunabhängig gecacht, die Texte kommen erst in der Antwort hinzu). Aktionen in Dialogen laden ihren Tooltip gebündelt über `GET /api/help/tooltips` (`useTooltips`, TanStack Query, 5 Minuten). Die Sichtbarkeit von Menüeinträgen sucht den Eintrag in allen Gruppen des Menüsatzes (`GRUND`, `VERTIKAL`, `TEMPLATE`; Korrektur zu Phase 1).
- **Eingabefelder ohne Tooltip:** `field.tooltip` und `help_text` entfallen im Frontend (`PdvmInputControl` ohne `title` am Feld, Dialog-, Frame- und Info-Fenster ohne Tooltip; Element-Felder ohne Hilfetext aus dem Datensatz), das Backend liefert sie nicht mehr (`frame_runtime_service`, `without_field_tooltips` für Dialog-Frames, die alte Auflösung `_resolve_tooltip_text_from_ref` ist entfernt). Bei Fokus zeigt das Feld „Hilfe: Taste F1“.
- **Pflege:** Control-Typ `tooltip_text` (`PdvmTooltipInput`, Deutsch | Englisch nebeneinander, 200 Zeichen, bei beiden Rollen mit Geltungsbereich, „Zurück auf Standard“ für den Mandanten; speichert und gibt in einem Schritt frei). Im Menü-Editor ersetzt er das Textfeld `tooltip`, im Control-Editor erscheint er am Satz eines Controls vom Typ `action`. Wer die Rolle nicht hat, sieht statt der Felder den Hinweis auf die Rolle. Ein Text lässt sich nicht leeren, nur im Mandanten per „Zurück auf Standard“ entfernen.
- **Bekannt:** Seeds (`seed_access_dialogs_v1`, `seed_frame_actions_v1`, `seed_mandant_dialog_v1`) schreiben weiterhin `tooltip`/`CONTROL.TOOLTIP`; diese Werte werden ignoriert und gehören bei Gelegenheit auf Tooltipsätze umgestellt.
- **Abnahme:** `test_help_phase4.py` (Menüantworten, Vorlagen-Klone, Mandant ersetzt, Fehlertoleranz, Aktionsfelder, Migration); Auflösung gegen die echten Daten geprüft (61 von 62 Einträgen des Menüs „Admin-Administration“ mit Tooltip); `tsc --noEmit` grün. Sichtprüfung im Browser durch den Betreiber (Menü Deutsch/Englisch, Menü-Editor, Aktion im Control-Editor).

### Phase 5: Erstbefüllung und Prüfung (umgesetzt 2026-12-09)
- **Entwürfe:** `help_drafts.py` (reine Bausteine je Zieltyp) und `help_catalog.py` (liest Controls, Frames, Views, Dialoge, Anwendungen, Menüs und Dropdowns der System-DB, ohne Basissätze und Vorlagen) erzeugen je Ziel einen deutschen Vorschlag: Control (Typ in Alltagssprache, Schreibschutz, Unveränderlichkeit, Großschreibung, Zeitabhängigkeit, Auswahlwerte aus `sys_dropdowndaten`, Rückfrage und Parameter bei Aktionen, Speicherort), Frame und Frame-Reiter (Felder je Reiter mit Links auf die Control-Hilfe, Aktionen), View (sichtbare Spalten), Dialog (Reiter mit Links auf View bzw. Frame), Menü (Aufbau) und Anwendung (Verweis auf das Menü; **Englisch nur hier**, wo `EN-US.LABEL` vorliegt). Alle Entwürfe laufen vor dem Speichern durch die Blockprüfung.
- **Werkzeug:** `tools/seed_help_drafts_v1.py` (Dry-Run Standard; `--apply` verlangt `--confirm-backup` und `--snapshot`; idempotent): schreibt `DRAFT` mit `STATUS = new`, `UPDATED_BY = system` über den Gateway, nie eine Freigabe. Sprachen mit Text oder Entwurf bleiben unverändert (der freigegebene Text „Benutzer bearbeiten“ blieb erhalten). Angewandt: 432 Sätze (6 Anwendungen, 11 Menüs, 24 Dialoge, 20 Views, 42 Frames, 329 Controls); Frame-Reiter entstehen nur für Frames mit mehreren Reitern (heute keiner).
- **Testsatz:** Die Referenz `CONFIGS.help` im Control `SYS_TABLE` ist entfallen, `help: SYS_TEST` ist über `migrate_help_tables_v1.py` beendet (`gilt_bis`). Die alten Feld-Tooltips (`frame_tooltips_405fa88b`) gehören zu Inline-Feldern ohne Control im Frame „Menüdaten Edit“ und lassen sich keinem Hilfeziel zuordnen; sie werden nicht übernommen.
- **Bericht:** `GET /api/help/coverage?type=&state=` (Rolle `sys_hilfe` oder `man_hilfe`): Summen je Zieltyp (`total`, `approved`, `draft`, `missing`, `en_missing`) und die Ziele mit Stand je Sprache. `missing` = kein deutscher Text, `draft` = ein Entwurf wartet auf Prüfung, `approved` = freigegeben ohne offenen Entwurf. Grundlage ist der Systemtext; `has_mandant` zeigt einen Mandantentext an.
- **Liste „Entwürfe zur Prüfung“:** Seite `/help/review` (`HelpReviewPage`): Summentabelle, Filter nach Art und Stand (Standard: Entwürfe), Klick auf „Öffnen“ zeigt das Hilfefenster des Ziels mit „Bearbeiten“ und „Freigeben“. Ein Menüeintrag dafür ist nicht nötig; Basis → Hilfe öffnet die Anwendungshilfe (Phase 6).
- **Abnahme:** Alle 433 Ziele haben mindestens einen deutschen Entwurf bzw. Text (`missing` = 0, geprüft gegen die echten Daten); `test_help_phase5.py` (Bausteine, Katalog, Idempotenz des Werkzeugs, Bericht); `tsc --noEmit` grün. Der Betreiber prüft Dialog für Dialog und gibt frei (Aufwand liegt in der Prüfung).

### Phase 6: Anwendungshilfe (umgesetzt 2026-12-09)
- **Backend** (`help_toc.py`, Router ohne SQL): `GET /api/help/toc?language=&drafts=` (Kapitel und je verfügbarer Anwendung deren Menü; nur Einträge mit Hilfe, Rolle/Recht/Anwendung des Eintrags und Sichtbarkeit des Ziels werden geprüft, Template-Platzhalter werden durch die Vorlage ersetzt; Antwort enthält `can_edit`), `GET /api/help/search?q=&language=&drafts=` (alle Wörter müssen vorkommen, Titeltreffer zählen mehr, höchstens 30 sichtbare Treffer mit Ausschnitt; Index je Mandant, Sprache und Entwurfsmodus 60 s im Speicher und bei jedem Schreibzugriff verworfen: `invalidate_help_cache`), `GET /api/help/fields/{dialog|frame}/{uid}` (Hilfe der Felder in Frame-Reihenfolge, ohne Aktionen und Hinweise, nur Felder mit sichtbarer Hilfe). Entwürfe fließen nur auf Wunsch und nur mit der Rolle ein. Menüeinträge erscheinen im Verzeichnis mit ihrer **Bezeichnung** (viele Dialoge haben gleich lautende Hilfetitel).
- **Frontend:** `HelpPage` unter `/help` und `/help/:type/:uid` (Inhaltsverzeichnis mit Aufklappen bis zum aktuellen Thema, Suche mit Ausschnitten, Hilfe mit internen Links, am Ende „Felder dieser Maske“); Menübefehl `show_help` (Basis → Hilfe) öffnet `/help`; im Hilfefenster führt „In der Anwendungshilfe öffnen“ zum Thema. **Druck:** „Drucken“ bzw. „Mit Unterthemen drucken“ rendert die Texte in einen eigenen Druckbereich (`@media print`, alles andere ausgeblendet, je Thema eine Seite).
- **Kapitelpflege (Abweichung von Abschnitt 11):** Statt eines Dialogs mit Frame und View legen Rolleninhaber Kapitel direkt in der Anwendungshilfe an („Neues Kapitel“: Titel, Geltungsbereich, übergeordnetes Kapitel, Reihenfolge, optional Anwendung) und verschieben sie („Kapitel verschieben“, wirkt sofort); den Inhalt schreiben sie im Blockeditor des Hilfefensters. Das nutzt den vorhandenen Weg (`PUT /api/help/{scope}/chapter/{uid}` mit `root`) und braucht keinen eigenen Menüeintrag.
- **Abnahme:** `test_help_phase6.py` (Verzeichnis: Kapitel verschachtelt, Anwendungen und Rollen, Entwürfe, Sprache; Felder in Frame-Reihenfolge; Suche mit Rangfolge, beiden Sprachen, Entwürfen, Sichtbarkeit; Index-Neuaufbau; API-Routen und Kapitel anlegen/verschieben); gegen die echten Daten geprüft (Verzeichnis 0,09 s, Suche kalt 25 ms, warm unter 1 ms; 36 Felder im Dialog „Mandanten bearbeiten“); `tsc --noEmit` grün. Sichtprüfung im Browser durch den Betreiber (Menü Basis → Hilfe, Suche, Druck).
- **Hinweis zur Erstbefüllung:** `seed_help_drafts_v1.py --refresh` ersetzt unveränderte Werkzeug-Entwürfe durch den aktuellen Vorschlag (bearbeitete Entwürfe und Freigaben bleiben); damit wurde der Satzbau der Control-Entwürfe („Feldtyp: …“) korrigiert.

### Phase 7: Optional
- PDF-/HTML-Export, „Verwendet in“, Tabellenblock, Hilfe je Frame-Feld (Override des Control-Textes), Italienisch.

## 17. Annahmen und offene Punkte

Annahmen (bitte bestätigen oder korrigieren):

1. **Freigabe im Mandanten:** `man_hilfe` gibt Mandantentexte frei (gleiche Regel wie `sys_hilfe` im System).
2. **Normale Benutzer sehen nur freigegebene Texte**; Entwürfe sehen nur Rolleninhaber, mit Kennzeichnung. Bis zur Freigabe zeigt das „?“ also „Noch keine Hilfe vorhanden“.
3. **Hilfe je Control, nicht je Frame:** Ein Feld hat in jeder Maske denselben Hilfetext. Ein maskenspezifischer Text folgt nur bei Bedarf (Phase 7).
4. **Bilder:** nur PNG und SVG (wie Icons), PNG bis 400 KB und 1600 × 1200 px; JPEG später.
5. **Tooltips:** nur für `menu_item` und `action`; feste Schaltflächen des Renderers bleiben in `uiTexts`.
6. **Taste F1** öffnet die Hilfe des fokussierten Feldes (Ersatz für den Tab-Stopp am „?“).
7. **Mandantentext `append`** erscheint hinter dem Systemtext unter der Überschrift „Ergänzung des Mandanten“.
8. **Erstbefüllung Englisch** nur, wo Bezeichnungen vorliegen; den Rest übersetzt der Betreiber im Editor.
9. **Kein Italienisch:** Die I18N-Policy führt `IT-IT` weiter, das Hilfesystem bietet es nicht an (`help_policy_v1.json`).

Offene Punkte für spätere Entscheidung:

- Soll es in der Anwendungshilfe auch Hilfe zu **Rechten und Rollen** (aus den Katalogen) geben?
- Dürfen Mandanten **eigene Kapitel** anlegen (`msy_beschreibungen`, `RECORD_TYPE = chapter`)? Vorgesehen ja, aber ohne Einfluss auf die Systemkapitel.
- **Tabellen** als Blocktyp (Phase 7) und **Versionsverlauf** der Hilfetexte (die Änderungshistorie der Tabelle reicht zunächst).
