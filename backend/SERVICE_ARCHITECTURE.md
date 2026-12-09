# Backend-Komponenten (Service-Architektur)

Überblick über die Bausteine des Backends und ihre Zuständigkeiten. Die **verbindlichen Regeln** stehen ausschließlich in [ARCHITECTURE_RULES.md](../ARCHITECTURE_RULES.md); dieses Dokument beschreibt nur den Ist-Stand. Bei Widerspruch gilt `ARCHITECTURE_RULES.md`.

## Schichten

```
Router (app/api)            kein SQL, kein asyncpg (Regel 1.1)
   │
Services (app/core/*_service.py, Central-Klassen)
   │   Lesen:      PdvmDatabase (pdvm_datenbank.py)
   │   Schreiben:  central_write_service
   │
Verbindungen: DatabasePool (auth) · ConnectionManager (Mandanten) · PoolRegistry (geteilte Pools)
   │
PostgreSQL: auth · system · Mandanten-DBs
```

`backend/test_architecture_guard.py` prüft die Schichtregeln statisch (Router ohne SQL, Schreiben nur über den Gateway).

## Datenbankzugriff

| Baustein | Datei | Aufgabe |
|---|---|---|
| `DatabasePool`, `resolve_db_name_by_prefix` | `core/database.py` | Pool der AUTH-DB (`DATABASE_URL_AUTH`); Routing Tabellenpräfix → Datenbank (`asy_`→auth, `sys_`/`dev_`→system, `msy_` und App-Präfixe→mandant, Regel 1.7a) |
| `ConnectionManager` | `core/connection_manager.py` | Verbindungsparameter aller weiteren Datenbanken aus `asy_mandanten` (Regel 1.2): Adressen je Mandanten-DB und System-DB, Zugangsdaten über `resolve_mandant_connections` |
| Credential-Store | `core/credential_store.py` | `get_credential(name)`: Zugangsdaten weiterer Server aus `PDVM_DB_CREDENTIALS` (austauschbar gegen einen Secret-Store); Passwörter stehen nie in `asy_mandanten` |
| `PoolRegistry` | `core/pool_registry.py` | Gemeinsam genutzte asyncpg-Pools (Verbindungsaufbau kostet ca. 150 ms); GCS-Sessions teilen Pools und schließen sie beim Logout nicht |
| `PdvmDatabase` | `core/pdvm_datenbank.py` | Zentraler Lesezugriff auf alle PDVM-Tabellen, Routing nach Tabellenname, Tabellennamen-Validierung |
| `central_write_service` | `core/central_write_service.py` | Einziger Schreibpfad (`create_record_central`, `update_record_central`, `delete_record_central`) inkl. Actor-Kontext aus der GCS-Session |
| `PdvmCentralDatabase` | `core/pdvm_central_datenbank.py` | Business-Schicht für einen Datensatz: `.load()`, `get_value`/`set_value`, Historie und Stichtag |
| `PdvmCentralSystemsteuerung` (GCS) | `core/pdvm_central_systemsteuerung.py` | Sitzungskontext je Benutzer und Mandant: Pools, Stichtag, Benutzer-/Mandanteneinstellungen (`msy_systemsteuerung`, `msy_anwendungsdaten`, `msy_layout`); Spezifikation: `docs/specs/PDVM_GCS_SPEC_V1.md` |
| `pdvm_table_schema`, `pdvm_mandant_provisioning`, `mandant_setup_service`, `mandant_access` | `core/` | Standard-Tabellenstruktur, Anlage der Mandantentabellen, Mandant anlegen (`create_mandant`: Satz, Zuweisung, Datenbank; Aktion `mandant.setup`), Mandanten-Zulassung eines Benutzers (`MANDANTEN.LIST`, Login/Wahl/Listen) |
| `mandant_delete_service`, `mandant_tombstone` | `core/` | Mandant löschen (Aktion `mandant.delete`: `pg_dump`-Sicherung nach `database/backups/mandant_geloescht/` bzw. `MANDANT_DELETE_BACKUP_DIR`, `DROP DATABASE`, Benutzerzuordnungen entfernen, `gilt_bis` = `created_at`); `mandant_tombstone` erkennt den Löschmarker und filtert ihn stichtagsunabhängig aus allen Lesepfaden von `asy_mandanten` |
| `PdvmDateTime` | `core/pdvm_datetime.py` | Einzige Umrechnung zwischen Python-/JS-Datum und dem PDVM-Format `YYYYDDD.FRACTION` (Regel 1.9) |

