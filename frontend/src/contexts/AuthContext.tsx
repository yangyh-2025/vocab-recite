import { createContext, useContext, useEffect, useState, ReactNode } from 'react';
import { api, UserSelf } from '../lib/api';

interface AuthContextValue {
  user: UserSelf | null;
  loading: boolean;
  login: (token: string, user: UserSelf) => void;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserSelf | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  const refresh = async () => {
    const token = localStorage.getItem('user_token');
    if (!token) {
      setUser(null);
      return;
    }
    try {
      const res = await api.get<UserSelf>('/api/auth/me');
      setUser(res.data);
    } catch (err: any) {
      if (err?.response?.status === 401) {
        localStorage.removeItem('user_token');
      } else {
        console.error('AuthContext refresh failed', err);
      }
      setUser(null);
    }
  };

  useEffect(() => {
    (async () => {
      setLoading(true);
      await refresh();
      setLoading(false);
    })();
  }, []);

  const login = (token: string, u: UserSelf) => {
    localStorage.setItem('user_token', token);
    setUser(u);
  };

  const logout = async () => {
    try {
      await api.post('/api/auth/logout');
    } catch (err) {
      console.error('AuthContext logout request failed', err);
    } finally {
      localStorage.removeItem('user_token');
      setUser(null);
    }
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, logout, refresh }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within AuthProvider');
  return ctx;
}
