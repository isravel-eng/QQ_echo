import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { AppRoutes } from '../App';
import { AuthProvider } from '../contexts/AuthContext';
import { setAuthToken, setTokenProvider } from '../services/api';
import { __setNeonAuthUrlForTests, neonAuthService } from '../services/neonAuth';
import { API, fail, MOCK_ME, MOCK_PERMISSIONS, ok } from './mocks/handlers';
import { server } from './mocks/server';

const NEON_URL = 'https://ep-test-echo.neonauth.ap-southeast-1.aws.neon.tech/echo_db/auth';

function makeFakeJwt(payload: Record<string, unknown>): string {
  const b64 = (obj: Record<string, unknown>) =>
    btoa(JSON.stringify(obj)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  return `${b64({ alg: 'EdDSA', typ: 'JWT', kid: 'kid-1' })}.${b64(payload)}.fake-ed25519-sig`;
}

const VALID_JWT = makeFakeJwt({
  sub: 'neon-user-123',
  email: 'analyst@echo.demo',
  emailVerified: true,
  exp: Math.floor(Date.now() / 1000) + 900,
});

const REFRESHED_JWT = makeFakeJwt({
  sub: 'neon-user-123',
  email: 'analyst@echo.demo',
  emailVerified: true,
  exp: Math.floor(Date.now() / 1000) + 1800,
});

const NEON_ME = {
  ...MOCK_ME,
  mode: {
    ...MOCK_ME.mode,
    auth_mode: 'neon',
    demo_mode: false,
  },
};

function renderNeonApp(route = '/login') {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
      mutations: { retry: false },
    },
  });

  return render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <MemoryRouter initialEntries={[route]}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

