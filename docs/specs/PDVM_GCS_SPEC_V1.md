# PDVM GCS (Global Configuration System) V1

Status: Ist-Stand-Spezifikation, abgeleitet aus dem Code (Stand 2026-11-24). Verbindliche Regeln stehen in `ARCHITECTURE_RULES.md` (1.1, 1.14); dieses Dokument beschreibt Aufbau, Lebenszyklus und Schnittstellen der GCS.

Quellen:
- `backend/app/core/pdvm_central_systemsteuerung.py` (Klasse `PdvmCentralSystemsteuerung`, Session-Store)
- `backend/app/api/gcs.py` (REST-API `/api/gcs`)
- `backend/test_gcs_systemsteuerung_storage_path.py` (Regressionstest Speicherpfad)

## 1. Ziel

Die GCS ist der **Sitzungskontext je Anmeldung** (Benutzer + Mandant). Sie bündelt:

- die gemeinsam genutzten DB-Pools (System- und Mandanten-Datenbank),
- den **Stichtag** des Benutzers,
- Benutzereinstellungen (`msy_systemsteuerung`) und Mandanteneinstellungen (`msy_anwendungsdaten`),
- Benutzer- und Mandantendaten aus dem Login (read-only),
- das aufgelöste Theme (`msy_layout`, siehe `THEMING_SYSTEM.md`),
- Session-Caches (Views, Dropdowns, Control-Dictionary),
- die Inaktivitätsüberwachung (Idle-Timeout).

Services und Router beziehen Pools, Stichtag und Actor-Kontext aus der GCS-Session, nicht aus eigenen Verbindungen (Regel 1.1).

## 2. Session-Lebenszyklus

Der Session-Store ist ein prozessweites In-Memory-Dict `_gcs_sessions` (Key = JWT-Token). Er überlebt keinen Neustart des Backends; nach einem Neustart ist eine erneute Mandantenauswahl nötig.

| Phase | Funktion | Auslöser |
|---|---|---|
| Anlegen | `create_gcs_session(...)` | `POST /api/mandanten/select` (`api/mandanten.py`) |
| Lesen | `get_gcs_session(token)` | jeder Request, der die GCS braucht (`touch()` verlängert die Aktivität) |
| Token-Wechsel | `rotate_gcs_session_token(old, new)` | `POST /api/auth/keep-alive` (Sliding Session, neues JWT) |
| Schließen | `close_gcs_session(token)` | `POST /api/auth/logout`, Idle-Ablauf |
| Mandant-Sperre | `close_sessions_of_mandant(mandant_guid)` | Löschen eines Mandanten (`mandant_delete_service`) |

Ablauf `create_gcs_session`:

1. Pools über `PoolRegistry.get_pool` holen (je URL einmal pro Prozess, parallel für System- und Mandanten-DB).
2. GUIDs normalisieren (ungültig → `ValueError`), vorhandene Session mit gleichem Token zuvor schließen.
3. Instanz bilden, `initialize_from_db()` (linear, kein paralleles Init), Idle-Konfiguration setzen, `touch()`, im Store ablegen.

Pools: `close_gcs_session` schließt **keine** geteilten Pools (`PoolRegistry.is_shared`); nur nicht registrierte Pools werden geschlossen. Beim Prozess-Ende räumt `PoolRegistry.close_all` auf.

## 3. Instanzen der GCS

Jede Instanz ist ein `PdvmCentralDatabase` (Desktop-Pattern).

| Attribut | Tabelle | Zugriff | Datenherkunft |
|---|---|---|---|
| `benutzer` | `asy_benutzer` | read-only (`no_save`) | `user_data` aus dem Login |
| `mandant` | `asy_mandanten` | read-only (`no_save`) | `mandant_data` aus dem Login |
| `systemsteuerung` | `msy_systemsteuerung` | lesen/schreiben | Zeile mit `link_uid = user_guid` |
| `anwendungsdaten` | `msy_anwendungsdaten` | lesen/schreiben | Zeile mit `link_uid = mandant_guid` |
| `layout` | `msy_layout` | read-only | Theme-Paket des Mandanten (`CONFIG.THEME_GUID`) |

Weitere Felder: `user_guid`, `mandant_guid`, `stichtag`, `actor_ip`, `layout_packages` (freigegebene Pakete), `layout_overlay` (Mandanten-Overlay), `_system_pool`, `_mandant_pool`.

