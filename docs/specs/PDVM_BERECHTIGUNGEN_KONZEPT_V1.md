# PDVM Berechtigungskonzept – Umsetzungskonzept V1

Status: **Konzept zur Freigabe** (2026-12-03), nichts umgesetzt. Es ersetzt den Entwurf `PDVM_BERECHTIGUNGEN_ENTWURF_V1.md` (Befunde und Abwägung dort bleiben gültig). Nach Freigabe: Regel 1.26 in `ARCHITECTURE_RULES.md` und Umsetzung phasenweise wie beim Icon-System (`PDVM_ICONS_SPEC_V1.md`).

## 1. Festlegungen

| Nr. | Entscheidung | Folge im Konzept |
|---|---|---|
| E1 | `admin` gilt immer für den **angemeldeten Mandanten** und kann weitere `admin` zum Mandanten ernennen. | Mandantenrollen liegen je Benutzer und Mandant (`asy_rechte`), nicht mehr im Benutzersatz. |
| E2 | **Rechteschlüssel** mit zwei Stufen: „nur lesen“ (`r`) und „Zugriff“ (`w` = ändern, anlegen, löschen). | Katalog `sys_rechte`; Menüpunkte, Tabellen und Aktionen verweisen auf Schlüssel. |
| E3 | **Tabelle ohne Eintrag ist gesperrt.** | Zugriff auf Fachtabellen nur über einen Rechteschlüssel, der die Tabelle benennt. |
| E4 | Datenzugriff ist **historisch**: Person bis 31.03. in Abteilung A, ab 01.04. in C; wer A lesen darf, sieht sie nur zu Stichtagen < 01.04. Mehrere Abteilungen und weitere Ordnungsbegriffe, getrennt nach lesen/schreiben. | **Zugriffsprofile** (per UID zugeordnet) mit Datenbereichen; zeitabhängiger Index `msy_zugriff` (Abschnitt 5). |
| E5 | Startmenü kann **je Mandant** abweichen; `MEINEAPPS` entfällt ersatzlos. | `asy_mandanten.CONFIG.START_MENU`; Anwendungen und deren Menüs kommen aus dem Katalog. |
| E6 | Versetzung (Dimensionswert ändern) nur mit eigenem Recht `<schlüssel>.versetzen`. | Teil des Schreib-Guards. |
| E7 | Satz ohne Wert in einer Dimension zum Stichtag: nur für Benutzer sichtbar, die in dieser Dimension **nicht eingeschränkt** sind. | Folgt aus der Abfrage (kein Indexeintrag, kein Treffer). |
| E8 | Abhängige Tabellen (Finanzdaten einer Person) **erben** den Datenbereich der Person, zeitabhängig. | Indexzeilen der Kinder werden beim Speichern der Person abgeleitet. |
| E9 | Admin legt neue Benutzer an und kann bestehende per E-Mail zum eigenen Mandanten hinzufügen. | Dienst `mandant_member_service`; Guard (Abschnitt 6). |
| E10 | `sec_id` bleibt in Version 1 **reserviert und ungenutzt**. | Keine Änderung an der Spalte. |
| E11 | Annahmen ohne Widerspruch: Rechteänderungen wirken nach höchstens 60 s; `superadmin` wird nirgends eingeschränkt (auch nicht durch Mandantensperre einer Anwendung). | Abschnitt 4. |

## 2. Begriffe

| Begriff | Bedeutung |
|---|---|
| **Rolle** | Kennzeichen einer Person oder Funktion, **nicht** der Detailzugriff: `superadmin`, `develop`, `overlay`, `vorlagen`, `delmand` (Systemrollen, global) und `admin` (Mandantenrolle). Eine Rolle kann implizite Rechte tragen (`develop` → `system.*`). |
| **Recht** | Schlüssel `<bereich>.<funktion>` mit Stufe `r` oder `w`. Anwendungen sind Rechte (`app.personalwesen`), Tabellen hängen an Rechten, Menüpunkte verweisen auf Rechte. |
| **Dimension** | Ordnungsbegriff einer Tabelle, z. B. `ABTEILUNG` (Quellfeld `ORGDATEN.ABTEILUNG`). Werte sind zeitabhängig. |
| **Datenbereich** | Einschränkung einer Berechtigung auf Werte von Dimensionen: `ABTEILUNG ∈ {A, B}` und `STANDORT ∈ {Ulm}`. |
| **Zugriffsprofil** | Benanntes Bündel aus Berechtigungen (Recht + Stufe + optional Datenbereich). Wird je Benutzer und Mandant per UID zugeordnet. |

Auswertung: Ein Benutzer hat die **Vereinigung** aller Berechtigungen seiner Profile und der Rollenrechte. Innerhalb einer Berechtigung gilt für Dimensionen **UND**, innerhalb einer Dimension **ODER** (`Abteilung ∈ {A,B} UND Standort ∈ {Ulm}`). Mehrere Berechtigungen wirken als **ODER**. Es gibt keine Verbote (nur Freigaben); „gesperrt“ ist der Normalzustand.

## 3. Datenmodell

Alle Tabellen folgen dem Standardschema und den Basissätzen 000/555/666 (Regeln 1.12/1.13), Controls nach 1.10, Texte DE/EN nach 1.16–1.19. Ausnahme: `msy_zugriff` (Abschnitt 5.1).