Sonderpfade (dokumentierte Ausnahmen in Regel 1.1/1.13):
- `asy_benutzer` hat die Zusatzspalten `benutzer` und `passwort`: `user_manager.py` (`UserManager`) und `pdvm_central_benutzer.py`.
- `MandantDataManager` (`data_managers.py`) pflegt `asy_mandanten` über `PdvmDatabaseService` (`pdvm_database.py`, generischer CRUD-Service). `PersonDataManager` wird im Backend nicht mehr verwendet.

## Fachliche Services

| Bereich | Dateien |
|---|---|
| Dialoge | `dialog_service.py`, `dialog_frame_helpers.py`, `dialog_runtime_config.py`, `dialog_create_helpers.py`, `dialog_api_helpers.py`, `dialog_info.py` |
| Frame-Runtime (Masken ohne Dialog) | `frame_runtime_service.py` (Frame + Controls als ein Modell, Cache; Typ `password_input` nur in `public_form`-Frames), `public_frame_service.py` (öffentliche Login-Frames ohne Token: Allowlist, Typmenge), `rate_limit.py` (Begrenzung je Schlüssel im Speicher), `frame_action_service.py` (Aktionsregister für Controls `action`/`info`: Rollen, Parameter, Zustände, Regel 2.17), `mandant_record_rules.py` (Regeln der Mandanten-Neuanlage), `immutable_fields_service.py` (Sperre unveränderlicher Felder im Schreibpfad) |
| Zugangsdaten | `credential_store.py` (`.env` + entschlüsselter Cache), `credential_service.py` (Tabelle `asy_credentials`, setzen/Status), `secret_box.py` (Fernet, `PDVM_SECRET_KEY`) |
| Textvorlagen | `text_template_service.py` (Auswahl nach Schlüssel/aktiv/freigegebener Sprache, Rendern inkl. HTML, Prüfen, Schreib-Guard mit Rollen und Freigabelogik, Kopie), siehe [PDVM_TEXTVORLAGEN_SPEC_V1.md](../docs/specs/PDVM_TEXTVORLAGEN_SPEC_V1.md) |
| Neuanlage (Draft) | `workflow_draft_service.py`, `workflow_draft_access.py` |
| Hilfe und Tooltips | `help_service.py` (Cache, Auflösen, Pflegen, Gateway-Guards), `help_records.py` (UID-Schema, Entwurf/Freigabe, Zusammensetzen ersetzen/ergänzen), `help_blocks.py` (Blockprüfung), `help_images.py` (Bilder), `help_visibility.py` (Ziele, Sichtbarkeit), `help_policy.py` (liest `config/help_policy_v1.json`), siehe [PDVM_HILFE_TOOLTIPS_SPEC_V1.md](../docs/specs/PDVM_HILFE_TOOLTIPS_SPEC_V1.md) |
| Icons | `icon_service.py` (Stand aus `sys_icons`: Manifest, Bundle, Dateien, Katalog, erzeugte App-SVGs; Modul-Cache; Schreib-Guard `superadmin`, Upload), `icon_files.py` (SVG-Bereinigung, PNG-Prüfung), `icon_records.py` (Satzformen, Hash, Strukturprüfung), `icon_compose.py` (App-Icon aus Master, Buchstabe und Farben, deterministisch), siehe [PDVM_ICONS_SPEC_V1.md](../docs/specs/PDVM_ICONS_SPEC_V1.md) |
| Views | `view_service.py`, `view_matrix_service.py`, `view_state_service.py`, `view_table_state_service.py` |
| Control Dictionary | `control_dict_service.py`, `control_template_service.py`, `control_runtime_service.py` |
| Menü, Dropdowns, Systemdaten | `menu_editor_service.py`, `dropdown_service.py`, `systemdaten_service.py` |
| Theming | `theme_service.py`, `theme_schema.py`, `theme_color.py`, `layout_schema.py` |
| Mandanten | `mandant_db_provisioning_service.py`, `mandant_db_maintenance.py`, `db_admin_service.py` |
| Benutzer und Mail | `password_reset_service.py`, `email_service.py`, `security.py` (Rollenquelle: Systemrollen in `PERMISSIONS.ROLES`, Mandantenrollen aus dem Zugriffs-Snapshot; `session_roles`, `get_current_user` ersetzt die Token-Rollen), `user_access.py` (Zugriff auf Benutzersätze: admin nur Benutzer des angemeldeten Mandanten, Rollen und Mandantenzuordnung nur superadmin; neue Benutzer ohne Passwort; Prüfungen im zentralen Schreibweg, Dialog, View und `/api/tables`), `access_errors.py` (`AccessDeniedError` → 403 über `error_handlers`) |
| Berechtigungen | `access_records.py` (Satzformen und Prüfung: `sys_rechte`, `sys_rollen`, `sys_dimensionen`, `sys_zugriffsprofile`, `msy_security`-Profile, `asy_rechte`), `access_service.py` (Rollen-/Rechtekatalog mit Cache, wirksamer Zugriff `AccessSnapshot` in `gcs.access`, 60-s-Gültigkeit und `invalidate_access`, Kopie der Profilvorlagen in den Mandanten), `access_guard.py` (Schreib-Guard am Gateway: Katalog nur superadmin, `asy_rechte` und Profile durch den admin des Mandanten mit Delegations- und Eigenrechtegrenze, letzter admin), Anwendungskatalog `sys_anwendungen` mit Auflösung (`load_applications`, `resolve_applications`; Snapshot-Felder `apps`, `app_menus`, `start_menu`, `app_available()`) und Menüfilter in `api/menu.py` (kein `MEINEAPPS` mehr), Tabellenprüfung E3 (`require_table`, `table_decision`, `table_level`, `effective_table_level`, Audit-Protokoll `record_violation`/`audit_entries`, Snapshot-Felder `table_rights`, `catalog_active`; Aufrufer: `api/tables.py`, `api/lookups.py`, `dialog_service`, `view_service`, `frame_runtime_service.ensure_frame_access`) und Menürechte `right`/`level` (`filter_menu_group_by_rights` in `api/menu.py`), Datenbereiche (Phase 4: `access_index.py` Index `msy_zugriff` mit Zeitreihen, Plan, Pflege und Neuaufbau; `access_data.py` Lesebedingung zum Stichtag, Einzelsatzprüfung und Schreib-Guard mit Versetzung; Hooks im Gateway, Aufrufer: Dialog-/View-Dienst, `/api/tables`, `/api/lookups`), `mandant_member_service.py` (Mitglieder auflisten, per E-Mail hinzufügen, Rollen/Profile setzen) |
| Releases, Import, Historie | `release_service.py`, `import_data_service.py`, `feld_aenderungshistorie_service.py` |
| Fehler und I18N | `error_handlers.py`, `i18n_policy.py` |

