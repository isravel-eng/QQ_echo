import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import { api, ApiError, onUnauthorized, setAuthToken } from '../services/api';
import type {
  DeploymentMode,
  OrganizationSummary,
  UserRole,
  UserSummary,
} from '../types/api';

const TOKEN_STORAGE_KEY = 'echo_session_token';

interface AuthState {
  token: string | null;
  user: UserSummary | null;
  organization: OrganizationSummary | null;
  mode: DeploymentMode | null;
  permissions: string[];
  isLoading: boolean;
  sessionNotice: string | null;
}

interface AuthContextValue extends AuthState {
  isAuthenticated: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: (notice?: string) => void;
  refreshAuth: () => Promise<void>;
  hasPermission: (permission: string) => boolean;
  hasRole: (...roles: UserRole[]) => boolean;
  clearSessionNotice: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function readStoredToken(): string | null {
  try {
    return window.sessionStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

function writeStoredToken(token: string | null): void {
  try {
    if (token) {
      window.sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore storage errors in restricted browsing contexts
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>(() => {
    const initialToken = readStoredToken();
    if (initialToken) {
      setAuthToken(initialToken);
    }
    return {
      token: initialToken,
      user: null,
      organization: null,
      mode: null,
      permissions: [],
      isLoading: Boolean(initialToken),
      sessionNotice: null,
    };
  });

  const logout = useCallback((notice?: string) => {
    setAuthToken(null);
    writeStoredToken(null);
    setState({
      token: null,
      user: null,
      organization: null,
      mode: null,
      permissions: [],
      isLoading: false,
      sessionNotice: notice ?? null,
    });
  }, []);

  const hydrateSession = useCallback(
    async (token: string) => {
      setAuthToken(token);
      try {
        const [me, perms] = await Promise.all([api.getMe(), api.getPermissions()]);
        setState({
          token,
          user: me.user,
          organization: me.organization,
          mode: me.mode,
          permissions: perms.permissions,
          isLoading: false,
          sessionNotice: null,
        });
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          logout('Your session expired. Please sign in again.');
          return;
        }
        setAuthToken(null);
        writeStoredToken(null);
        setState({
          token: null,
          user: null,
          organization: null,
          mode: null,
          permissions: [],
          isLoading: false,
          sessionNotice:
            err instanceof Error
              ? err.message
              : 'Could not verify your session. Please sign in again.',
        });
      }
    },
    [logout],
  );

  useEffect(() => {
    const stored = readStoredToken();
    if (!stored) return;

    let active = true;
    setAuthToken(stored);

    Promise.all([api.getMe(), api.getPermissions()])
      .then(([me, perms]) => {
        if (!active) return;
        setState({
          token: stored,
          user: me.user,
          organization: me.organization,
          mode: me.mode,
          permissions: perms.permissions,
          isLoading: false,
          sessionNotice: null,
        });
      })
      .catch((err: unknown) => {
        if (!active) return;
        setAuthToken(null);
        writeStoredToken(null);
        setState({
          token: null,
          user: null,
          organization: null,
          mode: null,
          permissions: [],
          isLoading: false,
          sessionNotice:
            err instanceof ApiError && err.status === 401
              ? 'Your session expired. Please sign in again.'
              : err instanceof Error
                ? err.message
                : 'Could not verify your session. Please sign in again.',
        });
      });

    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    return onUnauthorized(() => {
      logout('Your session is no longer valid. Please sign in again.');
    });
  }, [logout]);

  const login = useCallback(
    async (email: string, password: string) => {
      const res = await api.login({ email, password });
      writeStoredToken(res.access_token);
      setAuthToken(res.access_token);
      setState((prev) => ({ ...prev, token: res.access_token, isLoading: true, sessionNotice: null }));
      await hydrateSession(res.access_token);
    },
    [hydrateSession],
  );

  const refreshAuth = useCallback(async () => {
    if (!state.token) return;
    await hydrateSession(state.token);
  }, [hydrateSession, state.token]);

  const hasPermission = useCallback(
    (permission: string) => state.permissions.includes(permission),
    [state.permissions],
  );

  const hasRole = useCallback(
    (...roles: UserRole[]) => Boolean(state.user && roles.includes(state.user.role)),
    [state.user],
  );

  const clearSessionNotice = useCallback(() => {
    setState((prev) => ({ ...prev, sessionNotice: null }));
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      ...state,
      isAuthenticated: Boolean(state.token && state.user),
      login,
      logout,
      refreshAuth,
      hasPermission,
      hasRole,
      clearSessionNotice,
    }),
    [state, login, logout, refreshAuth, hasPermission, hasRole, clearSessionNotice],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used inside an AuthProvider');
  }
  return ctx;
}