| Tabelle (DB) | Zweck | Wesentliche Felder |
|---|---|---|
| `sys_rechte` (pdvm_system) | Rechtekatalog | `ROOT.KEY`, `ROOT.KIND` (`app`/`funktion`/`daten`), `ROOT.TABLES` (Tabellen, die an dem Recht hängen), `ROOT.ACTIVE`, `DE-DE`/`EN-US` Bezeichnung |
| `sys_rollen` (pdvm_system) | Rollenkatalog | `ROOT.KEY`, `ROOT.SCOPE` (`system`/`mandant`), `ROOT.DELEGABLE_BY` (Rollen, die sie vergeben dürfen), `ROOT.RIGHTS` (implizite Rechte mit Stufe), Bezeichnung DE/EN |
| `sys_dimensionen` (pdvm_system) | Ordnungsbegriffe | `ROOT.KEY`, `TABLES`: je Tabelle `PATH` (Quellfeld) und optional `INHERIT` (`FROM_TABLE`, `VIA_PATH`), `ROOT.VALUES_SOURCE` (Dropdown-Quelle für Werte und Bereiche), Bezeichnung |
| `sys_anwendungen` (pdvm_system; nicht `sys_anwendungsdaten`, weil der Altname in Mandanten-DBs auf `msy_anwendungsdaten` abgebildet wird) | Anwendungskatalog | `ROOT.KEY` (= `app_name` klein = App-Icon-Schlüssel), `ROOT.MENU` (Menü-GUID), `ROOT.RIGHT` (`app.<key>`), `ROOT.ACTIVE`, `ROOT.DEFAULT_ENABLED`, `ROOT.SORT`, Bezeichnung |
| `sys_zugriffsprofile` (pdvm_system) | Profilvorlagen (Standard-Admin, Standard-Benutzer) | wie Mandantenprofil; werden beim Anlegen eines Mandanten kopiert (Muster Textvorlagen, Regel 1.24) |
| `msy_security` (Mandanten-DB) | **Zugriffsprofile des Mandanten** (ersetzt die bisherigen Tabellen-ACL-Sätze, die leer sind) | `ROOT.KEY`, `ROOT.SOURCE_TEMPLATE`; `GRANTS`: je Eintrag `RIGHT`, `LEVEL` (`r`/`w`), `SCOPE` (`{DIMENSION: [Werte]}` mit optionalen Bereichen `{FROM, TO}`) |
| `asy_rechte` (auth) | **Benutzer × Mandant** | UID = UUIDv5(Benutzer, Mandant) (Direktzugriff), `ROOT.USER`, `ROOT.MANDANT`, Gruppe `ACCESS` mit `ROLES` (Mandantenrollen) und `PROFILES` (UIDs aus `msy_security`), `ROOT.ACTIVE` |
| `asy_mandanten` (auth) | Mandantenfreigabe | `CONFIG.APPS` (`{key: true/false}`, fehlend = `DEFAULT_ENABLED`), `CONFIG.START_MENU` (Menü-GUID, sonst Standard), `CONFIG.ACCESS_MODE` (`off`/`audit`/`enforce`) |
| `asy_benutzer` (auth) | Identität | `PERMISSIONS.ROLES` nur noch **Systemrollen**; `MANDANTEN.LIST` bleibt die Zulassung zum Mandanten (E0). `MEINEAPPS`, `SETTINGS.MODE` und `SECURITY.ROLE(S)` entfallen als Rechtequelle |

Beispiel Profil (`msy_security`):

```json
{"ROOT": {"KEY": "personal-abteilung-ab", "KIND": "PROFILE"},
 "GRANTS": {
   "g1": {"RIGHT": "app.personalwesen", "LEVEL": "r"},
   "g2": {"RIGHT": "personal.stamm",    "LEVEL": "r", "SCOPE": {"ABTEILUNG": ["A", "B"]}},
   "g3": {"RIGHT": "personal.stamm",    "LEVEL": "w", "SCOPE": {"ABTEILUNG": ["A"]}},
   "g4": {"RIGHT": "personal.gehalt",   "LEVEL": "r", "SCOPE": {"ABTEILUNG": [{"FROM": "C", "TO": "F"}]}}}}
```

Startwerte der Kataloge (Seed): Rechte `app.<key>` je Anwendung, `admin.benutzer`, `admin.profile`, `personal.stamm` (+ `.versetzen`), `personal.finanzen`, `system.tabellen` (nur `develop`), `design.mandant` (Rolle `overlay`), `vorlagen.system`/`vorlagen.mandant`. Welche Tabelle an welchem Recht hängt, wird in Phase 1 als Liste abgestimmt (Prüfpunkt P1-A).

## 4. Auswertung und Durchsetzung

### 4.1 Wirksamer Zugriff (Snapshot)

Beim Mandantenwechsel einmalig `access_service.build_access(gcs)`:

1. `asy_rechte` (ein Direktzugriff), Profile per `uid = ANY` aus `msy_security`, Rollen aus dem Katalog (Cache).
2. Ergebnis in der GCS-Session: `roles`, `rights` (`{key: 'r'|'w'}`), `grants` je Recht (Liste der Datenbereiche je Stufe, Bereiche gegen die Dimensionswerte **aufgelöst**), `apps` (Rechte `app.*`), Versionsstand.
3. `superadmin`: Marker `unrestricted`, keine Auflösung, kein Filter.
4. Aktualität: jede Änderung an Rollen, Profilen, `asy_rechte`, Mandantenfreigabe erhöht eine Versionszahl (Muster `invalidate_icon_cache`); die Session vergleicht höchstens alle 60 s (eine Leseabfrage auf die Versionszeile). Kein Neuanmelden nötig.

Kosten: ≤ 3 Abfragen je Mandantenwechsel; je Anfrage nur Mengen-/Wörterbuchzugriffe im Speicher.

### 4.2 Prüfstellen

| Ebene | Prüfung | Stelle |
|---|---|---|
| E0 | Mandant erreichbar, Benutzer in `MANDANTEN.LIST`, `IS_ALLOWED` | vorhanden (`mandant_access`) |
| E1 Anwendung | Katalog aktiv ∧ `CONFIG.APPS` ∧ Benutzerrecht `app.<key>` ≥ `r` | Startmenü (`open_app_menu`-Einträge) und `GET /menu/app/{name}` |
| E2 Menüpunkt | `roles` (any-of, bestehend) **und** `right` + `level` (neu); sind beide gesetzt, müssen beide erfüllt sein; Zweige ohne sichtbare Kinder entfallen | `menu.filter_menu_group_*` (serverseitig) |
| E3 Tabelle/Dialog | Tabelle → Recht (aus `sys_rechte.TABLES`) → Stufe des Benutzers; keine Zuordnung = **gesperrt**; optional `RIGHT` am Dialogsatz für tabellenübergreifende Dialoge | **eine** Dependency/Funktion `access_service.require_table(gcs, table, level)` in Dialog-, View-, Frame-, Aktions- und Schreibwegen; `ensure_frame_access` ruft sie auf |
| E4 Datensatz | Datenbereich über `msy_zugriff` (Abschnitt 5) | SQL-Bedingung beim Lesen, Guard beim Schreiben |