## API-Router

Registriert in `app/main.py`:

| Präfix | Router |
|---|---|
| `/api/auth` | `auth.py` |
| `/api/mandanten`, `/api/admin` | `mandanten.py`, `admin.py` |
| `/api/gcs` | `gcs.py` |
| `/api/tables`, `/api/lookups`, `/api/systemdaten` | `tables.py`, `lookups.py`, `systemdaten.py` |
| `/api/menu`, `/api/menu-editor` | `menu.py` (`GET /start`, `/app/{name}` mit `language`: setzt `tooltip` jedes Eintrags aus den Tooltiptabellen, `attach_tooltips`), `menu_editor.py` |
| `/api/views`, `/api/dialogs`, `/api/workflow-drafts` | `views.py`, `dialogs.py`, `workflow_drafts.py` |
| `/api/frames` | `frames.py` (`GET /{uid}/runtime?language=`, mit und ohne GCS-Session; liefert Dropdown-Optionen aus `sys_dropdowndaten` und mit Sitzung den Tooltip der Aktionsfelder) |
| `/api/frame-actions` | `frame_actions.py` (`POST /{id}/run` führt eine Aktion aus, `POST /state` liefert Rechte und Zustände je Satz; Register und Prüfung in `frame_action_service.py`, Regel 2.17) |
| `/api/public` | `public_frames.py` (`GET /login-frames`, ohne Token: die drei Login-Frames; Allowlist, Typprüfung und Laden in `public_frame_service.py`, Begrenzung je IP über `rate_limit.py`, Regel 2.15) |
| `/api/credentials` | `credentials.py` (Zugangsdaten setzen/Status, nur Admin, write-only) |
| `/api/help` | `help.py` (`GET /{Typ}/{UID}` aufgelöste Hilfe, `/edit` Pflegedaten, `GET /tooltips` gebündelt, `GET /coverage` Bericht für die Pflege, `GET /toc`, `/search`, `/fields/{dialog|frame}/{UID}` Anwendungshilfe (`help_toc.py`); `PUT /{scope}/{Typ}/{UID}` Entwurf, `POST …/approve` Freigabe, `DELETE /mandant/…` Zurücksetzen, `PUT /tooltip/…`; `POST /image` Bild hochladen, `GET /image/{UID}` Bild ausliefern; angemeldet, Pflege nur mit `sys_hilfe`/`man_hilfe`; Logik in `help_service.py`, Regel 1.27) |
| `/api/icons` | `icons.py` (`GET /manifest`, `/bundle/{hash}.json`, `/file/{hash}`, `/app/{key}.svg` ohne Token, inhaltsadressiert gecacht, Begrenzung je IP; `GET /catalog` angemeldet; `POST /upload` nur `superadmin`; Logik in `icon_service.py`, Regel 1.25) |
| `/api/access` | `access.py` (`GET /me` wirksame Rollen/Rechte der Sitzung, `GET /rights` Rechtekatalog, `GET /catalog/{quelle}` Auswahllisten der Berechtigungs-Controls (`access_catalog`), `GET /audit` Verstöße (nur superadmin), `GET /members`, `POST /members/add` per E-Mail, `PUT /members/{uid}` Mandantenrollen und Profile; Recht `admin.benutzer`; Logik in `mandant_member_service.py`, Regel 1.26) |
| `/api/control`, `/api/import`, `/api/releases` | `control_dict.py`, `import_data.py`, `releases.py` |
| `/api/layout` | `layout.py` (Theming inkl. `preferences/theme` und `preferences/icon`, siehe [THEMING_SYSTEM.md](../docs/specs/THEMING_SYSTEM.md)) |

## Typischer Ablauf

```python
# Lesen im Service/Router: Pools kommen aus der GCS-Session
db = PdvmDatabase("sys_menudaten", system_pool=gcs._system_pool, mandant_pool=gcs._mandant_pool)
row = await db.get_by_uid(uid)

# Schreiben: ausschließlich über den Gateway
await update_record_central(...)   # app/core/central_write_service.py
```

Fachlogik auf Datensatzebene (Defaults, Historie, Stichtag) läuft über `PdvmCentralDatabase.load(...)` (Regel 1.3), nie über direkte JSON-Zugriffe auf `row["daten"]`.

## Betrieb und Tests

- Starten: [SYSTEM_STARTUP_GUIDE.md](../SYSTEM_STARTUP_GUIDE.md)
- Tests: `..\.venv\Scripts\python.exe -m pytest` aus `backend/`
- Werkzeuge (Audit, Seeder, Migrationen): [tools/README.md](./tools/README.md)
- Datenbanken und Routing im Überblick: [README.md](../README.md)
