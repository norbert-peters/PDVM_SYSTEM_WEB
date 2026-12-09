/**
 * Menu API Service
 * Lädt Menüs über Backend API
 */

import axios from 'axios';
import { uiLanguage } from '../i18n/uiLanguage';
import { sessionStore } from '../utils/sessionStore';

const API_URL = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/+$/, '');

export interface MenuItem {
  guid?: string;
  type: 'BUTTON' | 'SUBMENU' | 'SEPARATOR' | 'SPACER';
  label: string;
  icon: string | null;
  /** Farbschema (Schluessel) fuer Glyphen, siehe PDVM_ICONS_SPEC_V1 */
  icon_color?: string | null;
  tooltip: string | null;
  enabled: boolean;
  visible: boolean;
  sort_order: number;
  parent_guid: string | null;
  template_guid: string | null;
  command: {
    handler: string;
    params: Record<string, any>;
  } | null;
}

export interface MenuGroup {
  [itemGuid: string]: MenuItem;
}

export interface MenuData {
  ROOT?: {
    NAME?: string;
    GRUND?: string;
    VERTIKAL?: string;
    [key: string]: any;
  };
  GRUND?: MenuGroup;
  VERTIKAL?: MenuGroup;
  [key: string]: any;
}

export interface MenuResponse {
  uid: string;
  name: string;
  menu_data: MenuData;
  error?: string;
  message?: string;
}

export type MenuType = 'start' | 'app'

/** Sprache der Tooltips (Hilfesprachen: `DE-DE`, `EN-US`) */
function tooltipLanguage(): string {
  return uiLanguage() === 'en' ? 'EN-US' : 'DE-DE'
}

export interface LastNavigationState {
  menu_type: MenuType
  app_name?: string | null
  command?: { handler: string; params: Record<string, any> } | null
  updated_at?: string | null
}

export interface MenuToggleResponse {
  menu_guid: string
  toggle: number
}

/**
 * Lädt das Startmenü des Users
 */
export async function loadStartMenu(): Promise<MenuResponse> {
  const token = sessionStore.getItem('token');
  
  if (!token) {
    throw new Error('Nicht angemeldet');
  }
  
  const response = await axios.get<MenuResponse>(
    `${API_URL}/menu/start`,
    {
      params: { language: tooltipLanguage() },
      headers: {
        'Authorization': `Bearer ${token}`
      }
    }
  );
  
  return response.data;
}

/**
 * Lädt ein App-Menü (z.B. PERSONALWESEN, ADMINISTRATION)
 */
export async function loadAppMenu(appName: string): Promise<MenuResponse> {
  const token = sessionStore.getItem('token');
  
  if (!token) {
    throw new Error('Nicht angemeldet');
  }
  
  const response = await axios.get<MenuResponse>(
    `${API_URL}/menu/app/${appName}`,
    {
      params: { language: tooltipLanguage() },
      headers: {
        'Authorization': `Bearer ${token}`
      }
    }
  );
  
  return response.data;
}

/**
 * Logout - Beendet Session
 */
export async function logout(): Promise<void> {
  const token = sessionStore.getItem('token');
  
  if (!token) {
    return;
  }
  
  try {
    await axios.post(
      `${API_URL}/auth/logout`,
      {},
      {
        headers: {
          'Authorization': `Bearer ${token}`
        }
      }
    );
  } finally {
    // Anmeldedaten dieses Tabs immer löschen, auch bei Fehler
    sessionStore.clear();
  }
}

export async function getLastNavigation(): Promise<LastNavigationState> {
  const token = sessionStore.getItem('token');
  if (!token) throw new Error('Nicht angemeldet');

  const response = await axios.get<LastNavigationState>(`${API_URL}/menu/last-navigation`, {
    headers: { Authorization: `Bearer ${token}` },
  })
  return response.data
}

export async function putLastNavigation(payload: LastNavigationState): Promise<LastNavigationState> {
  const token = sessionStore.getItem('token');
  if (!token) throw new Error('Nicht angemeldet');

  const response = await axios.put<LastNavigationState>(`${API_URL}/menu/last-navigation`, payload, {
    headers: { Authorization: `Bearer ${token}` },
  })
  return response.data
}

export async function getMenuToggleState(menuGuid: string): Promise<MenuToggleResponse> {
  const token = sessionStore.getItem('token');
  if (!token) throw new Error('Nicht angemeldet');

  const response = await axios.get<MenuToggleResponse>(`${API_URL}/gcs/menu/toggle/${encodeURIComponent(menuGuid)}`, {
    headers: { Authorization: `Bearer ${token}` },
  })
  return response.data
}

export async function setMenuToggleState(menuGuid: string, toggle: number): Promise<MenuToggleResponse> {
  const token = sessionStore.getItem('token');
  if (!token) throw new Error('Nicht angemeldet');

  const response = await axios.post<MenuToggleResponse>(
    `${API_URL}/gcs/menu/toggle/${encodeURIComponent(menuGuid)}?toggle=${encodeURIComponent(String(toggle))}`,
    null,
    { headers: { Authorization: `Bearer ${token}` } }
  )
  return response.data
}
