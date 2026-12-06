/**
 * Official Neon Managed Better Auth client wrapper using `@neon/neon-js`.
 *
 * Security invariants:
 * - Uses `@neon/neon-js` (`createAuthClient` + `BetterAuthVanillaAdapter`) with `credentials: 'include'`
 *   so cross-origin HTTP-only session cookies are sent to Neon Auth.
 * - Never persists JWTs or session tokens to `localStorage` or `sessionStorage`.
 * - Short-lived (15-minute) EdDSA JWTs are retrieved via SDK session/token endpoints and refreshed automatically
 *   before expiry or on forced refresh.
 */
import { createAuthClient } from '@neon/neon-js/auth';
import { BetterAuthVanillaAdapter } from '@neon/neon-js/auth/vanilla/adapters';

interface NeonBetterAuthResult<T> {
  data: T | null;
  error: { message?: string; code?: string; status?: number } | null;
}

interface NeonBetterAuthClient {
  signUp: {
    email: (params: {
      email: string;
      password: string;
      name: string;
    }) => Promise<
      NeonBetterAuthResult<{
        user?: { id: string; email: string; name?: string | null; emailVerified?: boolean };
        token?: string | null;
      }>
    >;
  };
  signIn: {
    email: (params: {
      email: string;
      password: string;
    }) => Promise<
      NeonBetterAuthResult<{
        user?: { id: string; email: string; name?: string | null; emailVerified?: boolean };
        token?: string | null;
      }>
    >;
  };
  emailOtp: {
    verifyEmail: (params: {
      email: string;
      otp: string;
    }) => Promise<
      NeonBetterAuthResult<{
        status?: boolean;
        token?: string | null;
        user?: { id: string; email: string; name?: string | null; emailVerified?: boolean };
      }>
    >;
    sendVerificationOtp: (params: {
      email: string;
      type: 'sign-in' | 'email-verification' | 'forget-password';
    }) => Promise<NeonBetterAuthResult<{ success: boolean }>>;
    requestPasswordReset: (params: {
      email: string;
    }) => Promise<NeonBetterAuthResult<{ success: boolean }>>;
    resetPassword: (params: {
      email: string;
      otp: string;
      password: string;
    }) => Promise<NeonBetterAuthResult<{ success: boolean }>>;
  };
  getSession: (options?: {
    fetchOptions?: { headers?: Record<string, string> };
  }) => Promise<
    NeonBetterAuthResult<{
      session: { id: string; userId: string; token: string; expiresAt: string | Date };
      user: { id: string; email: string; name?: string | null; emailVerified?: boolean };
    }>
  >;
  token: () => Promise<NeonBetterAuthResult<{ token: string }>>;
  signOut: () => Promise<NeonBetterAuthResult<{ success?: boolean }>>;
}

export class NeonAuthClientError extends Error {
  readonly code: string;
  readonly status: number;

  constructor(message: string, code = 'AUTH_ERROR', status = 400) {
    super(message);
    this.name = 'NeonAuthClientError';
    this.code = code;
    this.status = status;
  }
}

export interface NeonSessionUser {
  id: string;
  email: string;
  name?: string | null;
  emailVerified?: boolean;
}

export interface NeonSessionSnapshot {
  token: string;
  user: NeonSessionUser;
}

const JWT_EXPIRY_BUFFER_MS = 30_000;

let configuredUrlOverride: string | null = null;
let cachedClientUrl: string | null = null;
let cachedClient: NeonBetterAuthClient | null = null;
let inMemoryJwt: string | null = null;

export function getNeonAuthUrl(): string {
  const raw =
    configuredUrlOverride !== null
      ? configuredUrlOverride
      : (import.meta.env.VITE_NEON_AUTH_URL ?? '');
  return raw.trim().replace(/\/+$/, '');
}

export function isNeonAuthEnabled(): boolean {
  const explicitMode = (import.meta.env.VITE_AUTH_MODE ?? '').trim().toLowerCase();
  if (explicitMode === 'demo' && configuredUrlOverride === null) {
    return false;
  }
  return Boolean(getNeonAuthUrl());
}

/** Test-only helper to switch or reset Neon Auth URL without mutating global Vite env. */
export function __setNeonAuthUrlForTests(url: string | null): void {
  configuredUrlOverride = url;
  cachedClient = null;
  cachedClientUrl = null;
  inMemoryJwt = null;
}

export function clearInMemoryNeonJwt(): void {
  inMemoryJwt = null;
}

export function isJwtString(value: string | null | undefined): value is string {
  if (!value || typeof value !== 'string') return false;
  const parts = value.split('.');
  return parts.length === 3 && parts.every((p) => p.length > 0);
}