**Einstiegspunkte statt interner Lesezugriffe:** E3/E4 gelten an den Benutzereinstiegen (Dialog/View/Frame/Aktion/Schreiben). Interne Dienste (Katalog, Dropdown-Auflösung, Seed, Wartung) lesen weiter ohne Prüfung; sie übergeben den Zugriffskontext nicht. Ein Architekturtest stellt sicher, dass die Einstiegsrouter den Kontext übergeben.

**Menü-Editor:** `right` (Dropdown aus `sys_rechte`) und `level` (`r`/`w`) kommen als Felder an den Menüeintrag; `roles` bleibt (Regel 2.2).

**UI:** Die Dialogdefinition liefert `meta.access_level` je Tabelle. Bei `r` blendet das Frontend Speichern/Neu/Löschen aus und setzt Felder auf schreibgeschützt (vorhandener Mechanismus); maßgeblich bleibt die Serverprüfung (403).

**Beobachtungsmodus:** `CONFIG.ACCESS_MODE` je Mandant: `off` (heute), `audit` (Verstöße werden protokolliert, nichts blockiert), `enforce`. Die Einführung läuft `audit` → Auswertung → `enforce`. `superadmin` ist immer ausgenommen.

## 5. Datenbereich: historischer Zugriff

### 5.1 Index `msy_zugriff`

Die Personendaten sind zeitabhängig (`{"1001.0": "A", "2026091.0": "C"}`); ein Fachwert im JSON ist nicht indizierbar, und eine einzelne `sec_id` kann keinen Verlauf abbilden. Deshalb ein **abgeleiteter, jederzeit rekonstruierbarer Index** je Mandanten-DB:

| Spalte | Typ | Inhalt |
|---|---|---|
| `tabelle` | text | Fachtabelle |
| `uid` | uuid | Satz (`link_uid` des aktuellen Satzes) |
| `dim` | text | Dimension (`ABTEILUNG`) |
| `wert` | text | Wert |
| `von` / `bis` | timestamp | gültig ab (einschließlich) / bis (ausschließlich), offen = `9999-12-31 23:59:59` (Regel 1.15) |

Primärschlüssel `(tabelle, uid, dim, wert, von)`; Index `(tabelle, dim, wert, bis, von) INCLUDE (uid)`. **Dokumentierte Ausnahme** vom Standardschema (technische Tabelle, ohne `daten`/`gilt_bis`-Spalten), angelegt durch `mandant_db_maintenance` und `pdvm_mandant_provisioning`; überlappende Intervalle sind erlaubt (mehrere Abteilungen gleichzeitig).

Beispiel Person: `ABTEILUNG`: A von 1001 bis 01.04.2026, C ab 01.04.2026 ergibt zwei Zeilen `(…, ABTEILUNG, A, 1001, 2026-04-01)` und `(…, ABTEILUNG, C, 2026-04-01, 9999)`.

### 5.2 Pflege (Schreibweg)

- Hook im zentralen Schreibweg (`central_write_service`, `after_write`) für Tabellen mit Dimension in `sys_dimensionen`: Zeitreihe des Quellfelds lesen, Intervalle bilden, Zeilen der `(tabelle, uid, dim)` **in derselben Transaktion** ersetzen. Aufwand: proportional zur Zahl der Zeitpunkte (typisch < 20 Zeilen), nur bei Änderung der Reihe (Vergleich mit dem Alt-Stand).
- **Vererbung (E8):** Hat eine Dimension `INHERIT` (Kindtabelle verweist zeitabhängig per GUID auf die Person), schreibt der Hook beim Speichern der **Person** auch die Zeilen der Kinder: Schnittmenge aus Gültigkeit des Verweises und Intervallen der Person. Wird ein Kind von mehreren Personen referenziert, gilt die Vereinigung. Kinder ohne Verweis haben keine Zeilen und sind für eingeschränkte Benutzer unsichtbar, bis sie verknüpft sind.
- **Nicht über den Gateway geschriebene Pfade** erhalten den Aufruf des Indexdienstes ausdrücklich: `release_service`, `import_data_service`, `mandant_db_maintenance` (UID-Umschlüsselung nimmt die Indexzeilen mit), Seeds.
- Werkzeuge: `rebuild_zugriff_index_v1.py` (Neuaufbau je Tabelle, Dry-Run Standard) und `check_zugriff_index_v1.py` (Vergleich Index ↔ Daten, Exit-Code 1 bei Abweichung). Der Index ist abgeleitet: ein Verlust ist nur ein Neuaufbau.
- **Umsetzung (Phase 4), Abweichungen:** (1) Zusätzliche Spalte `quelle` (Satz, aus dem die Zeile abgeleitet ist); Primärschlüssel `(tabelle, uid, dim, wert, von, quelle)`. Dadurch ersetzt das Speichern einer Person gezielt ihre eigenen und die vererbten Zeilen, und bei mehreren Personen je Kindsatz gilt die Vereinigung ohne Neuberechnung. (2) Die Pflege läuft **direkt nach** dem Schreibzugriff in einer eigenen Transaktion (nicht in derselben), der Gateway ruft `access_index.after_write`/`after_delete`; ein Fehler wird gemeldet, `check_zugriff_index_v1.py` findet Abweichungen. (3) `release_service` schreibt nur `sys_*`-Tabellen, `import_data_service` läuft über den Gateway, die Wartung fasst die Tabellen mit Datenbereich nicht an (die Index-Tabelle ist aus der Normalisierung ausgenommen); eine UID-Umschlüsselung gibt es nur für `msy_systemsteuerung`/`msy_anwendungsdaten`.

### 5.3 Lesen

`access_service.row_filter(gcs, table, level)` liefert `(sql, params)` für die Berechtigungen mit dem Recht der Tabelle (Stufe ≥ `level`):

```sql
AND ( t.uid IN (SELECT z.uid FROM msy_zugriff z
                WHERE z.tabelle = $1 AND z.dim = 'ABTEILUNG' AND z.wert = ANY($2)
                  AND z.von <= $s AND z.bis > $s)
      AND t.uid IN (SELECT ... dim 'STANDORT' ...)       -- UND über Dimensionen
    OR  <nächste Berechtigung> )                          -- ODER über Berechtigungen
```

