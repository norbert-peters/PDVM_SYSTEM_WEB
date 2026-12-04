# PDVM Berechtigungskonzept – Entwurf V1

Status: **Entwurf, abgelöst durch** [`PDVM_BERECHTIGUNGEN_KONZEPT_V1.md`](./PDVM_BERECHTIGUNGEN_KONZEPT_V1.md) (2026-12-03). Die Befunde (Abschnitt 2) und die Abwägung (Abschnitt 6) bleiben Referenz; Entscheidungen und Plan stehen im Konzept. Nichts davon ist umgesetzt. Grundlage: `ARCHITECTURE_RULES.md`, `PDVM_LINEAR_SCHEMA_V1.md`, Ist-Stand im Code und in den Entwicklungsdatenbanken.

## 1. Ziel und Anforderungen (aus dem Auftrag)

| Nr. | Anforderung |
|---|---|
| A1 | Ausgangspunkt jeder Anwendung ist das **Startmenü** mit den enthaltenen Anwendungen. |
| A2 | Die **Zulassung einer Anwendung** für einen Benutzer wird am Benutzer (`asy_benutzer`) geregelt. |
| A3 | Der **Mandant** (`asy_mandanten`) gibt jede Anwendung frei oder sperrt sie; dadurch entsteht ein **Gesamt-Startmenü (Standard)**. |
| A4 | Jeder **Menüpunkt** ist je Benutzer über Rolle oder andere Technik steuerbar. Ohne Recht: Punkt oder ganzer Zweig unsichtbar. `superadmin` ist nie eingeschränkt. |
| A5 | Ein **admin** sieht und pflegt nur Benutzer und Rollen, die Rechte für den **angemeldeten Mandanten** haben. |
| A6 | Daneben gibt es **Rollen für besondere Funktionen** (overlay, vorlagen, delmand, develop …). |
| A7 | **Datensatz-Zugriff** performant (z. B. Personal: Benutzer 1 nur Abteilung A+B, Benutzer 2 nur C–F), obwohl je Person nur ein Root-Datensatz existiert; vorgesehen ist `sec_id`. |

## 2. Ist-Stand (Befunde)

| Nr. | Befund | Folge |
|---|---|---|
| B1 | Rollen stehen in `asy_benutzer.PERMISSIONS.ROLES` **je Benutzer, nicht je Mandant**. Zusätzlich zählen `SECURITY.ROLE/ROLES` und `SETTINGS.MODE` als Rollenquelle (`security._normalized_security_roles`). | Ein Admin ist Admin in allen Mandanten des Benutzers; drei Quellen sind fehleranfällig (`SETTINGS.MODE` ist ein Eskalationsrisiko). |
| B2 | Rollen im Code: `superadmin`, `admin`, `man_admin`, `develop`/`developer`, `overlay`, `vorlagen`, `delmand`, `user`. Es gibt keinen Rollenkatalog. | Schreibweisen und Bedeutung sind implizit. |
| B3 | Startmenü je Benutzer über `MEINEAPPS.START.MENU`; Anwendungen stehen als `open_app_menu` im Startmenü. Die **Zulassung einer Anwendung ist nur ein nicht leerer `MEINEAPPS.<APP>.MENU`** (Zulassung und Menü-GUID in einem Feld). Das Startmenü zeigt alle Anwendungen, auch ohne Zulassung; der Klick endet mit `NO_PERMISSION`. | Zulassung, Menü-Zuordnung und Sichtbarkeit sind vermischt; Menü-GUIDs sind je Benutzer dupliziert. |
| B4 | Mandant: `MANDANT.IS_ALLOWED` (Mandant nutzbar) und `SECURITY.ALLOWED_ROLES/ALLOWED_USERS` (leer, ohne Auswertung). Keine Freigabe je Anwendung. | A3 fehlt. |
| B5 | Menüeinträge tragen optional `roles` (Regel 2.2, `menu.filter_menu_group_by_roles`): serverseitig gefiltert, Zweige verschwinden mit. | A4 ist **nur in der Anzeige** erfüllt. |
| B6 | **Dialog-, View- und Frame-Endpunkte prüfen keine Berechtigung** (`ensure_frame_access` ist leer; `view_service` prüft nur `asy_benutzer` = admin; Schreibwege prüfen Edit-Typen). Wer eine Dialog-GUID kennt, erreicht sie. | Größte Lücke: das Menü ist keine Sicherheitsgrenze. |
| B7 | Die View `asy_benutzer` liefert dem Admin **alle Benutzer der Auth-DB**; der Admin kann `PERMISSIONS.ROLES` frei setzen (auch `superadmin`). | A5 verletzt, Rechte-Eskalation möglich. |
| B8 | `msy_security` (je Mandant) enthält Tabellen-ACL-Felder (`TARGET_TABLE`, `ALLOWED_ROLES`, `READ_ONLY_ROLES`, `DENY_ROLES`), ausgewertet nur im Tabellenkatalog-Dropdown (`dropdown_service`). Die Tabelle ist leer. `PERMISSIONS.SEC_PROFILES` (z. B. `sec-user-full`) steht in den Benutzersätzen, wird nicht gelesen. | Ansatz vorhanden, nicht durchgesetzt. |
| B9 | `sec_id UUID` ist in **jeder** Tabelle vorhanden, mit Index (`idx_<tabelle>_sec_id`), aber überall `NULL` und ohne Auswertung. | A7 kann auf der vorhandenen Spalte aufsetzen. |
| B10 | Benutzerdaten (inkl. Rollen) liegen als Snapshot in der GCS-Session; Änderungen wirken nach erneutem Login. | Rechte sind billig zu prüfen, aber träge. |
| B11 | Personendaten sind zeitabhängig (`{"2025043.0": "A1"}`, Regel „lineares Schema“): der Wert „Abteilung“ gilt je Stichtag. | Ein Index auf den JSON-Wert scheidet für A7 aus (siehe 6). |