## 4. Initialisierung (`initialize_from_db`)

1. **`msy_systemsteuerung`**: Zeile per `link_uid = user_guid` lesen. Fehlt sie, wird sie mit neuer Row-UID und Default `THEME_MODE = "light"` über `create_record_central` angelegt.
2. **Stichtag**: aus `msy_systemsteuerung` (Gruppe `user_guid`, Feld `STICHTAG`) lesen und auf alle Instanzen anwenden. Fehlt er, wird der aktuelle PDVM-Zeitpunkt gesetzt und gespeichert.
3. **`msy_anwendungsdaten`**: Zeile per `link_uid = mandant_guid` lesen; fehlt sie, mit `CONFIG.THEME_GUID = ""` anlegen.
4. **Layout**: Theme-GUID aus `mandant.CONFIG.THEME_GUID`; Paket aus `msy_layout` laden, bei Fehlen einmalig aus `sys_layout` in `msy_layout` übernehmen (Self-Heal). Danach Mandanten-Overlay laden (`msy_layout`-Zeile mit `link_uid = mandant_guid` und `ROOT.LAYER = "OVERLAY"`) und weitere freigegebene Pakete (`_load_extra_layout_packages`).
5. **Control-Template-Cache**: `sys_control_dict` Satz `5555…` nicht-persistent in die Session laden (`preload_control_template_cache`).

### Link-UID-Regel (ARCHITECTURE_RULES 1.14)

- `uid` ist reine Row-ID, die fachliche Identität liegt in `link_uid`.
- Ist beim Lesen `uid == link_uid` (Altbestand), wird die Zeile per `rekey_uid` auf eine neue `uid` umgestellt (`_ensure_row_identity_via_link_uid`); `link_uid` bleibt stabil.
- Reservierte Basissätze (000/555/666) werden dabei nie umgeschlüsselt.

## 5. Werte-API der Instanz

Daten liegen als **Gruppe → Feld → Wert** (PDVM-Struktur mit Stichtag-Historie, `ab_zeit`).

| Methode | Zweck |
|---|---|
| `get_value(gruppe, feld, ab_zeit=None)` → `(wert, ab_zeit)` | delegiert an `systemsteuerung`; Default-`ab_zeit` = Stichtag |
| `set_value(gruppe, feld, wert, ab_zeit=None)` | setzt im Speicher |
| `save_all_values(actor_user_uid=None, actor_ip=None)` | persistiert `systemsteuerung` (Actor-Default: `user_guid`, IP aus dem Request) |
| `delete_value(gruppe, feld)` → `bool` | entfernt das Feld inkl. Historie und speichert; `False`, wenn es nicht existiert |
| `set_request_context(actor_ip)` | Client-IP für nachfolgende Saves (von `get_gcs_instance` je Request gesetzt) |

Schreiben läuft über `central_write_service` (Regel 1.1); die GCS schreibt nie direkt per SQL.

### Spezialisierte Zugriffe (Gruppe in `msy_systemsteuerung`)

| Methode | Gruppe / Feld | Default |
|---|---|---|
| `get_stichtag` / `set_stichtag` | `<user_guid>` / `STICHTAG` | aktuell (PDVM-Zeit); Setzen synchronisiert alle Instanzen |
| `get_menu_toggle` / `set_menu_toggle` | `<menu_guid>` / `toggle_menu` | `1` |
| `get_menu_visible` / `set_menu_visible` | `<menu_guid>` / `menu_visible` | `True` |
| `get_view_controls` / `set_view_controls` | `<view_guid>` / `controls` | `None` |
| `get_view_table_state` / `set_view_table_state` | `<view_guid>` / `table_state` | `None` |
| `get_edit_value` / `set_edit_value` / `clear_edit_data` | `EDIT` / frei | temporär (siehe 5.1) |
| `get_expert_mode` / `set_expert_mode` | `asy_benutzer.SETTINGS.EXPERT_MODE`, Legacy `<user_guid>` / `EXPERT_MODE` | `False` |

Die View-Einstellungen sind in `PDVM_VIEW_SPEC.md` (Abschnitt 2.3) beschrieben.

### 5.1 EDIT-Gruppe