- `$s` ist der **Stichtag der Sitzung** (`gcs.stichtag`): Der A-Benutzer sieht die Person bei Stichtag 31.03., nicht bei 01.04.
- Gleiche Dimensionsmengen mehrerer Berechtigungen werden vor dem Bau vereinigt; unbeschränkte Berechtigung (kein `SCOPE`) → **keine** Bedingung, keine Kosten.
- Einstieg (umgesetzt): `access_data.list_condition(gcs, tabelle, stufe)` liefert die SQL-Bedingung als Text (Werte maskiert, wie `user_list_condition`; kein Parameter-Versatz in den bestehenden `where`-Zeichenketten) und gilt nur im Modus `enforce`; `access_data.row_allowed`/`require_row` prüfen einen Satz (ein indizierter Zugriff). Aufrufer: Dialog-Dienst, `/api/tables`, `/api/lookups`, View-Dienst (der Tabellen-Cache hält die Bedingung im Eintrag, lädt bei anderem Stichtag oder anderen Berechtigungen neu und mit Datenbereich gedrosselt voll statt per Delta, weil ein Satz aus dem Bereich wandern kann). Ein Satz außerhalb des Bereichs gilt beim Lesen als „nicht gefunden“.

### 5.4 Schreiben

1. Tabellenstufe `w` (E3) und Datenbereich `w` für den **bestehenden** Satz zum Stichtag (derselbe Ausdruck, Stufe `w`).
2. **Neuanlage:** Der neue Satz muss nach dem Speichern im eigenen Schreibbereich liegen (Indexzeilen aus den neuen Daten berechnen und gegen den Bereich prüfen), sonst 403.
3. **Versetzung (E6):** Ändert die Anfrage die Zeitreihe einer Dimension (Wert oder Wechseldatum), ist das Recht `<schlüssel>.versetzen` (Stufe `w`) nötig; ohne dieses Recht darf die Reihe unverändert bleiben.
4. Bei `ACCESS_MODE=audit` wird nur protokolliert.

### 5.5 Performance (Zielwerte, in Phase 4 gemessen)

| Vorgang | Ziel |
|---|---|
| Mandantenwechsel | + ≤ 20 ms, ≤ 3 Abfragen |
| Anfrage ohne Datenbereich | < 1 ms Mehraufwand (Speicher) |
| Liste mit Datenbereich (100 000 Personen, 2 Dimensionen, 3 Intervalle je Person) | ≤ 20 % über der ungefilterten Abfrage |
| Speichern einer Person | + ≤ 10 ms (Indexpflege in der Transaktion) |
| Indexgröße | ≈ Personen × Dimensionen × Intervalle Zeilen (< 100 Byte je Zeile) |

Spätere Optimierung: Bereichsspalte `tsrange` mit GiST (`btree_gist`) statt `von/bis`, wenn die Historienlänge je Wert wächst.

**Gemessen** (2026-12-05, `tools/measure_zugriff_v1.py`, 100 000 synthetische Personen, 2 Dimensionen mit je 3 Zeitpunkten, nach `VACUUM ANALYZE`, Median):

| Vorgang | Ergebnis |
|---|---|
| Liste (200 Zeilen nach Name) ohne / mit Datenbereich (25 224 Treffer, 2 Dimensionen) | 220 ms / 253 ms (115 %) |
| Anzahl ohne / mit Datenbereich | 23 ms / 182 ms (Semi-Join über zwei Indexbereiche; reine Zählung ist der ungünstigste Fall) |
| Einzelsatz im Bereich prüfen | 0,4 ms |
| Indexpflege je Speichern einer Person (zwei Dimensionen) | 5 ms |
| Index: 516 455 Zeilen | 173 MB gesamt (334 Byte je Zeile einschließlich Primärschlüssel und zwei Indizes; die Annahme < 100 Byte galt nur für die Tabellenzeile, ~110 Byte) |
| Neuaufbau (`rebuild_zugriff_index_v1.py`) | ca. 50 s je 100 000 Personen (danach `VACUUM ANALYZE`, das das Werkzeug ausführt) |

Ohne `VACUUM` (Sichtbarkeitskarte) war dieselbe Abfrage rund viermal langsamer; der Autovacuum der Datenbank übernimmt das im Betrieb.

## 6. Delegation und Verwaltung

- **Admin-Sichtbarkeit (A5):** Die Benutzerliste des Admins besteht aus Benutzern mit Eintrag `MANDANTEN.LIST ∋ aktueller Mandant` (vorhandener GIN-Index auf `daten`), die Rechte aus `asy_rechte` dieses Mandanten.
- **Schreib-Guard** (am Gateway, Muster `icon_service.guard_write`) für `asy_rechte`, `asy_benutzer`, `msy_security` (Profile), `asy_mandanten`:

| Wer | darf |
|---|---|
| `superadmin` | alles; **Superadmins** (Benutzer mit der Systemrolle) sind für andere nur in ihrem **Heimat-Mandanten** (`MANDANTEN.HOME`) sichtbar und verwaltbar, nie für einen Mandanten-`admin` |
| `admin` (im Mandanten) | `asy_rechte` **des eigenen Mandanten**: Mandantenrollen aus dem Katalog mit `DELEGABLE_BY ∋ admin` (also auch `admin`), Profile des eigenen Mandanten zuordnen; Profile des eigenen Mandanten pflegen; neue Benutzer anlegen (mit `MANDANTEN.LIST = [eigener Mandant]`); bestehende Benutzer per E-Mail zum eigenen Mandanten hinzufügen (`mandant_member_service`, Antwort nur „hinzugefügt/nicht gefunden“). **Nicht:** Systemrollen, `PERMISSIONS.ROLES`, fremde Mandanten in `MANDANTEN.LIST`, `CONFIG.APPS`, `CONFIG.START_MENU`, den **letzten** `admin` des Mandanten entfernen |
| alle anderen | nichts |

- Rechte, die ein Admin vergibt, darf er nur aus seinen **eigenen** wirksamen Rechten bilden (keine Rechteerweiterung über den eigenen Umfang): Profile mit Berechtigungen, die über die des Admins hinausgehen, kann er nicht anlegen oder zuordnen.
- Protokoll: Änderungen laufen über die vorhandene Änderungshistorie (Benutzer, Mandant, Zeit).

## 7. Migration (`migrate_access_v1.py`, Dry-Run Standard, Backup und Snapshot Pflicht)