## 3. Zielbild: fünf Prüfebenen

```
Anmeldung -> Mandantenwahl -> Anwendung -> Menüpunkt/Funktion -> Tabelle/Dialog -> Datensatz
   E0            E0              E1             E2                    E3              E4
```

| Ebene | Frage | Quelle | Durchsetzung |
|---|---|---|---|
| E0 Konto/Mandant | Darf der Benutzer diesen Mandanten nutzen? | `MANDANTEN.LIST`, `MANDANT.IS_ALLOWED` | vorhanden (`mandant_access`) |
| E1 Anwendung | Ist die Anwendung im Katalog aktiv, für den Mandanten freigegeben und dem Benutzer zugelassen? | App-Katalog ∩ Mandanten-Freigabe ∩ Benutzerrechte | Startmenü-Filter + Menü-Endpunkt |
| E2 Menüpunkt | Hat der Benutzer eine der Rollen des Eintrags? | `roles` am Eintrag, wirksame Rollen | Menü-Filter (vorhanden) |
| E3 Tabelle/Dialog | Darf der Benutzer die Tabelle lesen/schreiben, den Dialog nutzen? | Tabellen-ACL (`msy_security`), optional `ROLES` am Dialog | **neu**, serverseitig zentral |
| E4 Datensatz | Liegt der Satz in einem Segment des Benutzers? | `sec_id` + Segmentfreigaben | **neu**, im SQL (`WHERE`) und im Schreib-Guard |

`superadmin` überspringt E1–E4 (keine Prüfung, kein Filter, also auch keine Kosten). E0 bleibt (Mandant muss existieren und nicht gelöscht sein, Regel 1.23).

## 4. Datenmodell

### 4.1 Rollenkatalog

Neue Systemtabelle `sys_rollen` (pdvm_system, Standardschema, ein Satz je Rolle):

| Feld | Bedeutung |
|---|---|
| `ROOT.KEY` | Rollenname, klein (`admin`, `overlay` …), eindeutig |
| `ROOT.SCOPE` | `system` (gilt in allen Mandanten, z. B. `superadmin`, `develop`, `overlay`, `vorlagen`, `delmand`) oder `mandant` (z. B. `admin`, `user`, Fachrollen) |
| `ROOT.DELEGABLE_BY` | Rollen, die diese Rolle vergeben dürfen (`system`: nur `superadmin`; `mandant`: `admin`) |
| `ROOT.IMPLIES` | optional: Rollen, die sie einschließt (`superadmin` ⊇ alle) |
| `DE-DE` / `EN-US` | Bezeichnung und Beschreibung (Regeln 1.16–1.19) |