Die Gruppe `EDIT` liegt in den Daten der `systemsteuerung`-Instanz und ist als temporärer Arbeitsbereich gedacht; `clear_edit_data()` entfernt sie. Da sie Teil von `systemsteuerung.data` ist, würde ein `save_all_values()` sie mit persistieren. Die Methoden werden im Backend derzeit nicht aufgerufen.

### 5.2 Expert-Mode

`set_expert_mode` schreibt nur in die Session-Daten (`benutzer.data.SETTINGS.EXPERT_MODE`) und in das Legacy-Feld in `msy_systemsteuerung`. `asy_benutzer` selbst wird dadurch nicht gespeichert (`no_save`).

## 6. Theme-Funktionen

Details: `THEMING_SYSTEM.md`. Die GCS stellt bereit:

- `resolve_active_theme(mode)`, `get_user_theme_mode`, `get_user_theme_group`
- `get_theme_editor_state(scope, package_guid)`, `list_available_theme_packages`, `fetch_theme_package`, `reload_layout_packages`
- Speichern: `save_user_theme_settings` (Benutzer: `THEME_MODE`, `THEME_VARIANT_LIGHT/DARK` in `msy_systemsteuerung`), `save_mandant_theme_config` (Paket/Variante in `asy_mandanten.CONFIG`), `save_mandant_theme_overlay` (Overlay in `msy_layout`).
- Icon-Variante: `ICON_MODE` (`auto`/`light`/`dark`, Standard `auto`) steht wie `THEME_MODE` in `msy_systemsteuerung` (Gruppe = Benutzer-GUID); `get_user_icon_mode()` liest ihn, `resolve_active_theme` liefert ihn als `icon_mode`, `POST /api/layout/preferences/icon` speichert ihn (siehe `PDVM_ICONS_SPEC_V1.md`). Der Icon-Katalog selbst liegt nicht in der GCS.

Rangfolge der Variante: Benutzer (`msy_systemsteuerung`) → Mandant (`asy_mandanten.CONFIG`) → Modus-Name. Layout-Endpunkte liegen unter `/api/layout` (`api/layout.py`).

## 7. Session-Caches

Alle Caches leben nur in der Session (kein Persistieren, Ende mit Logout/Idle):

| Cache | Zweck | Nutzer |
|---|---|---|
| `_view_base_rows_cache` | DB-Rohzeilen je View, damit ein Stichtag-Wechsel nicht neu liest | `view_service` |
| `_pdvm_table_cache` | Tabellen-Cache (Rohzeilen je UID, Delta-Refresh über `modified_at`) | `view_service` |
| `_view_matrix_result_cache` | UID-Reihenfolge und Gruppen-Meta je View-State | `view_matrix_service` |
| `_pdvm_dropdown_cache` | Datensätze aus `sys_dropdowndaten` je Tabelle/UID/Sprache | `dropdown_service` |
| `_control_template_555_cache` | Template 555 aus `sys_control_dict` (`get_control_template_555_cache()` liefert eine Kopie) | `control_dict_service` |
| `_pdvm_control_dict_cache` (+ Statistik) | aufgelöste Control-Listen je Tabelle/Edit-Typ/Frame | `control_dict_service` |
| `access` (`AccessSnapshot`) | wirksamer Zugriff der Sitzung: Rollen (System + Mandant), Rechte je Stufe, Profil-Berechtigungen, `ACCESS_MODE`, verfügbare Anwendungen (`apps`, `app_menus`) und Startmenü (`start_menu`), Zuordnung Tabelle → Recht (`table_rights`), Rechte allein aus Rollen (`role_rights`) und Dimensionen je Tabelle (`table_dimensions`, Datenbereiche); gebildet bei der Mandantenwahl, höchstens 60 s alt, Neubildung nach jeder Änderung an Rollen, Rechten, Profilen oder Benutzerrechten (`invalidate_access`) | `access_service`, `security.session_roles`, `GET /api/access/me` |

Der Stichtag-Wechsel invalidiert aktuell keine Caches; es werden nur Rohdaten gecacht, abgeleitete Ergebnisse sind stichtagsabhängig und müssen vom Nutzer des Caches projiziert werden.

## 8. Idle-Management