1. Tabellen und Kataloge anlegen und seeden (Basissätze, I18N-Konfiguration, Regeln für Provisionierung).
2. Rollen aufteilen: `PERMISSIONS.ROLES` behält die Systemrollen; `admin` und Fachrollen wandern je Mandant nach `asy_rechte.ROLES`. Der Lauf **meldet Abweichungen** (z. B. `SETTINGS.MODE=admin` ohne Rolle, `man_admin`, `develop`/`developer`, `OVERLAY` in Großschreibung) und ändert sie erst nach Bestätigung.
3. `MEINEAPPS` → Rechte: je Benutzer die Anwendungen mit nicht leerem `MENU` → Profil `Migration Apps: <Liste>` je Mandant (gleiche Mengen teilen ein Profil), Zuordnung in `asy_rechte`. Das häufigste `MEINEAPPS.START.MENU` wird `CONFIG.START_MENU`, die Menü-GUIDs der Anwendungen wandern nach `sys_anwendungen.MENU` (umgesetzt in `migrate_apps_v1.py`: Katalog aus dem häufigsten `MEINEAPPS`-Menü je Anwendung, `CONFIG.APPS` je Mandant; die Profil-Variante entfällt, weil `app.<key>` über Profile/Rollen vergeben wird).
4. `CONFIG.APPS` aller Mandanten mit `true` für die bisher genutzten Anwendungen; `ACCESS_MODE = audit`.
5. `MEINEAPPS` und `SETTINGS.MODE` aus den Benutzersätzen erst entfernen, wenn Phase 2 im Betrieb bestätigt ist (eigener Schritt).
6. Rückweg: Backup (`backup_all_databases.ps1`), Snapshot der geänderten Sätze, Wiederholung ändert nichts.

## 8. Phasen

Stand: **Phase 0 bis Phase 5 umgesetzt (2026-12-05)**; Phase 6 bleibt optional.