Der Katalog beendet die implizite Rollenliste, liefert die Optionen für die Rollenauswahl (Dropdown aus Daten, Regel 2.16) und die Grenze für die Delegation (A5). Eigene Mandantenrollen (`msy_rollen`) sind später ohne Umbau möglich.

### 4.2 Anwendungskatalog

Neue Systemtabelle `sys_anwendungsdaten` (ist in `CONFIG.SYS_TABLES` bereits vorgesehen). Ein Satz je Anwendung:

| Feld | Bedeutung |
|---|---|
| `ROOT.KEY` | Anwendungsname klein = `app_name` im Menü = Schlüssel des App-Icons (`administration`, `personalwesen` …) |
| `ROOT.MENU` | GUID des Menüsatzes der Anwendung (heute je Benutzer in `MEINEAPPS`) |
| `ROOT.ACTIVE` | systemweit aktiv |
| `ROOT.DEFAULT_ENABLED` | von neuen Mandanten standardmäßig freigegeben |
| `ROOT.ROLES` | optional: Rollen, die die Anwendung nutzen dürfen (leer = alle Zugelassenen) |
| `ROOT.SORT` | Reihenfolge im Gesamt-Startmenü |
| `DE-DE` / `EN-US` | Bezeichnung |

### 4.3 Mandantenfreigabe (A3)

`asy_mandanten.daten.CONFIG.APPS = { "<key>": true|false }`. Fehlender Schlüssel = `DEFAULT_ENABLED` des Katalogs. Änderbar nur durch `superadmin` (Schreib-Guard am Gateway, wie beim Icon-Guard). Die Mandantensicht kann Anwendungen nur **weiter einschränken**, nie über den Katalog hinaus öffnen.

### 4.4 Benutzerrechte je Mandant

Zwei Ablageorte stehen zur Wahl (Abwägung in Abschnitt 6.2); **Empfehlung C**:

- Global bleiben in `asy_benutzer.PERMISSIONS.ROLES` nur **Systemrollen** (`SCOPE=system`) und `MANDANTEN.LIST`.
- Neue Authtabelle `asy_rechte`: **ein Satz je Benutzer und Mandant** (UID deterministisch aus Benutzer- und Mandanten-UID, Direktzugriff ohne Suche):

| Feld | Bedeutung |
|---|---|
| `ROOT.USER`, `ROOT.MANDANT` | Bezug |
| `ROLES` | Mandantenrollen (`admin`, `user`, Fachrollen) |
| `APPS` | zugelassene Anwendungen (Liste von Schlüsseln); ersetzt die Zulassung über `MEINEAPPS.<APP>.MENU` |
| `SEGMENTS` | Segmentfreigaben je Tabellengruppe (4.6) |

`MEINEAPPS` entfällt schrittweise: `START` und die Menüs je Anwendung kommen aus dem Katalog; offen bleibt nur ein optionaler Benutzer-Override.

### 4.5 Menü und Funktionen

- Menüeinträge behalten `roles` (any-of, Regel 2.2, rückwärtskompatibel). Wirksame Rollen = Systemrollen ∪ Mandantenrollen ∪ eingeschlossene Rollen.
- Einträge der Art `open_app_menu` werden zusätzlich gegen die **wirksame Anwendungsmenge** gefiltert; so verschwindet „Finanzwesen“ ohne Zulassung, statt `NO_PERMISSION` zu liefern.
- Das **Gesamt-Startmenü** ist **ein** Standardmenü im System (`START` im Katalog) mit allen Anwendungen; welche der Benutzer sieht, ergibt sich aus E1. Je Mandant ein eigenes Startmenü ist nicht nötig.
- Feinere Funktionsrechte (z. B. „Gehälter sehen“) lassen sich über **Rollen** abbilden. Ein eigener Rechteschlüssel (`rights`) am Menüeintrag wäre eine spätere Erweiterung, kein Umbau.

### 4.6 Datensatzzugriff mit `sec_id` (A7)

Idee: `sec_id` ist der **Segmentschlüssel** des Satzes. Ein Segment ist ein Satz in `msy_security` (Art `SEGMENT`, z. B. „Abteilung A“); Segmentgruppen (z. B. „C–F“) sind Sätze mit einer Liste von Segmenten.

