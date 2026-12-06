import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import {
  api,
  ApiError,
  onUnauthorized,
  setAuthToken,
  setTokenProvider,
} from '../services/api';
import {
  clearInMemoryNeonJwt,
  isNeonAuthEnabled,
  neonAuthService,
  type NeonSessionSnapshot,
} from '../services/neonAuth';
import type {
  DeploymentMode,
  OrganizationSummary,
  UserRole,
  UserSummary,
} from '../types/api';

const TOKEN_STORAGE_KEY = 'echo_session_token';

export interface AccessPendingState {
  code: string;
  message: string;
  email?: string;
}

interface AuthState {
  token: string | null;
  user: UserSummary | null;
  organization: OrganizationSummary | null;
  mode: DeploymentMode | null;
  permissions: string[];
  isLoading: boolean;
  sessionNotice: string | null;
  accessPending: AccessPendingState | null;
}

interface AuthContextValue extends AuthState {
  authProvider: 'neon' | 'demo';
  isAuthenticated: boolean;
  login: (email: string, password: string) => Promise<void>;
  signUp: (params: {
    name: string;
    email: string;
    password: string;
  }) => Promise<{ requiresEmailVerification: boolean }>;
  verifyEmailOtp: (params: { email: string; otp: string }) => Promise<void>;
  resendEmailOtp: (email: string) => Promise<void>;
  requestPasswordReset: (email: string) => Promise<void>;
  resetPassword: (params: { email: string; otp: string; password: string }) => Promise<void>;
  logout: (notice?: string) => void;
  refreshAuth: () => Promise<void>;
  hasPermission: (permission: string) => boolean;
  hasRole: (...roles: UserRole[]) => boolean;
  clearSessionNotice: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function readStoredDemoToken(): string | null {
  try {
    return window.sessionStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

function writeStoredDemoToken(token: string | null): void {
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

const ACCESS_PENDING_CODES = new Set([
  'ACCESS_PENDING',
  'ACCOUNT_INACTIVE',
  'IDENTITY_CONFLICT',
  'EMAIL_NOT_VERIFIED',
]);

export function AuthProvider({ children }: { children: ReactNode }) {
  const neonMode = isNeonAuthEnabled();
  const authProvider: 'neon' | 'demo' = neonMode ? 'neon' : 'demo';

  const [state, setState] = useState<AuthState>(() => {
    if (neonMode) {
      // Never read/write long-lived tokens in browser storage in Neon mode.
      return {
        token: null,
        user: null,
        organization: null,
        mode: null,
        permissions: [],
        isLoading: true,
        sessionNotice: null,
        accessPending: null,
      };
    }
    const initialToken = readStoredDemoToken();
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
      accessPending: null,
    };
  });

  // Wire dynamic token provider for Neon mode (in-memory fresh JWT per API request)
  useEffect(() => {
    if (neonMode) {
      setAuthToken(null);
      setTokenProvider((opts) => neonAuthService.getAccessToken(opts));
      return () => {
        setTokenProvider(null);
      };
    }
    setTokenProvider(null);
    return undefined;
  }, [neonMode]);

  const logout = useCallback(
    (notice?: string) => {
      setAuthToken(null);
      if (neonMode) {
        clearInMemoryNeonJwt();
        void neonAuthService.signOut();
      } else {
        writeStoredDemoToken(null);
      }
      setState({
        token: null,
        user: null,
        organization: null,
        mode: null,
        permissions: [],
        isLoading: false,
        sessionNotice: notice ?? null,
        accessPending: null,
      });
    },
    [neonMode],
  );

  const hydrateEchoProfile = useCallback(
    async (sessionToken: string, neonSnapshot?: NeonSessionSnapshot | null) => {
      if (!neonMode) {
        setAuthToken(sessionToken);
      }
      try {
        const [me, perms] = await Promise.all([api.getMe(), api.getPermissions()]);
        setState({
          token: sessionToken,
          user: me.user,
          organization: me.organization,
          mode: me.mode,
          permissions: perms.permissions,
          isLoading: false,
          sessionNotice: null,
          accessPending: null,
        });
      } catch (err) {
        if (err instanceof ApiError && err.status === 403 && ACCESS_PENDING_CODES.has(err.code)) {
          // Verified Neon user without approved Echo organization membership -> show Access Pending screen
          setState({
            token: null,
            user: null,
            organization: null,
            mode: null,
            permissions: [],
            isLoading: false,
            sessionNotice: null,
            accessPending: {
              code: err.code,
              message: err.message,
              email: neonSnapshot?.user.email,
            },
          });
          return;
        }

        if (err instanceof ApiError && err.status === 401) {
          logout('Your session expired. Please sign in again.');
          return;
        }

        setAuthToken(null);
        if (!neonMode) {
          writeStoredDemoToken(null);
        }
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
          accessPending: null,
        });
      }
    },
    [logout, neonMode],
  );

  // Restore session on initial mount / browser refresh
  useEffect(() => {
    let active = true;

    if (neonMode) {
      neonAuthService
        .getSessionSnapshot()
        .then(async (snapshot) => {
          if (!active) return;
          if (!snapshot) {
            setState((prev) => ({ ...prev, isLoading: false, accessPending: null }));
            return;
          }
          await hydrateEchoProfile(snapshot.token, snapshot);
        })
        .catch(() => {
          if (!active) return;
          setState((prev) => ({ ...prev, isLoading: false }));
        });

      return () => {
        active = false;
      };
    }

    // Demo mode session restoration
    const stored = readStoredDemoToken();
    if (!stored) return;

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
          accessPending: null,
        });
      })
      .catch((err: unknown) => {
        if (!active) return;
        setAuthToken(null);
        writeStoredDemoToken(null);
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
          accessPending: null,
        });
      });

    return () => {
      active = false;
    };
  }, [neonMode, hydrateEchoProfile]);

  useEffect(() => {
    return onUnauthorized(() => {
      logout('Your session is no longer valid. Please sign in again.');
    });
  }, [logout]);

  const login = useCallback(
    async (email: string, password: string) => {
      if (neonMode) {
        const snapshot = await neonAuthService.signInEmail({ email, password });
        if (!snapshot) {
          throw new Error(
            'Sign-in succeeded with Neon Auth, but the browser session could not be restored. Ensure third-party cookies are enabled for this site.',
          );
        }
        setState((prev) => ({
          ...prev,
          isLoading: true,
          sessionNotice: null,
          accessPending: null,
        }));
        await hydrateEchoProfile(snapshot.token, snapshot);
        return;
      }

      const res = await api.login({ email, password });
      writeStoredDemoToken(res.access_token);
      setAuthToken(res.access_token);
      setState((prev) => ({
        ...prev,
        token: res.access_token,
        isLoading: true,
        sessionNotice: null,
        accessPending: null,
      }));
      await hydrateEchoProfile(res.access_token);
    },
    [hydrateEchoProfile, neonMode],
  );

  const signUp = useCallback(
    async (params: { name: string; email: string; password: string }) => {
      if (!neonMode) {
        throw new Error('Account registration is only available when Neon Auth is enabled.');
      }
      return neonAuthService.signUpEmail(params);
    },
    [neonMode],
  );

  const verifyEmailOtp = useCallback(
    async (params: { email: string; otp: string }) => {
      if (!neonMode) {
        throw new Error('Email OTP verification is only available when Neon Auth is enabled.');
      }
      const snapshot = await neonAuthService.verifyEmailOtp(params);
      if (!snapshot) {
        setState((prev) => ({
          ...prev,
          isLoading: false,
          sessionNotice: 'Email verified. Please sign in with your password to continue.',
        }));
        return;
      }
      setState((prev) => ({
        ...prev,
        isLoading: true,
        sessionNotice: null,
        accessPending: null,
      }));
      await hydrateEchoProfile(snapshot.token, snapshot);
    },
    [hydrateEchoProfile, neonMode],
  );

  const resendEmailOtp = useCallback(
    async (email: string) => {
      if (!neonMode) {
        throw new Error('Email OTP resend is only available when Neon Auth is enabled.');
      }
      await neonAuthService.resendVerificationOtp(email);
    },
    [neonMode],
  );

  const requestPasswordReset = useCallback(
    async (email: string) => {
      if (!neonMode) {
        throw new Error('Password reset is only available when Neon Auth is enabled.');
      }
      await neonAuthService.requestPasswordResetOtp(email);
    },
    [neonMode],
  );

  const resetPassword = useCallback(
    async (params: { email: string; otp: string; password: string }) => {
      if (!neonMode) {
        throw new Error('Password reset is only available when Neon Auth is enabled.');
      }
      await neonAuthService.resetPasswordWithOtp(params);
    },
    [neonMode],
  );

  const refreshAuth = useCallback(async () => {
    if (neonMode) {
      const snapshot = await neonAuthService.getSessionSnapshot({ forceRefresh: true });
      if (!snapshot) {
        logout('Your session expired. Please sign in again.');
        return;
      }
      await hydrateEchoProfile(snapshot.token, snapshot);
      return;
    }
    if (!state.token) return;
    await hydrateEchoProfile(state.token);
  }, [hydrateEchoProfile, logout, neonMode, state.token]);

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
      authProvider,
      isAuthenticated: Boolean(state.token && state.user),
      login,
      signUp,
      verifyEmailOtp,
      resendEmailOtp,
      requestPasswordReset,
      resetPassword,
      logout,
      refreshAuth,
      hasPermission,
      hasRole,
      clearSessionNotice,
    }),
    [
      state,
      authProvider,
      login,
      signUp,
      verifyEmailOtp,
      resendEmailOtp,
      requestPasswordReset,
      resetPassword,
      logout,
      refreshAuth,
      hasPermission,
      hasRole,
      clearSessionNotice,
    ],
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