- **Phase 0** (2026-12-03): Rollenquelle, Zugriff auf Benutzersätze (`user_access`), Benutzerliste des Admins je Mandant, `AccessDeniedError` → 403.
- **Phase 1** (2026-12-04): Tabellen `sys_rechte`, `sys_rollen`, `sys_dimensionen`, `sys_zugriffsprofile`, `asy_rechte` (Gruppe `ACCESS` mit `ROLES`, `PROFILES`) und Profile in `msy_security` (`access_records`, `seed_access_v1.py`); `access_service` mit Snapshot in `gcs.access` (Rollen im Mandanten, Rechte, Profile, 60 s, Rückfall auf `PERMISSIONS.ROLES`), `get_current_user` und `security.session_roles` liefern die wirksamen Rollen, Frontend über `GET /api/access/me`; Schreib-Guard `access_guard` (Delegation durch den admin, eigene Rechte als Grenze, letzter admin), `mandant_member_service` und `/api/access/members`; Profilvorlagen werden bei der Mandantenwahl kopiert; neue Benutzer ohne Passwort (Aktivierung durch den admin über `user.password_reset`, „Passwort vergessen“ ohne Versand für nicht aktivierte Konten); Migration `migrate_access_v1.py` mit Paritätsprüfung (in `pdvm_system`/`auth` und den Mandanten-DBs angewandt: 9 Rechtesätze, `PERMISSIONS.ROLES` nur noch Systemrollen, `ACCESS_MODE=audit`). Prüfpunkt P1-A: Die Zuordnung Tabelle → Recht steht als Vorschlag im Seed (`sys_rechte.ROOT.TABLES`, Liste in `seed_access_v1.py`), wird erst in Phase 3 durchgesetzt. Offen in Phase 1: Ausgabe „nicht aktiviert“ als Spalte/Status in der Benutzerliste (kommt mit den Verwaltungsdialogen, Phase 5).
- **Phase 2** (2026-12-04): Anwendungskatalog `sys_anwendungen` (`access_records.build_application`; Art `app`/`start`, `MENU`, `SORT`, `DEFAULT_ENABLED`, `RIGHT=app.<key>`), nur `superadmin` schreibt (Guard). Freigabe je Mandant in `asy_mandanten.CONFIG.APPS` (fehlt der Schlüssel, gilt `DEFAULT_ENABLED`), Startmenü je Mandant in `CONFIG.START_MENU` (sonst Katalogeintrag `start`); `CONFIG.APPS/START_MENU/ACCESS_MODE` ändert nur `superadmin`. Verfügbar ist eine Anwendung, wenn Katalog aktiv ∧ Mandant gibt frei ∧ Recht `app.<key>` ≥ `r`; `superadmin` sieht alle aktiven Anwendungen. `AccessSnapshot` trägt `apps`, `app_menus`, `start_menu`; `/api/menu/start` und `/api/menu/app/{name}` nutzen sie, `open_app_menu`-Einträge nicht verfügbarer Anwendungen und leere Zweige entfallen; `MEINEAPPS` wird nicht mehr gelesen. `GET /api/access/me` liefert `apps` und `start_menu`. Änderungen wirken nach der Snapshot-Neubildung (höchstens 60 s bzw. sofort nach Schreibzugriff über das Gateway). Migration `migrate_apps_v1.py` angewandt (6 Katalogsätze, `CONFIG.APPS` bei 6 Mandanten); `MEINEAPPS` steht noch in den Benutzersätzen und wird mit `--drop-meineapps` erst nach Bestätigung entfernt (inzwischen entfernt, Backup `stand_vor_meineapps_entfernen`).
- **Phase 3** (2026-12-05): Tabellenprüfung E3 und Menürechte E2. `access_service.require_table(gcs, tabelle, stufe, action=…)` ist die eine Prüfstelle (Snapshot-Feld `table_rights` aus `sys_rechte.TABLES`; Tabelle ohne Zuordnung gesperrt; Benutzersätze ausgenommen, dort `user_access`); aufgerufen von `/api/tables`, `/api/lookups`, Dialog-Dienst (Zeilen, Satz, Speichern, Neuanlage, Entwurf) und View-Dienst, ein Architekturtest stellt das sicher. Modus je Mandant (`CONFIG.ACCESS_MODE`): `off`, `audit` (Standard; protokolliert in `GET /api/access/audit` und im Log `ACCESS_AUDIT`, blockiert nichts), `enforce` (403 und Menüeinträge ausgeblendet); `superadmin` nie eingeschränkt. Menüeinträge: `right` + `level` (Menü-Editor mit Rechtekatalog über `GET /api/access/rights`; Felder im Frame „Menüdaten Edit“ per `seed_menu_right_fields_v1.py`; `assign_menu_rights_v1.py` setzte die Rechte für 48 Einträge aus der Tabelle des Eintrags). Frames: `ROOT.RIGHT`/`RIGHT_LEVEL` in `ensure_frame_access`; Frame-Aktionen: alternatives `right` (`user.*` → `admin.benutzer`). `meta.access_level` der Dialogdefinition schaltet im Frontend Speichern/Neu/Felder/JSON-Editor schreibgeschützt (nur in `enforce`). Katalog ergänzt: `dev_*`, `sys_ext_table`, `sys_tooltipdaten`, `sys_change_log`, `sys_release_*` → `system.tabellen`; `msy_systemsteuerung` → `mandant.verwalten`. Bewusst nicht Teil von Phase 3: Stufenprüfung im Gateway selbst (interne Dienste schreiben mit Sitzung, z. B. Benutzereinstellungen; die Einstiege davor prüfen), Datenbereiche (Phase 4). Mandanten bleiben auf `audit`, bis das Protokoll ausgewertet und `enforce` freigegeben ist.
- **Phase 4** (2026-12-05): Datenbereiche. Pilotdimension `ABTEILUNG` mit Quellfeld **`ORGDATEN.ABTEILUNG`** an `tst_persondaten` und Vererbung an `tst_finanzdaten` (Verweis `FINANZDATEN.FINANZDATEN-FINANZDATEN` der Person). Testdaten: `seed_test_orgdaten_v1.py` ergänzte bei allen 25 Personen der Mandanten-DB `mandant` die Gruppe `ORGDATEN` (ab `1001.00000` Abteilung A–F reihum, danach zwei Wechsel an zwei Tagen vom 29.11. bis 04.12.2026 in jeweils die nächste Abteilung). Neu: `access_index` (Tabelle `msy_zugriff`, Zeitreihen → Intervalle, Plan aus `sys_dimensionen`, Pflege nach jedem Schreibzugriff über den Gateway, Neuaufbau/Prüfung) und `access_data` (Datenbereiche aus den Profil-Berechtigungen, SQL-Bedingung auf den Index zum Stichtag, Einzelsatzprüfung, Schreib-Guard mit Neuanlage im eigenen Schreibbereich und Versetzung nur mit `<recht>.versetzen`). Snapshot erweitert um `role_rights` (Rechte allein aus Rollen gelten für alle Sätze) und `table_dimensions`. Gateway: Guard vor, Indexpflege nach Anlegen/Ändern/Löschen. Lesen: Dialog-Zeilen und -Satz, `/api/tables`, `/api/lookups`, View-Dienst (Cache je Bedingung). Wartung und Provisionierung legen `msy_zugriff` an und nehmen sie aus der Normalisierung aus. Werkzeuge: `rebuild_zugriff_index_v1.py`, `check_zugriff_index_v1.py`, `measure_zugriff_v1.py`. Messung siehe Abschnitt 5.5. Wie Phase 3 wirkt der Datenbereich nur im Modus `enforce` (`audit` protokolliert Einzelsatz-Verstöße, Listen bleiben ungefiltert). Offen: die Felder ABTEILUNG im Personal-Frame (Control/Frame) und Profile mit Datenbereich in einer Verwaltungsoberfläche (Phase 5); Kindsätze (`tst_finanzdaten`) können eingeschränkte Benutzer nicht neu anlegen, weil der Bereich vom Verweis der Person kommt.
- **Phase 5** (2026-12-05): Verwaltungsdialoge, vollständig datengetrieben (Controls, Frames, Views, Dialoge und Menü per `seed_access_dialogs_v1.py`; Menü „Berechtigungen“ in Admin-Administration, Einträge mit `right` bzw. Rolle `superadmin`). Dialoge: **Benutzerrechte** (`asy_rechte`: Mandantenrollen und Profile je Benutzer; ein Admin sieht und ändert nur Sätze des eigenen Mandanten, hart in jedem Modus: `access_data.mandant_condition`), **Zugriffsprofile** (`msy_security`: Berechtigungsliste mit Recht, Stufe und Datenbereich je Dimension; „Neuer Satz“ nimmt den Namen als Schlüssel, `access_guard._complete_profile_shell`; Basissätze 555/666 per `seed_security_base_v1.py`; ein Admin vergibt nur Rechte aus seinen eigenen), **Profilvorlagen**, **Rechte**, **Rollen** (inkl. Rechte der Rolle) und **Anwendungen** (nur superadmin; Neuanlage im generischen Dialog gesperrt, Katalogsätze legt der Seed an), **Mandantenfreigabe** (Reiter „Zugriff“ im Frame der Mandanten: `CONFIG.APPS`, `START_MENU`, `ACCESS_MODE`, nur superadmin) und in der Benutzerliste die Spalte **„Aktiviert“** (Passwort gesetzt; `view_service` ergänzt `SYSTEM.ACTIVATED` mit einer Abfrage je Liste). Neue Controltypen in `PdvmAccessControls` (Regel 2.15): `access_picker` (Mehrfachauswahl aus einem Katalog), `access_map` (Schlüssel → freigegeben/gesperrt bzw. lesen/Zugriff), `grant_list` (Berechtigungen eines Profils), `string_list`; die Auswahllisten liefert `GET /api/access/catalog/{rollen_mandant|rollen_alle|profile|rechte|apps|dimensionen}` aus den Katalogtabellen (`access_catalog`, nur mit Recht für Benutzer/Profile/Mandanten). Gruppenwerte (`GRANTS`, `RIGHTS`) ersetzt der Dialog als Ganzes (`access_records.REPLACE_GROUPS`), damit Zeilen entfallen können. Neue Benutzer erhalten einen leeren Rechtesatz je Mandant (`ensure_rights_for_new_user`), damit sie in der Rechteverwaltung erscheinen. Nicht umgesetzt: Dialog für `sys_dimensionen` (Tabellenzuordnung bleibt im JSON-Dialog der Systemtabellen) und die Felder ABTEILUNG im Personal-Dialog (es gibt dort noch keinen Frame für Personen, nur den JSON-Dialog).
- **Nachtrag Rollen für Hilfe** (2026-12-06): Neue Rollen `sys_hilfe` (Systemrolle, vergibt der `superadmin`) und `man_hilfe` (Mandantenrolle, vergibt der `admin`) mit den Rechten `hilfe.system` bzw. `hilfe.mandant` (Tabellen `sys_beschreibungen`/`sys_tooltipdaten` bzw. `msy_beschreibungen`/`msy_tooltipdaten`); siehe `PDVM_HILFE_TOOLTIPS_SPEC_V1.md` und Regel 1.27.
- **Nachtrag Benutzerliste** (2026-12-06, `seed_benutzer_view_column_v1.py`): Die View „Benutzerdaten“ kann den Anmeldenamen als Systemspalte `benutzer` zeigen. Er steht nur in der Tabellenspalte `asy_benutzer.benutzer`, nicht in `daten`; `view_service._user_columns` lädt ihn mit der Aktivierung (`SYSTEM.ACTIVATED`) in einer Abfrage je Liste nach, der Passwort-Hash verlässt die Datenbank nie.
- **Nachtrag Benutzermaske** (2026-12-06, `seed_user_frame_cleanup_v1.py`): Die Maske „Benutzer Edit“ zeigt nur noch genutzte Felder. Entfallen: Reiter „Start & Apps“ (`MEINEAPPS` gibt es nicht mehr; Anwendungen kommen aus den Rechten), `PERMISSIONS.PROFILES` (Profile in `asy_rechte`), `CONFIG.THEME_DARK/THEME_LIGHT` und `SETTINGS.THEME` (Themes: Mandant `CONFIG.THEME_*`, Benutzerwahl `THEME_CHOICE/THEME_MODE/ICON_MODE/THEME_OVERRIDES` in `msy_systemsteuerung`), `SETTINGS.MODE/MODE_NAME` (die Rollenanzeige im Kopf wird aus den Rollen abgeleitet). Die Sicherheitsfelder zeigen die echten Felder (`FAILED_LOGIN_ATTEMPTS`, `PASSWORD_CHANGE_REQUIRED`, `ACCOUNT_LOCKED`), nur lesbar. `PERMISSIONS.ROLES` (Systemrollen), `MANDANTEN.LIST` und `MANDANTEN.DEFAULT` sind Katalogauswahlen (`access_picker`, Quellen `roles_system`, `mandants`; `single` für den Standard-Mandanten); `MANDANTEN.HOME` wird nur angezeigt. Die Altdaten (`SETTINGS.THEME`, `MODE`, `MODE_NAME`, `CONFIG.THEME_*`, `PERMISSIONS.SEC_PROFILES`) wurden mit `cleanup_user_legacy_fields_v1.py` aus allen Benutzersätzen und der Vorlage 666 entfernt (in der Vorlage zusätzlich `MEINEAPPS` und die UIDs gelöschter Test-Mandanten in `MANDANTEN.LIST`/`DEFAULT`).
- **Nachtrag Heimat-Mandant** (2026-12-06): Ein Mandanten-Admin konnte den Superadmin, der einen Mandanten angelegt hatte, in der Benutzerpflege sehen und sperren. Jetzt gilt: `MANDANTEN.HOME` (UID des Mandanten, in dem ein Superadmin angelegt wurde) bestimmt, wo ein Superadmin für andere sichtbar und verwaltbar ist (`user_access.can_see_user`, `user_list_condition`, `guard_user_update/delete`, Frame-Aktionen, `asy_rechte` über `access_data.mandant_condition`, Mitgliederdienst); der Mandanten-Admin sieht Superadmins nie. Der Superadmin bleibt Mitglied (`MANDANTEN.LIST`) und kann sich anmelden; nur die Sicht in der Benutzerpflege ändert sich. Bestehende: `admin@super.de` → Produktiver Hauptmandant, Norbert Peters → PDVM Standardmandant (`set_superadmin_home_v1.py`). Ein Benutzer, der zum Superadmin ernannt wird, bekommt den angemeldeten Mandanten als Heimat-Mandanten (`complete_home`).
- **Nachtrag Rechtesätze** (2026-12-06): Der leere Rechtesatz je Benutzer und Mandant entsteht nicht mehr nur beim Anlegen des Benutzers, sondern nach jedem Schreiben eines Benutzersatzes für alle Mandanten in `MANDANTEN.LIST` (`central_write_service` → `ensure_rights_for_new_user`, idempotent). Ablauf für den ersten Mandanten-Admin: Benutzer anlegen bzw. dem Mandanten zuordnen (Superadmin), im neuen Mandanten unter „Berechtigungen → Benutzerrechte“ die Rolle `admin` und das Profil `standard-admin` (Anwendungen Administration und Benutzerdaten) vergeben. Die Rolle `admin` allein gibt nur Benutzer-, Profil- und Vorlagenrechte, keine Anwendungen. Reparatur für ältere Fälle: `ensure_rights_records_v1.py`.
- **Nachtrag Datenbankzugänge** (2026-12-06): Im Mandantensatz ändert nur der `superadmin` Server, Port, Datenbank und System-Datenbank (`MANDANT.HOST/PORT/DATABASE/SYSTEM_*`; Guard `_guard_mandant_connection`); der `admin` ändert im angemeldeten Mandanten `USER` und `CREDENTIAL` bzw. das Passwort des Mandanten-Zugangs nur nach erfolgreichem Verbindungstest und nur an Zugängen, die allein sein Mandant nutzt (`credential_policy`; System-Zugänge, fremde und `.env`-Zugänge nur `superadmin`). Der alte Wert bleibt als `PREVIOUS` (Rollback nur `superadmin`). Siehe Regel 2.15.
| Phase | Inhalt | Abnahme (Auswahl) |
|---|---|---|
| **0 Absichern** | Rollenquelle auf `PERMISSIONS.ROLES` vereinheitlichen; Guard: nur `superadmin` ändert `PERMISSIONS.ROLES`/Mandantenzuordnung fremder Mandanten; Benutzerliste des Admins nach `MANDANTEN.LIST`; Frontend-`AuthContext` gleiche Quelle | Test: Admin kann `superadmin` nicht setzen, sieht keine Fremdbenutzer; Bestandsrollen der Entwicklungsdaten unverändert wirksam |
| **1 Kataloge und Rechte** | Tabellen `sys_rechte`, `sys_rollen`, `sys_dimensionen`, `sys_zugriffsprofile`, `asy_rechte`, Profile in `msy_security`; `access_service` mit Snapshot, Versionszahl, 60-s-Prüfung; Mandantenrollen; Migration Schritte 1–4; `ACCESS_MODE=audit`; Prüfpunkt P1-A (Tabelle → Recht) | Snapshot-Tests (Vereinigung, UND/ODER, Bereiche, `superadmin`), Migration idempotent, Audit-Protokoll zeigt Verstöße ohne zu blockieren |
| **2 Anwendungen und Startmenü** (umgesetzt) | `sys_anwendungen`, `CONFIG.APPS`/`CONFIG.START_MENU`, Menü-Endpunkte aus dem Katalog statt `MEINEAPPS`, Filter E1 im Startmenü, Standardstartmenü als Seed; `MEINEAPPS` nicht mehr gelesen | Mandant sperrt Anwendung → verschwindet im Startmenü; Benutzer ohne `app.<key>` sieht sie nicht; `superadmin` sieht alle |
| **3 Durchsetzung und Menürechte** (umgesetzt) | `right`/`level` am Menüeintrag (+ Menü-Editor), `require_table` an allen Einstiegen, Schreib-Guard-Stufen, Frame-Aktionen aus dem Katalog, `meta.access_level`, Frontend-Read-only, `ensure_frame_access`, Schalter `audit` → `enforce` | Test je Einstieg: ohne Recht 403, `r` blockiert Schreiben, Tabelle ohne Zuordnung gesperrt, Architekturtest (Router übergeben Kontext) |
| **4 Datenbereiche** (umgesetzt) | `msy_zugriff`, Dimensionen, Hook, Vererbung, `access_data` (Lesebedingung/Schreib-Guard inkl. Versetzung), Rebuild-/Check-Werkzeuge, Indexpfade für Release/Import/Wartung, Pilot `tst_persondaten` + `tst_finanzdaten` (Dimension `ABTEILUNG`; ein Quellfeld muss ggf. mit Control und Frame ergänzt werden) | Stichtagstests (31.03./01.04.), mehrere Abteilungen und Dimensionen, Satz ohne Wert, Versetzung, Kind-Vererbung, Messung nach Abschnitt 5.5 (100 000 synthetische Personen) |
| **5 Verwaltungsdialoge** (umgesetzt) | Dialoge für Benutzerrechte (`asy_rechte`), Profile mit Berechtigungsliste, Rechte- und Dimensionskatalog, Mandantenfreigabe (Controls `ASY_*`/`MSY_*`/`SYS_*`, bestehende Controltypen, Dropdowns aus den Katalogen, Regel 2.15/2.16) | Pflege ohne JSON-Editor, Admin sieht nur den eigenen Mandanten |
| **6 optional** | `sec_id` als statische Schutzklasse, mandanteneigene Rollen, GiST-Index, Mehrprozess-Cache | nach Bedarf |