function getJwtExpMs(token: string): number | null {
  try {
    const payloadB64 = token.split('.')[1];
    if (!payloadB64) return null;
    const normalized = payloadB64.replace(/-/g, '+').replace(/_/g, '/');
    const padded = normalized.padEnd(normalized.length + ((4 - (normalized.length % 4)) % 4), '=');
    const decoded = JSON.parse(atob(padded)) as { exp?: unknown };
    return typeof decoded.exp === 'number' ? decoded.exp * 1000 : null;
  } catch {
    return null;
  }
}

function isJwtFresh(token: string | null | undefined): token is string {
  if (!isJwtString(token)) return false;
  const expMs = getJwtExpMs(token);
  if (expMs === null) return true;
  return Date.now() + JWT_EXPIRY_BUFFER_MS < expMs;
}

function getNeonClient(): NeonBetterAuthClient {
  const url = getNeonAuthUrl();
  if (!url) {
    throw new NeonAuthClientError(
      'Neon Auth URL (VITE_NEON_AUTH_URL) is not configured.',
      'AUTH_NOT_CONFIGURED',
      500,
    );
  }
  if (!cachedClient || cachedClientUrl !== url) {
    cachedClient = createAuthClient(url, {
      adapter: BetterAuthVanillaAdapter({
        fetchOptions: {
          credentials: 'include',
        },
      }),
    }) as unknown as NeonBetterAuthClient;
    cachedClientUrl = url;
  }
  return cachedClient;
}

function extractError(err: unknown, fallbackMessage: string): NeonAuthClientError {
  if (err instanceof NeonAuthClientError) return err;
  if (err && typeof err === 'object') {
    const obj = err as {
      message?: unknown;
      code?: unknown;
      status?: unknown;
      error?: { message?: unknown; code?: unknown; status?: unknown };
    };
    const inner = obj.error && typeof obj.error === 'object' ? obj.error : undefined;
    const code =
      (typeof inner?.code === 'string' && inner.code) ||
      (typeof obj.code === 'string' && obj.code) ||
      'AUTH_ERROR';
    const status =
      (typeof inner?.status === 'number' && inner.status) ||
      (typeof obj.status === 'number' && obj.status) ||
      400;
    const rawMsg =
      (typeof inner?.message === 'string' && inner.message) ||
      (typeof obj.message === 'string' && obj.message) ||
      fallbackMessage;

    return new NeonAuthClientError(humanizeAuthError(code, rawMsg), code, status);
  }
  return new NeonAuthClientError(fallbackMessage, 'AUTH_ERROR', 400);
}

function humanizeAuthError(code: string, message: string): string {
  const upper = code.toUpperCase();
  if (upper.includes('EMAIL_NOT_VERIFIED')) {
    return 'Your email address is not verified yet. Enter the verification code sent to your email or request a new code.';
  }
  if (upper.includes('INVALID_OTP') || upper.includes('OTP_EXPIRED') || upper.includes('EXPIRED_OTP')) {
    return 'The verification code is invalid or has expired. Please check the code or request a new one.';
  }
  if (upper.includes('USER_ALREADY_EXISTS')) {
    return 'An account with this email address already exists. Try signing in or resetting your password.';
  }
  if (upper.includes('INVALID_EMAIL_OR_PASSWORD') || upper.includes('INVALID_PASSWORD')) {
    return 'Invalid email address or password.';
  }
  if (upper.includes('TOO_MANY_REQUESTS')) {
    return 'Too many authentication attempts. Please wait a moment and try again.';
  }
  return message;
}

async function fetchJwtFromTokenEndpoint(client: NeonBetterAuthClient): Promise<string | null> {
  try {
    const res = await client.token();
    const token = res.data?.token;
    if (isJwtString(token)) {
      inMemoryJwt = token;
      return token;
    }
    return null;
  } catch {
    return null;
  }
}