1. **Zuordnung (Regeln, in Daten):** ein Satz in `msy_security` je Tabelle: `TARGET_TABLE=tst_persondaten`, Quellfeld (z. B. `PERSDATEN.ABTEILUNG`), Abbildung Wert → Segment. Der **zentrale Schreibweg** (`central_write_service`) berechnet `sec_id` beim Speichern aus dem zum Stichtag gültigen Wert und schreibt die Spalte mit. Kein Fachcode in Dialogen.
2. **Freigabe:** `asy_rechte.SEGMENTS` führt je Tabellengruppe die erlaubten Segmente/Gruppen und den Modus (`read`/`write`). Beim Mandantenwechsel werden Gruppen zu einer flachen UUID-Liste aufgelöst und in der GCS-Session gehalten.
3. **Lesen:** Listen und Views hängen `AND sec_id = ANY($n::uuid[])` an die vorhandene Abfrage (ein Index existiert, kein JSON-Zugriff). Einzelabruf prüft `sec_id` des geladenen Satzes (O(1)).
4. **Schreiben:** Der Guard prüft den **alten und den neuen** Segmentwert gegen die Schreibfreigabe (verhindert „Satz in fremdes Segment verschieben“).
5. **`sec_id IS NULL`:** Standard „für alle mit Tabellenrecht sichtbar“ (keine Migration, keine Kosten für nicht segmentierte Tabellen). Eine Tabelle kann `ROW_SCOPE=strict` setzen: `NULL` nur für Benutzer mit „alle Segmente“.
6. **Kindtabellen** (z. B. `tst_finanzdaten`, die über GUID an der Person hängen) erben das Segment der Person über eine Regel `INHERIT_FROM`.

Kosten: kein Aufwand ohne Segmentfreigabe; sonst ein indizierter Vergleich je Abfrage. Der Aufwand verschiebt sich auf den **Schreibweg** (Berechnung beim Speichern) und auf eine **tägliche Nachführung** für zukunftsdatierte Abteilungswechsel (ein Job, der `sec_id` neu berechnet, wenn sich der zum Stichtag gültige Wert ändert).

## 5. Durchsetzung und Performance

**Wirksamer Zugriff (Snapshot):** `access_service.effective_access(gcs)` baut beim Mandantenwechsel einmalig `roles`, `apps`, Tabellen-ACL und Segmentlisten aus drei Quellen (Benutzersatz, `asy_rechte`, `msy_security`) und legt sie in der GCS-Session ab (Muster wie das Icon-Manifest; die GCS ist hier der passende Cache, weil die Daten benutzerbezogen sind).

| Stelle | Prüfung | Kosten je Anfrage |
|---|---|---|
| Startmenü / App-Menü | E1 + E2 im bestehenden Menüfilter | Mengenvergleich, kein DB-Zugriff |
| `ensure_frame_access` (bisher leer) | E3: Tabelle des Frames lesbar? | Set-Lookup |
| Dialog-/View-Endpunkte | eine gemeinsame Dependency `require_table_access(table, mode)` | Set-Lookup |
| `central_write_service` | E3 (Schreibmodus) + E4 (Segment alt/neu) | ein vorhandener Lesezugriff |
| `PdvmDatabase.get_all` / View-Service | E4 als SQL-Bedingung | ein indizierter Vergleich |
| Frame-Aktionen (`frame_action_service`) | Rollen aus dem Katalog statt Literale | unverändert |

- **Aktualität:** Rechteänderungen erhöhen eine Versionszahl (wie `invalidate_icon_cache`); die Session prüft sie höchstens alle 60 s. Kein Abmelden mehr nötig, kein Zugriff pro Anfrage auf die Datenbank.
- **Tabellen-ACL:** `msy_security` wird zur durchgesetzten Quelle. Entscheidung offen (Frage Q5): Standard „ohne Policy gesperrt“ (sicher, aber Pflegeaufwand) oder „ohne Policy erlaubt für angemeldete Mandantenbenutzer“ (bequem, aber offen).
- **Admin-Begrenzung (A5/B7):** Die View `asy_benutzer` erhält die Bedingung `daten @> {"MANDANTEN":{"LIST":["<mandant>"]}}` (vorhandener GIN-Index auf `daten`). Ein Schreib-Guard `asy_benutzer`/`asy_rechte` lässt `admin` nur Rollen aus `DELEGABLE_BY` und nur den eigenen Mandanten ändern; Systemrollen und `MANDANTEN.LIST` bleiben `superadmin` vorbehalten. Das schließt B7.
- **Rollenquelle (B1):** nur noch `PERMISSIONS.ROLES` (global) plus `asy_rechte.ROLES` (Mandant). `SETTINGS.MODE` und `SECURITY.ROLE(S)` entfallen als Rollenquelle.