- Konfiguration aus dem Mandanten: `ROOT.IDLE_TIMEOUT` und `ROOT.IDLE_WARNING` (Sekunden; Werte `<= 0` oder ungültig = deaktiviert).
- `touch()` setzt `_last_activity_ts` (jeder `get_gcs_session`-Zugriff und `POST /api/auth/keep-alive`).
- `is_idle_expired()`: `now - last >= timeout`. `get_gcs_session` schließt abgelaufene Sessions (`close_gcs_session` als Task) und liefert `None`.
- `get_idle_status()` liefert `idle_timeout`, `idle_warning`, `last_activity`, `idle_remaining` (wird von `keep-alive` zurückgegeben).
- Sliding Session: `keep-alive` erneuert das JWT und verschiebt die Session per `rotate_gcs_session_token` auf den neuen Token.

## 9. REST-API `/api/gcs`

Alle Endpunkte hängen an `get_gcs_instance`: JWT prüfen → Token → `get_gcs_session`. Fehler: `401` ohne Token, `404` ohne GCS-Session („Bitte Mandant auswählen“).

| Methode / Pfad | Funktion |
|---|---|
| `GET /value?gruppe=&feld=` | Wert lesen (`404`, wenn nicht vorhanden) |
| `POST /value` (`gruppe`, `feld`, `value`) | Wert setzen und speichern |
| `DELETE /api/gcs/value?gruppe=&feld=` | Feld (inkl. Historie) löschen und speichern; `404`, wenn nicht vorhanden |
| `GET /menu/toggle/{menu_guid}` | `toggle_menu` lesen |
| `POST /menu/toggle/{menu_guid}?toggle=` | `toggle_menu` setzen und speichern |
| `GET /stichtag` | `{stichtag, iso, display}` |
| `POST /stichtag` | Stichtag setzen (Body `stichtag` als PDVM-Float oder `iso`; Legacy: Query `stichtag`); `400` bei ungültiger Eingabe |
| `POST /save` | `save_all_values()` |

Weitere Endpunkte, die die GCS-Session verwenden (Auswahl): `/api/auth/keep-alive`, `/api/auth/logout`, `/api/layout/*`, `/api/views`, `/api/dialogs`, `/api/frames/{uid}/runtime` (auch ohne GCS), `/api/tables`, `/api/lookups`, `/api/menu-editor`, `/api/releases`, `/api/systemdaten`, `/api/import`.

## 10. Regeln für Entwickler

- GCS-Daten nur über `get_gcs_session(token)` beziehen; keine eigene Session-Verwaltung und keine eigenen Pools in Routern oder Services.
- Neue Benutzereinstellungen als Gruppe/Feld in `msy_systemsteuerung`, neue Mandanteneinstellungen in `msy_anwendungsdaten`; keine neuen Tabellen für Einstellungen ohne Abstimmung.
- `msy_systemsteuerung` wird über `link_uid = user_guid`, `msy_anwendungsdaten` über `link_uid = mandant_guid` gelesen/geschrieben (Regel 1.14). Bei Migrationen dürfen `uid`-Werte neu vergeben werden, `link_uid` bleibt stabil.
- Neue Session-Caches als Attribut der GCS anlegen und hier in Abschnitt 7 dokumentieren.
- Neue Pool-Nutzung über `PoolRegistry`; Sessions schließen geteilte Pools nicht.
- Theme-Zusammenhänge (Pakete, Overlay, Kontrast) in `THEMING_SYSTEM.md` pflegen.

## 11. Bekannte Lücken (offen)

| Punkt | Beschreibung |
|---|---|
| `get_gcs()` | Liefert „die erste verfügbare Session“ (MVP, `TODO` im Code); bei mehreren Benutzern nicht eindeutig. Router sollen `get_gcs_session(token)` verwenden |
| Session-Store | In-Memory pro Prozess; bei mehreren Worker-Prozessen nicht teilbar (derzeit ein Prozess) |
| `get_stichtag`-Kommentar | Code-Kommentare nennen noch `sys_systemsteuerung`; kanonisch ist `msy_systemsteuerung` |
| Stichtag-Cache | `set_stichtag` invalidiert keine Caches (Abschnitt 7) |

## 12. Tests

- `backend/test_gcs_systemsteuerung_storage_path.py`: Regression, dass die GCS Benutzereinstellungen über `msy_systemsteuerung` führt und `save_all_values` delegiert.
- Architekturgrenzen (kein SQL in Routern, Schreiben über `central_write_service`): `backend/test_architecture_guard.py`.