export const neonAuthService = {
  async signUpEmail(params: {
    name: string;
    email: string;
    password: string;
  }): Promise<{ requiresEmailVerification: boolean }> {
    const client = getNeonClient();
    try {
      const result = await client.signUp.email({
        name: params.name.trim(),
        email: params.email.trim().toLowerCase(),
        password: params.password,
      });
      if (result.error) {
        throw extractError(result.error, 'Unable to create your account.');
      }
      const user = result.data?.user;
      const verified = Boolean(user && 'emailVerified' in user && user.emailVerified);
      return { requiresEmailVerification: !verified };
    } catch (err) {
      throw extractError(err, 'Unable to create your account.');
    }
  },

  async signInEmail(params: { email: string; password: string }): Promise<NeonSessionSnapshot | null> {
    const client = getNeonClient();
    inMemoryJwt = null;
    try {
      const result = await client.signIn.email({
        email: params.email.trim().toLowerCase(),
        password: params.password,
      });
      if (result.error) {
        throw extractError(result.error, 'Invalid email address or password.');
      }
      return await this.getSessionSnapshot({ forceRefresh: true });
    } catch (err) {
      throw extractError(err, 'Sign-in failed. Please verify your credentials.');
    }
  },

  async verifyEmailOtp(params: { email: string; otp: string }): Promise<NeonSessionSnapshot | null> {
    const client = getNeonClient();
    inMemoryJwt = null;
    try {
      const result = await client.emailOtp.verifyEmail({
        email: params.email.trim().toLowerCase(),
        otp: params.otp.trim(),
      });
      if (result.error) {
        throw extractError(result.error, 'Invalid or expired verification code.');
      }
      // Auto sign-in after verification is enabled on Neon Auth; fetch verified session + EdDSA JWT
      return await this.getSessionSnapshot({ forceRefresh: true });
    } catch (err) {
      throw extractError(err, 'Invalid or expired verification code.');
    }
  },

  async resendVerificationOtp(email: string): Promise<void> {
    const client = getNeonClient();
    try {
      const result = await client.emailOtp.sendVerificationOtp({
        email: email.trim().toLowerCase(),
        type: 'email-verification',
      });
      if (result.error) {
        throw extractError(result.error, 'Could not resend verification code.');
      }
    } catch (err) {
      throw extractError(err, 'Could not resend verification code.');
    }
  },

  async requestPasswordResetOtp(email: string): Promise<void> {
    const client = getNeonClient();
    try {
      const result = await client.emailOtp.requestPasswordReset({
        email: email.trim().toLowerCase(),
      });
      if (result.error) {
        throw extractError(result.error, 'Unable to send password reset code.');
      }
    } catch (err) {
      throw extractError(err, 'Unable to send password reset code.');
    }
  },

  async resetPasswordWithOtp(params: {
    email: string;
    otp: string;
    password: string;
  }): Promise<void> {
    const client = getNeonClient();
    try {
      const result = await client.emailOtp.resetPassword({
        email: params.email.trim().toLowerCase(),
        otp: params.otp.trim(),
        password: params.password,
      });
      if (result.error) {
        throw extractError(result.error, 'Unable to reset password.');
      }
    } catch (err) {
      throw extractError(err, 'Unable to reset password.');
    }
  },

  async getSessionSnapshot(opts?: { forceRefresh?: boolean }): Promise<NeonSessionSnapshot | null> {
    const client = getNeonClient();
    const force = Boolean(opts?.forceRefresh);
    try {
      const sessionRes = await client.getSession(
        force
          ? {
              fetchOptions: {
                headers: { 'X-Force-Fetch': '1' },
              },
            }
          : undefined,
      );
      if (sessionRes.error || !sessionRes.data?.session || !sessionRes.data?.user) {
        inMemoryJwt = null;
        return null;
      }

      const rawToken = sessionRes.data.session.token;
      let jwtToken: string | null = null;
      if (!force && isJwtFresh(rawToken)) {
        jwtToken = rawToken;
      } else if (force && isJwtString(rawToken)) {
        jwtToken = rawToken;
      }

      if (!jwtToken) {
        jwtToken = await fetchJwtFromTokenEndpoint(client);
      }

      if (!jwtToken) {
        inMemoryJwt = null;
        return null;
      }

      inMemoryJwt = jwtToken;
      return {
        token: jwtToken,
        user: {
          id: sessionRes.data.user.id,
          email: sessionRes.data.user.email,
          name: sessionRes.data.user.name,
          emailVerified: sessionRes.data.user.emailVerified,
        },
      };
    } catch {
      inMemoryJwt = null;
      return null;
    }
  },

  async getAccessToken(opts?: { forceRefresh?: boolean }): Promise<string | null> {
    if (!opts?.forceRefresh && isJwtFresh(inMemoryJwt)) {
      return inMemoryJwt;
    }
    const snapshot = await this.getSessionSnapshot({ forceRefresh: Boolean(opts?.forceRefresh) });
    return snapshot?.token ?? null;
  },

  async signOut(): Promise<void> {
    inMemoryJwt = null;
    if (!isNeonAuthEnabled()) return;
    try {
      const client = getNeonClient();
      await client.signOut();
    } catch {
      // Clear local session state even if network sign-out fails
    }
  },
};