Reihenfolge: 0 sofort und unabhängig; 1 → 2 → 3 → 4 → 5 aufeinander aufbauend (4 benötigt 1 und 3; 2 und 4 sind danach vertauschbar). Jede Phase endet mit Tests, `audit_system_data.py` und einem Eintrag im Phasenstatus dieses Dokuments.

## 9. Risiken und Gegenmaßnahmen

| Risiko | Gegenmaßnahme |
|---|---|
| Aussperren durch falsche Rechte | `ACCESS_MODE` (`audit` vor `enforce`), `superadmin` ausgenommen, Migration bildet den Ist-Zustand ab, Backup vor jedem Schreiben |
| Index weicht von den Daten ab | Pflege in derselben Transaktion, `check_zugriff_index_v1.py`, `rebuild`-Werkzeug, Indexaufruf in allen Direktschreibpfaden |
| Stichtagslogik uneinheitlich | Ein einziger Stichtag (`gcs.stichtag`) für Filter und Schreib-Guard; Randtests 31.03./01.04. |
| Rechtevergabe über den eigenen Umfang | Guard nach Abschnitt 6 (nur eigene wirksame Rechte, nur Katalogrollen) |
| Kinder ohne Verweis unsichtbar | dokumentierte Folge von E7/E8; Neuanlage im Verknüpfungsablauf der Person |
| Mehrere Serverprozesse mit altem Snapshot | Versionszeile, Prüfung ≤ 60 s |
| Direkter GUID-Abruf umgeht Filter | Einzelabruf über `get_by_uid(..., access=)` an allen Einstiegen, Architekturtest |

