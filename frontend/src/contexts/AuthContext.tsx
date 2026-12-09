import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';
import { accessAPI } from '../api/client';
import { sessionStore } from '../utils/sessionStore';

export interface User {
  uid: string;
  username: string;
  name?: string;
  vorname?: string;
  nachname?: string;
  benutzer?: string;
  email?: string;
  roles?: string[];
  isAdmin?: boolean;
  isDevelop?: boolean;
  /** Rolle `superadmin`: darf Mandanten anlegen (Backend erzwingt es, hier nur zur Anzeige). */
  isSuperadmin?: boolean;
}

export interface Mandant {
  uid: string;
  name: string;
  town?: string;
  street?: string;
}

export interface AuthContextValue {
  token: string | null;
  currentUser: User | null;
  currentMandant: Mandant | null;
  isAuthenticated: boolean;
  login: (token: string) => void;
  updateToken: (token: string) => void;
  logout: () => void;
  selectMandant: (mandant: Mandant) => void;
  mandantId: string | null;
  canReleaseValidate: boolean;
  canReleaseApply: boolean;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

function normalizeRoleToken(value: any): string {
  return String(value || '').trim().toLowerCase();
}

function parseSecurityRoles(userData: any): Set<string> {
  const roles = new Set<string>();
  const addToken = (value: any) => {
    const token = normalizeRoleToken(value);
    if (token) roles.add(token);
  };
  const addList = (raw: any) => {
    if (Array.isArray(raw)) raw.forEach(addToken);
    else if (typeof raw === 'string') raw.split(',').forEach(addToken);
  };

  // Einzige Rollenquelle wie im Backend (security._normalized_security_roles): PERMISSIONS.ROLES
  const permissions = userData?.PERMISSIONS;
  if (permissions && typeof permissions === 'object') addList((permissions as any).ROLES);

  return roles;
}

function userWithRoles(user: User, roleList: string[]): User {
  const roleSet = new Set(roleList.map(normalizeRoleToken).filter(Boolean));
  return {
    ...user,
    roles: Array.from(roleSet),
    isAdmin: roleSet.has('admin') || roleSet.has('superadmin'),
    isDevelop: roleSet.has('develop') || roleSet.has('developer'),
    isSuperadmin: roleSet.has('superadmin'),
  };
}

function parseUserFromStoredUserData(userData: any): User {
  const userNode = userData?.USER ?? {};

  const vorname: string | undefined = userNode?.VORNAME ?? userData?.vorname;
  const nachname: string | undefined = userNode?.NACHNAME ?? userNode?.NAME ?? userData?.nachname;
  const roles = Array.from(parseSecurityRoles(userData));
  const roleSet = new Set(roles);
  const isAdmin = roleSet.has('admin') || roleSet.has('superadmin');
  const isDevelop = roleSet.has('develop') || roleSet.has('developer');
  const isSuperadmin = roleSet.has('superadmin');

  return {
    uid: userData.uid || userData.benutzer_uid,
    username: userData.username || userData.benutzer,
    // legacy / fallback
    name: userData.name,
    vorname,
    nachname,
    benutzer: userData.benutzer,
    email: userData.email,
    roles,
    isAdmin,
    isDevelop,
    isSuperadmin,
  };
}

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [token, setToken] = useState<string | null>(sessionStore.getItem('token'));
  const [currentUser, setCurrentUser] = useState<User | null>(null);
  const [currentMandant, setCurrentMandant] = useState<Mandant | null>(null);

  // Sitzung des Tabs wiederherstellen (sessionStorage: jeder Tab ist eine eigene Sitzung)
  useEffect(() => {
    // Restore User
    const userDataStr = sessionStore.getItem('user_data');
    if (userDataStr) {
      try {
        const userData = JSON.parse(userDataStr);
        setCurrentUser(parseUserFromStoredUserData(userData));
      } catch (e) {
        console.error('Failed to parse user data', e);
      }
    }

    // Restore Mandant
    const mandantStr = sessionStore.getItem('currentMandant');
    const mandantId = sessionStore.getItem('mandant_id');
    if (mandantStr && mandantId) {
      try {
        const m = JSON.parse(mandantStr);
        if (m.uid === mandantId) {
          setCurrentMandant(m);
        }
      } catch (e) {
        console.error('Failed to parse mandant data', e);
      }
    }
  }, []);

  const login = useCallback((newToken: string) => {
    sessionStore.setItem('token', newToken);
    setToken(newToken);
    
    // User Data should be set in the session store by the caller (Login component)
    // before calling login() or passed as arg.
    const userDataStr = sessionStore.getItem('user_data');
    if (userDataStr) {
      const userData = JSON.parse(userDataStr);
      setCurrentUser(parseUserFromStoredUserData(userData));
    }

    // Login clears mandant selection
    sessionStore.removeItem('mandant_id');
    sessionStore.removeItem('currentMandant');
    setCurrentMandant(null);
  }, []);

  const updateToken = useCallback((newToken: string) => {
    sessionStore.setItem('token', newToken);
    setToken(newToken);
  }, []);

  const logout = useCallback(() => {
    sessionStore.removeItem('token');
    sessionStore.removeItem('mandant_id');
    sessionStore.removeItem('currentMandant');
    sessionStore.removeItem('user_data');
    sessionStore.removeItem('mandanten');
    sessionStore.removeItem('idle_timeout');
    sessionStore.removeItem('idle_warning');
    
    setToken(null);
    setCurrentUser(null);
    setCurrentMandant(null);
  }, []);

  const selectMandant = useCallback((mandant: Mandant) => {
    sessionStore.setItem('mandant_id', mandant.uid);
    sessionStore.setItem('currentMandant', JSON.stringify(mandant));
    setCurrentMandant(mandant);
  }, []);

  // Rollen im angemeldeten Mandanten (Systemrollen + Mandantenrollen) vom Server: das Login-Token kennt den Mandanten noch nicht
  const mandantUid = currentMandant?.uid || null;
  useEffect(() => {
    if (!token || !mandantUid) return;
    let cancelled = false;
    accessAPI
      .me()
      .then((access) => {
        if (!cancelled) setCurrentUser((prev) => (prev ? userWithRoles(prev, access.roles) : prev));
      })
      .catch(() => {
        /* ohne Antwort gelten die Rollen aus dem Login */
      });
    return () => {
      cancelled = true;
    };
  }, [token, mandantUid]);

  const canReleaseValidate = !!(currentUser?.isAdmin || currentUser?.isDevelop);
  const canReleaseApply = !!currentUser?.isAdmin;

  return (
    <AuthContext.Provider value={{
      token,
      currentUser,
      currentMandant,
      isAuthenticated: !!token,
      login,
      updateToken,
      logout,
      selectMandant,
      mandantId: currentMandant?.uid || null,
      canReleaseValidate,
      canReleaseApply,
    }}>
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};