## 6. Abwägung: Optimum und Performance

### 6.1 Durchsetzung auf Dialogebene (B6)

| Variante | Optimum (Sicherheit/Pflege) | Performance | Urteil |
|---|---|---|---|
| a) Dialog nur über Menü erreichbar (Menü-Erreichbarkeit aus den gefilterten Menüs ableiten) | Dialoge aus Dialogen (Auswahl, Elementeditoren) sind schwer abzubilden | gut | fragil |
| b) `ROLES` am Dialogsatz | explizit, aber doppelte Pflege neben dem Menü | sehr gut | Ergänzung für Sonderdialoge |
| c) **Tabellen-ACL** (E3) für alle Daten- und Dialogzugriffe | greift unabhängig vom Weg; Daten statt Code (`msy_security`) | sehr gut (Set-Lookup) | **Empfehlung**, plus b) bei Bedarf |

### 6.2 Ablage der Benutzerrechte je Mandant (A2/A5)

| Variante | Vorteile | Nachteile |
|---|---|---|
| A) alles in `asy_benutzer.MANDANTEN.<uid>` | keine neue Tabelle, ein Satz wird beim Login ohnehin geladen | ein Satz für alle Mandanten: der Guard muss Teilbäume trennen; Admin-Liste nur über JSON-Bedingung; Protokoll vermischt Mandanten |
| B) in `msy_security` der Mandanten-DB | Rechte wandern mit dem Mandanten (Sicherung, Löschen); gute Isolation | zwei Datenbanken pro Pflegevorgang; Superadmin-Sichten über alle Mandanten teuer |
| C) **Beziehungssatz `asy_rechte` (Benutzer × Mandant)** | klare Zugehörigkeit (Guard: `Mandant == Sitzung`), Direktzugriff über deterministische UID, einfache Listen (`WHERE mandant = …`), Superadmin-Sicht über alle Mandanten, ein Satz je Beziehung im Protokoll | neue Tabelle, Migration aus `PERMISSIONS.ROLES`, beim Löschen eines Mandanten Aufräumen (Regel 1.23 deckt das ab) |

Empfehlung: **C**; Performance gleichwertig (ein zusätzlicher Satz je Mandantenwechsel).

### 6.3 Datensatzzugriff (A7)

| Variante | Optimum | Performance | Urteil |
|---|---|---|---|
| R1 JSON-Bedingung auf dem Fachwert (z. B. Abteilung) | flexibel | **schlecht**: der Wert ist zeitabhängig (B11), nicht indizierbar | verworfen |
| R2 **`sec_id` = Segment, beim Speichern berechnet** | nutzt vorhandene Spalte und Index; Regel in Daten; einfacher Guard | sehr gut beim Lesen; Rechenaufwand beim Speichern; ein Segment je Satz; Zeitbezug nur „heute“ plus Nachführung | **Empfehlung** |
| R3 Verknüpfungstabelle Satz × Segment | mehrere Segmente je Satz | Join je Abfrage, doppelte Schreibwege | erst bei echtem Mehrfachbedarf |
| R4 `sec_ids uuid[]` mit GIN | mehrere Segmente, indizierbar | gut, aber ändert das Standardschema aller Tabellen | verworfen (Schemabruch) |
| R5 Filtern im Python-Code nach dem Laden | einfach | **schlecht** (lädt alles, Paging falsch) | verworfen |

Schlüsselfrage: Brauchen Sie mehrere Segmente je Person? Dann kommt ein zusammengesetztes Segment („A+B“ als eigener Satz) vor R3 in Frage.

## 7. Betroffene Regeln und Dokumente