describe('Neon Managed Better Auth frontend integration', () => {
  beforeEach(() => {
    __setNeonAuthUrlForTests(NEON_URL);
    window.sessionStorage.clear();
    window.localStorage.clear();
    setAuthToken(null);
    setTokenProvider(null);

    // Default unauthenticated Neon session + sign-out + Neon-mode Echo /auth/me
    server.use(
      http.get(`${NEON_URL}/get-session`, () => HttpResponse.json(null)),
      http.post(`${NEON_URL}/sign-out`, () => HttpResponse.json({ success: true })),
      http.get(`${API}/auth/me`, ({ request }) => {
        const auth = request.headers.get('authorization');
        if (!auth || !auth.startsWith('Bearer ')) {
          return HttpResponse.json(fail('UNAUTHENTICATED', 'Missing bearer token'), { status: 401 });
        }
        return HttpResponse.json(ok(NEON_ME));
      }),
      http.get(`${API}/auth/permissions`, () => HttpResponse.json(ok(MOCK_PERMISSIONS))),
    );
  });

  afterEach(async () => {
    // Clear @neon/auth internal module-level session cache cleanly between tests
    server.use(http.post(`${NEON_URL}/sign-out`, () => HttpResponse.json({ success: true })));
    await neonAuthService.signOut();
    __setNeonAuthUrlForTests(null);
    setAuthToken(null);
    setTokenProvider(null);
  });

  it('redirects unauthenticated users from protected routes to /login without showing demo accounts', async () => {
    renderNeonApp('/');

    expect(await screen.findByRole('heading', { name: /Sign in to workspace/i })).toBeInTheDocument();
    expect(screen.queryByText(/Seeded demo accounts/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Demo Authentication/i)).not.toBeInTheDocument();
  });

  it('completes Signup -> OTP verification (with invalid OTP & resend) -> authenticated Echo dashboard with zero storage tokens', async () => {
    let verified = false;
    let resendCalled = false;
    let capturedAuthHeader: string | null = null;

    server.use(
      http.post(`${NEON_URL}/sign-up/email`, async () =>
        HttpResponse.json({
          token: null,
          user: { id: 'neon-user-123', email: 'analyst@echo.demo', name: 'Elena Rostova', emailVerified: false },
        }),
      ),
      http.post(`${NEON_URL}/email-otp/verify-email`, async ({ request }) => {
        const body = (await request.json()) as { email: string; otp: string };
        if (body.otp !== '654321') {
          return HttpResponse.json(
            { code: 'INVALID_OTP', message: 'Invalid verification code' },
            { status: 400 },
          );
        }
        verified = true;
        return HttpResponse.json(
          {
            status: true,
            token: VALID_JWT,
            user: { id: 'neon-user-123', email: body.email, name: 'Elena Rostova', emailVerified: true },
          },
          { headers: { 'set-auth-jwt': VALID_JWT } },
        );
      }),
      http.post(`${NEON_URL}/email-otp/send-verification-otp`, async ({ request }) => {
        const body = (await request.json()) as { email: string; type: string };
        if (body.type === 'email-verification') resendCalled = true;
        return HttpResponse.json({ success: true });
      }),
      http.get(`${NEON_URL}/get-session`, () => {
        if (!verified) return HttpResponse.json(null);
        return HttpResponse.json(
          {
            session: {
              id: 'sess-1',
              userId: 'neon-user-123',
              token: VALID_JWT,
              expiresAt: new Date(Date.now() + 900_000).toISOString(),
            },
            user: {
              id: 'neon-user-123',
              email: 'analyst@echo.demo',
              name: 'Elena Rostova',
              emailVerified: true,
            },
          },
          { headers: { 'set-auth-jwt': VALID_JWT } },
        );
      }),
      http.get(`${API}/auth/me`, ({ request }) => {
        capturedAuthHeader = request.headers.get('authorization');
        return HttpResponse.json(ok(NEON_ME));
      }),
    );

    const user = userEvent.setup();
    renderNeonApp('/login');

    // Switch to Create Account tab
    await user.click(await screen.findByRole('tab', { name: /Create Account/i }));
    await user.type(screen.getByLabelText(/Full name/i), 'Elena Rostova');
    await user.type(screen.getByLabelText(/Work email address/i), 'analyst@echo.demo');
    await user.type(screen.getByLabelText(/^Password$/i), 'StrongPass!2026');
    await user.click(screen.getByRole('button', { name: /Create account/i }));

    // Arrives on OTP Verification screen
    expect(await screen.findByRole('heading', { name: /Verify your email/i })).toBeInTheDocument();

    // Incorrect OTP displays clear error without granting access
    await user.type(screen.getByLabelText(/Verification code/i), '000000');
    await user.click(screen.getByRole('button', { name: /Verify email & continue/i }));
    expect(await screen.findByText(/invalid or has expired/i)).toBeInTheDocument();

    // Resend OTP works
    await user.click(screen.getByRole('button', { name: /Resend verification code/i }));
    expect(await screen.findByText(/A new verification code was sent/i)).toBeInTheDocument();
    expect(resendCalled).toBe(true);

    // Valid OTP verifies & navigates to Dashboard
    await user.clear(screen.getByLabelText(/Verification code/i));
    await user.type(screen.getByLabelText(/Verification code/i), '654321');
    await user.click(screen.getByRole('button', { name: /Verify email & continue/i }));

    expect(await screen.findByRole('heading', { name: /Memory Dashboard/i })).toBeInTheDocument();
    expect(capturedAuthHeader).toBe(`Bearer ${VALID_JWT}`);
    // Strictly zero long-lived tokens written to browser storage in Neon mode
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.getItem('echo_session_token')).toBeNull();
  });

  it('supports email/password login and secure logout', async () => {
    let signedIn = false;
    let signOutCalled = false;

    server.use(
      http.post(`${NEON_URL}/sign-in/email`, async () => {
        signedIn = true;
        return HttpResponse.json(
          {
            token: VALID_JWT,
            user: { id: 'neon-user-123', email: 'analyst@echo.demo', name: 'Elena Rostova', emailVerified: true },
          },
          { headers: { 'set-auth-jwt': VALID_JWT } },
        );
      }),
      http.get(`${NEON_URL}/get-session`, () => {
        if (!signedIn) return HttpResponse.json(null);
        return HttpResponse.json(
          {
            session: {
              id: 'sess-2',
              userId: 'neon-user-123',
              token: VALID_JWT,
              expiresAt: new Date(Date.now() + 900_000).toISOString(),
            },
            user: { id: 'neon-user-123', email: 'analyst@echo.demo', name: 'Elena Rostova', emailVerified: true },
          },
          { headers: { 'set-auth-jwt': VALID_JWT } },
        );
      }),
      http.post(`${NEON_URL}/sign-out`, () => {
        signedIn = false;
        signOutCalled = true;
        return HttpResponse.json({ success: true });
      }),
    );

    const user = userEvent.setup();
    renderNeonApp('/login');

    await user.type(await screen.findByLabelText(/Email address/i), 'analyst@echo.demo');
    await user.type(screen.getByLabelText(/^Password$/i), 'ValidPass!2026');
    await user.click(screen.getByRole('button', { name: /Sign in to Echo/i }));

    expect(await screen.findByRole('heading', { name: /Memory Dashboard/i })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Sign out/i }));
    expect(await screen.findByRole('heading', { name: /Sign in to workspace/i })).toBeInTheDocument();
    await waitFor(() => expect(signOutCalled).toBe(true));
  });

  it('supports OTP-based password reset flow', async () => {
    let requestedEmail: string | null = null;
    let resetPayload: { email: string; otp: string; password: string } | null = null;

    server.use(
      http.post(`${NEON_URL}/email-otp/request-password-reset`, async ({ request }) => {
        const body = (await request.json()) as { email: string };
        requestedEmail = body.email;
        return HttpResponse.json({ success: true });
      }),
      http.post(`${NEON_URL}/email-otp/reset-password`, async ({ request }) => {
        resetPayload = (await request.json()) as { email: string; otp: string; password: string };
        return HttpResponse.json({ success: true });
      }),
    );

    const user = userEvent.setup();
    renderNeonApp('/login');

    await user.click(await screen.findByRole('button', { name: /Forgot password\?/i }));
    await user.type(screen.getByLabelText(/Account email address/i), 'analyst@echo.demo');
    await user.click(screen.getByRole('button', { name: /Send password reset code/i }));

    expect(await screen.findByRole('heading', { name: /Set a new password/i })).toBeInTheDocument();
    expect(requestedEmail).toBe('analyst@echo.demo');

    await user.type(screen.getByLabelText(/Reset code/i), '987654');
    await user.type(screen.getByLabelText(/New password/i), 'NewStrongPass!2026');
    await user.click(screen.getByRole('button', { name: /Reset password/i }));

    expect(await screen.findByText(/Your password has been updated/i)).toBeInTheDocument();
    expect(resetPayload).toEqual({
      email: 'analyst@echo.demo',
      otp: '987654',
      password: 'NewStrongPass!2026',
    });
  });

  it('restores Neon session on browser refresh and auto-refreshes expired JWT on 401', async () => {
    let sessionCalls = 0;
    let summaryCalls = 0;

    server.use(
      http.get(`${NEON_URL}/get-session`, () => {
        sessionCalls += 1;
        const tok = sessionCalls === 1 ? VALID_JWT : REFRESHED_JWT;
        return HttpResponse.json(
          {
            session: {
              id: 'sess-refresh',
              userId: 'neon-user-123',
              token: tok,
              expiresAt: new Date(Date.now() + 900_000).toISOString(),
            },
            user: { id: 'neon-user-123', email: 'analyst@echo.demo', name: 'Elena Rostova', emailVerified: true },
          },
          { headers: { 'set-auth-jwt': tok } },
        );
      }),
      http.get(`${API}/dashboard/summary`, ({ request }) => {
        summaryCalls += 1;
        if (request.headers.get('authorization') === `Bearer ${VALID_JWT}`) {
          return HttpResponse.json(fail('UNAUTHENTICATED', 'Access token has expired.'), { status: 401 });
        }
        if (request.headers.get('authorization') === `Bearer ${REFRESHED_JWT}`) {
          return HttpResponse.json(
            ok({
              documents_processed: 42,
              knowledge_units: 318,
              discoveries_pending: 3,
              active_sources: 2,
              ingestion_status: { queued: 0, processing: 0, completed: 42, failed: 0, skipped: 0 },
              recent_activity: [],
              anomalies: [],
              generated_at: '2026-12-06T00:00:00Z',
            }),
          );
        }
        return HttpResponse.json(fail('UNAUTHENTICATED', 'Bad token'), { status: 401 });
      }),
    );

    renderNeonApp('/');

    // Session restores directly into Dashboard and retries /dashboard/summary after automatic JWT refresh
    expect(await screen.findByText('318')).toBeInTheDocument();
    expect(summaryCalls).toBe(2);
    expect(sessionCalls).toBeGreaterThanOrEqual(2);
  });

  it('logs out cleanly to /login when an unauthorized API response cannot be refreshed', async () => {
    let sessionCalls = 0;
    server.use(
      http.get(`${NEON_URL}/get-session`, () => {
        sessionCalls += 1;
        if (sessionCalls === 1) {
          return HttpResponse.json(
            {
              session: {
                id: 'sess-exp',
                userId: 'neon-user-123',
                token: VALID_JWT,
                expiresAt: new Date(Date.now() + 900_000).toISOString(),
              },
              user: { id: 'neon-user-123', email: 'analyst@echo.demo', name: 'Elena Rostova', emailVerified: true },
            },
            { headers: { 'set-auth-jwt': VALID_JWT } },
          );
        }
        return HttpResponse.json(null);
      }),
      http.post(`${NEON_URL}/sign-out`, () => HttpResponse.json({ success: true })),
      http.get(`${API}/dashboard/summary`, () =>
        HttpResponse.json(fail('UNAUTHENTICATED', 'Session revoked'), { status: 401 }),
      ),
    );

    renderNeonApp('/');

    expect(await screen.findByRole('heading', { name: /Sign in to workspace/i })).toBeInTheDocument();
    expect(screen.getByText(/session is no longer valid/i)).toBeInTheDocument();
  });

  it('shows Organization Access Pending screen when verified Neon user lacks Echo membership (403 ACCESS_PENDING)', async () => {
    server.use(
      http.get(`${NEON_URL}/get-session`, () =>
        HttpResponse.json(
          {
            session: {
              id: 'sess-pending',
              userId: 'neon-new-999',
              token: VALID_JWT,
              expiresAt: new Date(Date.now() + 900_000).toISOString(),
            },
            user: {
              id: 'neon-new-999',
              email: 'newuser@company.com',
              name: 'New User',
              emailVerified: true,
            },
          },
          { headers: { 'set-auth-jwt': VALID_JWT } },
        ),
      ),
      http.get(`${API}/auth/me`, () =>
        HttpResponse.json(
          fail(
            'ACCESS_PENDING',
            'Your email is verified, but organization access is pending administrator approval.',
          ),
          { status: 403 },
        ),
      ),
    );

    renderNeonApp('/');

    expect(await screen.findByRole('heading', { name: /Organization access pending/i })).toBeInTheDocument();
    expect(screen.getByText(/newuser@company\.com/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Check access again/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Sign out/i })).toBeInTheDocument();
  });
});
