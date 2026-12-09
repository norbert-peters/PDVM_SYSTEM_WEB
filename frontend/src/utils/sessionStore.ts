/**
 * Speicher der Anmeldung (Token, Mandant, Benutzer, Inaktivitaetswerte): gilt je Browser-Tab (`sessionStorage`).
 *
 * Jeder Tab ist eine eigene Sitzung aus Benutzer und Mandant; Inaktivitaet, Warnung und Abmeldung zaehlen je Tab. Mehrere
 * Tabs koennen mit verschiedenen Benutzern oder Mandanten parallel arbeiten, ohne sich gegenseitig zu beeinflussen.
 * Ein Neuladen im Tab behaelt die Sitzung, ein neuer Tab verlangt eine Anmeldung ("Tab duplizieren" uebernimmt sie).
 * Einstellungen ohne Sitzungsbezug (Sprache, Hell/Dunkel, Icon-Modus) bleiben im `localStorage`.
 */

// Schluessel der Sitzung eines Tabs. Bis zur Umstellung lagen sie im gemeinsamen localStorage; alte Werte wuerden sonst als
// Anmeldung verwaist bleiben, deshalb werden sie dort einmalig entfernt.
const SESSION_KEYS = ['token', 'mandant_id', 'currentMandant', 'user_data', 'mandanten', 'selectedMandant', 'idle_timeout', 'idle_warning', 'pdvm_last_activity']

if (typeof localStorage !== 'undefined') {
  SESSION_KEYS.forEach((key) => localStorage.removeItem(key))
}

export const sessionStore = {
  getItem: (key: string): string | null => sessionStorage.getItem(key),
  setItem: (key: string, value: string): void => sessionStorage.setItem(key, value),
  removeItem: (key: string): void => sessionStorage.removeItem(key),
  /** Beendet die Sitzung dieses Tabs lokal (z. B. nach 401): alle Anmeldedaten entfallen */
  clear: (): void => SESSION_KEYS.forEach((key) => sessionStorage.removeItem(key)),
}