- `ARCHITECTURE_RULES.md`: neue Regel 1.26 „Berechtigungen“; Abstimmung mit 1.1 (Gateway-Guards), 1.10 (Controlnamen), 1.13 (555/666 für neue Tabellen), 1.16–1.19 (Texte DE/EN, Freigabe), 1.23 (Mandant gelöscht), 2.2 (`roles` am Menü), 2.15/2.17 (Aktionsregister mit Rollen aus dem Katalog).
- `PDVM_LINEAR_SCHEMA_V1.md`: Beschreibung von `sec_id` als Segmentschlüssel.
- `MENU_SYSTEM.md`, `PDVM_GCS_SPEC_V1.md` (Zugriffs-Snapshot), `backend/SERVICE_ARCHITECTURE.md`, `backend/tools/README.md`.
- Neue Tests: Rollenauflösung, Delegation (Eskalation verhindern), Menü- und App-Filter, Tabellen-ACL, Segmentfilter und -Guard (jeweils mit `superadmin` als Ausnahme).

## 8. Umsetzungsplan (Phasen, Entwurf)

| Phase | Inhalt | Wirkung |
|---|---|---|
| 0 Absichern | Rollenquelle vereinheitlichen (B1), Guard für `asy_benutzer` (B7), Benutzerliste des Admins je Mandant | schließt Eskalation und Mandantenvermischung, kaum Datenmigration |
| 1 Rollen und Rechte | `sys_rollen`, `asy_rechte`, `access_service` mit Snapshot in der GCS, Migration aus `PERMISSIONS.ROLES` (Systemrollen bleiben, `admin`/`user` wandern in `asy_rechte`) | Grundlage für alles Weitere |
| 2 Anwendungen | `sys_anwendungsdaten`, `CONFIG.APPS` am Mandanten, Gesamt-Startmenü, Filter E1, `MEINEAPPS` ablösen | A1–A3 |
| 3 Durchsetzung | Tabellen-ACL aus `msy_security`, `ensure_frame_access`, Dependency für Dialog/View, Gateway-Guard (Schreibmodus) | schließt B6 |
| 4 Datensatzzugriff | Segmente, Zuordnungsregeln, `sec_id`-Berechnung im Gateway, SQL-Filter und Schreib-Guard, Pilot `tst_persondaten` | A7 |
| 5 Verwaltung | Dialoge für Rollen, Rechte je Mandant, Anwendungen, Segmente (nur mit den vorhandenen Controls, Regel 2.15) | Pflege ohne JSON-Editor |

## 9. Offene Fragen

1. **Superadmin und Mandantenfreigabe:** Soll `superadmin` auch gesperrte Anwendungen eines Mandanten sehen (Annahme: ja, „nie eingeschränkt“)?
2. **Admin je Mandant:** Gilt `admin` künftig nur im Mandanten, in dem er in `asy_rechte` steht? Darf ein `admin` weitere `admin` ernennen, oder nur `superadmin`?
3. **Rollen:** Sollen Mandanten **eigene Rollen** definieren dürfen (`msy_rollen`)? Brauchen wir Hierarchie (`IMPLIES`) oder bleiben Rollen flach? Bereinigung von `develop`/`developer` und `man_admin`?
4. **Menü:** Genügen Rollen am Menüpunkt, oder brauchen Sie Rechteschlüssel (z. B. „Gehälter sehen“) mit Zuordnung zu Rollen?
5. **Standard der Tabellen-ACL:** ohne Policy gesperrt oder erlaubt?
6. **Startmenü:** ein einziges Standard-Startmenü für alle Mandanten, oder je Mandant abweichend?
7. **`MEINEAPPS`:** darf der Menü-GUID je Benutzer entfallen (heute sind es dieselben Menüs), oder brauchen einzelne Benutzer abweichende Menüs?
8. **Datensatzzugriff:** (a) mehrere Abteilungen je Person? (b) Zeitbezug: darf ein Benutzer Sätze sehen, die zum Stichtag in einer fremden Abteilung lagen? (c) Lesen und Schreiben getrennt freigeben? (d) `sec_id IS NULL` für alle sichtbar oder gesperrt? (e) Erben abhängige Tabellen (Finanzdaten) das Segment der Person?
9. **Aktualität:** reicht „wirksam nach höchstens 60 Sekunden“ statt „nach Neuanmeldung“?
10. **Protokoll:** Sollen Rechteänderungen in die Änderungshistorie (`*_feld_aenderungshistorie`) mit Benutzer und Mandant?
11. **Migration:** Bestehende Benutzer (4 in der Entwicklung) werden einmalig überführt; gibt es produktive Daten, die vorher gesichert und geprüft werden müssen?
