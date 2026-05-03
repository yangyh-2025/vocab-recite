import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  ReactNode,
} from 'react';
import { message } from 'antd';
import { api } from '../lib/api';
import { useAuth } from './AuthContext';

export type ThemePref = 'light' | 'dark' | 'system';
export type ResolvedTheme = 'light' | 'dark';

interface ThemeContextValue {
  pref: ThemePref;
  resolved: ResolvedTheme;
  setPref: (p: ThemePref) => void;
}

const STORAGE_KEY = 'theme_preference';

const ThemeContext = createContext<ThemeContextValue | undefined>(undefined);

function readStoredPref(): ThemePref {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored === 'light' || stored === 'dark' || stored === 'system') {
      return stored;
    }
  } catch {
    // ignore
  }
  return 'system';
}

function systemPrefersDark(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return false;
  }
  return window.matchMedia('(prefers-color-scheme: dark)').matches;
}

function resolvePref(pref: ThemePref): ResolvedTheme {
  if (pref === 'system') return systemPrefersDark() ? 'dark' : 'light';
  return pref;
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const [pref, setPrefState] = useState<ThemePref>(() => readStoredPref());
  const [resolved, setResolved] = useState<ResolvedTheme>(() => resolvePref(readStoredPref()));

  // Apply data-theme attribute whenever resolved changes.
  useEffect(() => {
    document.documentElement.dataset.theme = resolved;
  }, [resolved]);

  // Subscribe to OS preference changes; only react when pref === 'system'.
  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
      return;
    }
    const mql = window.matchMedia('(prefers-color-scheme: dark)');
    const handler = () => {
      if (pref === 'system') {
        setResolved(mql.matches ? 'dark' : 'light');
      }
    };
    if (mql.addEventListener) {
      mql.addEventListener('change', handler);
      return () => mql.removeEventListener('change', handler);
    }
    // Older Safari
    mql.addListener(handler);
    return () => mql.removeListener(handler);
  }, [pref]);

  // When user logs in and backend has a theme_preference, backend wins.
  useEffect(() => {
    if (!user) return;
    const backendPref = (user as { theme_preference?: string }).theme_preference;
    if (
      backendPref === 'light' ||
      backendPref === 'dark' ||
      backendPref === 'system'
    ) {
      const localPref = readStoredPref();
      if (backendPref !== localPref) {
        try {
          localStorage.setItem(STORAGE_KEY, backendPref);
        } catch {
          // ignore
        }
        setPrefState(backendPref);
        setResolved(resolvePref(backendPref));
      }
    }
  }, [user]);

  const setPref = useCallback(
    (p: ThemePref) => {
      try {
        localStorage.setItem(STORAGE_KEY, p);
      } catch {
        // ignore
      }
      setPrefState(p);
      setResolved(resolvePref(p));
      // Background sync to backend if logged in. Don't block UI.
      if (user) {
        api
          .put('/api/profile/me', { theme_preference: p })
          .catch(() => {
            message.warning('云同步失败，本地仍生效');
          });
      }
    },
    [user],
  );

  const value = useMemo<ThemeContextValue>(
    () => ({ pref, resolved, setPref }),
    [pref, resolved, setPref],
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error('useTheme must be used within ThemeProvider');
  return ctx;
}
