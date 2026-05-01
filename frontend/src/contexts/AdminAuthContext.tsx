import { createContext, useContext, useEffect, useState, ReactNode } from 'react';
import { api, AdminProfile } from '../lib/api';

interface AdminAuthContextValue {
  admin: AdminProfile | null;
  loading: boolean;
  login: (username: string, password: string) => Promise<{ must_change_password: boolean }>;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
}

const AdminAuthContext = createContext<AdminAuthContextValue | undefined>(undefined);

export function AdminAuthProvider({ children }: { children: ReactNode }) {
  const [admin, setAdmin] = useState<AdminProfile | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  const refresh = async () => {
    try {
      const res = await api.get<AdminProfile>('/api/admin/me');
      setAdmin(res.data);
    } catch (err: any) {
      if (err?.response?.status !== 401) {
        console.error('AdminAuthContext refresh failed', err);
      }
      setAdmin(null);
    }
  };

  useEffect(() => {
    (async () => {
      setLoading(true);
      await refresh();
      setLoading(false);
    })();
  }, []);

  const login = async (username: string, password: string) => {
    const res = await api.post<{ must_change_password: boolean }>('/api/admin/login', {
      username,
      password,
    });
    await refresh();
    return { must_change_password: !!res.data?.must_change_password };
  };

  const logout = async () => {
    try {
      await api.post('/api/admin/logout');
    } catch (err) {
      console.error('AdminAuthContext logout request failed', err);
    } finally {
      await refresh();
    }
  };

  return (
    <AdminAuthContext.Provider value={{ admin, loading, login, logout, refresh }}>
      {children}
    </AdminAuthContext.Provider>
  );
}

export function useAdminAuth(): AdminAuthContextValue {
  const ctx = useContext(AdminAuthContext);
  if (!ctx) throw new Error('useAdminAuth must be used within AdminAuthProvider');
  return ctx;
}