## 10. Betroffene Regeln und Dokumente

- `ARCHITECTURE_RULES.md`: neue Regel 1.26 „Berechtigungen“ (Rollen, Rechte, Profile, Datenbereich, Einstiegspunkte); Ausnahme zu 1.12 für `msy_zugriff`; Ergänzung 2.2 (`right`/`level`), 2.11 (Menü-Security) und 2.17 (Aktionsrollen aus dem Katalog); Testtabelle.
- `PDVM_LINEAR_SCHEMA_V1.md` (`sec_id` reserviert), `MENU_SYSTEM.md`, `PDVM_GCS_SPEC_V1.md` (Zugriffssnapshot), `backend/SERVICE_ARCHITECTURE.md`, `backend/tools/README.md`, `docs/specs/PDVM_FRAME_ACTIONS_SPEC_V1.md` (Rollenquelle), `PDVM_PLAN_DESIGN_SYSTEM_V1.md` (`overlay`).
- Neue Tests: `test_access_roles.py`, `test_access_menu.py`, `test_access_tables.py`, `test_access_scope.py`, `test_access_guard.py`, `test_access_index.py`.

## 11. Offene Punkte (kleinere Annahmen, bitte bei Freigabe bestätigen)

1. **Rechteliste (P1-A):** Zuordnung Tabelle → Recht für die bestehenden Tabellen (u. a. `tst_persondaten`, `tst_finanzdaten`, `sys_*`, `msy_*`) wird in Phase 1 als Tabelle vorgelegt und von Ihnen freigegeben.
2. **Pilotdimension:** `ABTEILUNG` an `tst_persondaten` (`ORGDATEN.ABTEILUNG`); die Testdaten wurden dafür ergänzt (Phase 4).
3. **Rolle `user`:** Jeder zugelassene Benutzer eines Mandanten gilt als `user` ohne Eintrag; alles Weitere kommt aus Profilen.
4. **Systemrollen:** `superadmin`, `develop`, `overlay`, `vorlagen`, `delmand`; `man_admin` und `developer` werden bei der Migration auf `admin` bzw. `develop` abgebildet (Rückmeldung im Dry-Run).
5. **Letzter Admin:** Ein Mandant behält mindestens einen `admin`; das Entfernen des letzten wird abgelehnt.
