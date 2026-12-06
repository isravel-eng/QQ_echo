import { useEffect, useState, type FormEvent } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  BookOpenCheck,
  CheckCircle2,
  KeyRound,
  Lock,
  LogOut,
  MailCheck,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  UserCheck,
  UserPlus,
} from 'lucide-react';
import { Navigate, useLocation, useNavigate } from 'react-router';
import { ErrorPanel } from '../components/ErrorPanel';
import { StatusBadge } from '../components/StatusBadge';
import { Button } from '../components/ui/Button';
import { useAuth } from '../contexts/AuthContext';
import { api, ApiError } from '../services/api';
import { NeonAuthClientError } from '../services/neonAuth';
import type { DemoUserOption } from '../types/api';

type AuthView = 'signin' | 'signup' | 'verify_otp' | 'reset_request' | 'reset_confirm';

export function LoginPage() {
  const {
    authProvider,
    isAuthenticated,
    accessPending,
    login,
    signUp,
    verifyEmailOtp,
    resendEmailOtp,
    requestPasswordReset,
    resetPassword,
    refreshAuth,
    logout,
    sessionNotice,
    clearSessionNotice,
  } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const fromPath =
    (location.state as { from?: { pathname?: string } } | null)?.from?.pathname || '/';

  const isNeonMode = authProvider === 'neon';

  const [view, setView] = useState<AuthView>('signin');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [otp, setOtp] = useState('');
  const [newPassword, setNewPassword] = useState('');

  const [fieldError, setFieldError] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<unknown>(null);
  const [infoNotice, setInfoNotice] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isResending, setIsResending] = useState(false);
  const [isCheckingAccess, setIsCheckingAccess] = useState(false);
  const [needsVerificationPrompt, setNeedsVerificationPrompt] = useState(false);

  const [demoUsers, setDemoUsers] = useState<DemoUserOption[]>([]);
  const [demoNotice, setDemoNotice] = useState<string | null>(null);
  const [demoStatus, setDemoStatus] = useState<'loading' | 'available' | 'disabled' | 'unavailable'>(
    () => (isNeonMode ? 'disabled' : 'loading'),
  );

  // Only query /auth/demo-users when running in Demo Auth mode
  useEffect(() => {
    if (isNeonMode) {
      return;
    }
    const controller = new AbortController();
    api
      .getDemoUsers(controller.signal)
      .then((res) => {
        setDemoUsers(res.items);
        setDemoNotice(res.notice);
        setDemoStatus(res.items.length > 0 ? 'available' : 'unavailable');
      })
      .catch((err) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (err instanceof ApiError && err.status === 404) {
          setDemoUsers([]);
          setDemoNotice(null);
          setDemoStatus('disabled');
          return;
        }
        setDemoUsers([]);
        setDemoNotice(null);
        setDemoStatus('unavailable');
      });

    return () => controller.abort();
  }, [isNeonMode]);

  if (isAuthenticated) {
    return <Navigate to={fromPath} replace />;
  }

  const switchView = (next: AuthView, notice: string | null = null) => {
    setView(next);
    setFieldError(null);
    setSubmitError(null);
    setInfoNotice(notice);
    setNeedsVerificationPrompt(false);
  };

  const handleSignInSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isSubmitting) return;

    const trimmedEmail = email.trim();
    if (!trimmedEmail || !password) {
      setFieldError('Enter both your email address and password.');
      return;
    }

    setFieldError(null);
    setSubmitError(null);
    setInfoNotice(null);
    setNeedsVerificationPrompt(false);
    clearSessionNotice();
    setIsSubmitting(true);

    try {
      await login(trimmedEmail, password);
      navigate(fromPath, { replace: true });
    } catch (err) {
      if (
        err instanceof NeonAuthClientError &&
        err.code.toUpperCase().includes('EMAIL_NOT_VERIFIED')
      ) {
        setNeedsVerificationPrompt(true);
      }
      setSubmitError(err);
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSignUpSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isSubmitting) return;

    const trimmedName = name.trim();
    const trimmedEmail = email.trim();
    if (!trimmedName) {
      setFieldError('Enter your full name.');
      return;
    }
    if (!trimmedEmail || !trimmedEmail.includes('@')) {
      setFieldError('Enter a valid email address.');
      return;
    }
    if (password.length < 8) {
      setFieldError('Password must be at least 8 characters long.');
      return;
    }

    setFieldError(null);
    setSubmitError(null);
    setInfoNotice(null);
    clearSessionNotice();
    setIsSubmitting(true);

    try {
      const result = await signUp({
        name: trimmedName,
        email: trimmedEmail,
        password,
      });
      if (result.requiresEmailVerification) {
        setOtp('');
        switchView(
          'verify_otp',
          `A verification code has been sent to ${trimmedEmail}. Enter the code below to verify your account.`,
        );
      } else {
        await login(trimmedEmail, password);
        navigate(fromPath, { replace: true });
      }
    } catch (err) {
      setSubmitError(err);
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleVerifyOtpSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isSubmitting) return;

    const trimmedEmail = email.trim();
    const trimmedOtp = otp.trim();
    if (!trimmedEmail) {
      setFieldError('Enter the email address you registered with.');
      return;
    }
    if (!trimmedOtp) {
      setFieldError('Enter the verification code sent to your email.');
      return;
    }

    setFieldError(null);
    setSubmitError(null);
    setInfoNotice(null);
    setIsSubmitting(true);

    try {
      await verifyEmailOtp({ email: trimmedEmail, otp: trimmedOtp });
    } catch (err) {
      setSubmitError(err);
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleResendOtp = async () => {
    if (isResending || !email.trim()) return;
    setFieldError(null);
    setSubmitError(null);
    setInfoNotice(null);
    setIsResending(true);

    try {
      await resendEmailOtp(email.trim());
      setInfoNotice(`A new verification code was sent to ${email.trim()}.`);
    } catch (err) {
      setSubmitError(err);
    } finally {
      setIsResending(false);
    }
  };

  const handleResetRequestSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isSubmitting) return;

    const trimmedEmail = email.trim();
    if (!trimmedEmail || !trimmedEmail.includes('@')) {
      setFieldError('Enter the email address associated with your account.');
      return;
    }

    setFieldError(null);
    setSubmitError(null);
    setInfoNotice(null);
    setIsSubmitting(true);

    try {
      await requestPasswordReset(trimmedEmail);
      setOtp('');
      setNewPassword('');
      switchView(
        'reset_confirm',
        `If an account exists for ${trimmedEmail}, a password reset code has been sent.`,
      );
    } catch (err) {
      setSubmitError(err);
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleResetConfirmSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isSubmitting) return;

    const trimmedEmail = email.trim();
    const trimmedOtp = otp.trim();
    if (!trimmedEmail || !trimmedOtp) {
      setFieldError('Enter both your email address and the reset code.');
      return;
    }
    if (newPassword.length < 8) {
      setFieldError('New password must be at least 8 characters long.');
      return;
    }

    setFieldError(null);
    setSubmitError(null);
    setInfoNotice(null);
    setIsSubmitting(true);

    try {
      await resetPassword({
        email: trimmedEmail,
        otp: trimmedOtp,
        password: newPassword,
      });
      setPassword('');
      setNewPassword('');
      setOtp('');
      switchView('signin', 'Your password has been updated. Sign in with your new password.');
    } catch (err) {
      setSubmitError(err);
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleRetryAccess = async () => {
    if (isCheckingAccess) return;
    setIsCheckingAccess(true);
    try {
      await refreshAuth();
    } finally {
      setIsCheckingAccess(false);
    }
  };

  const applyDemoUser = (option: DemoUserOption) => {
    const exactPassword = option.password_hint.trim().split(/\s+/)[0] || '';
    setEmail(option.email.trim());
    setPassword(exactPassword);
    setFieldError(null);
    setSubmitError(null);
  };

  const headingMeta: Record<AuthView, { title: string; subtitle: string }> = {
    signin: {
      title: 'Sign in to workspace',
      subtitle: "Access your organization's verified knowledge archive and discovery feed.",
    },
    signup: {
      title: 'Create your account',
      subtitle: 'Register with email verification. Organization access requires administrator approval.',
    },
    verify_otp: {
      title: 'Verify your email',
      subtitle: 'Enter the one-time verification code sent to your inbox to activate your session.',
    },
    reset_request: {
      title: 'Reset your password',
      subtitle: 'We will send a one-time reset code to your verified email address.',
    },
    reset_confirm: {
      title: 'Set a new password',
      subtitle: 'Enter the reset code from your email and choose a new password.',
    },
  };

  return (
    <div className="min-h-screen bg-canvas grid grid-cols-1 lg:grid-cols-12">
      {/* Left Architectural Brand Column (Desktop) */}
      <aside className="hidden lg:flex lg:col-span-5 flex-col justify-between bg-sidebar text-sidebar-ink p-12 border-r border-sidebar-border">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-accent text-white font-semibold text-base shadow-xs">
            E
          </div>
          <div>
            <div className="editorial-heading text-lg font-semibold text-sidebar-ink leading-tight">
              Project Echo
            </div>
            <div className="text-xs text-sidebar-muted">AI Organizational Memory</div>
          </div>
        </div>

        <div className="space-y-8 max-w-md">
          <div className="space-y-3">
            <p className="text-xs font-semibold tracking-wider text-teal-400 uppercase">
              Institutional Intelligence
            </p>
            <h1 className="editorial-heading text-3xl xl:text-4xl font-semibold leading-tight text-sidebar-ink">
              Organizational memory built for verifiable decisions.
            </h1>
            <p className="text-sm leading-relaxed text-sidebar-muted">
              Surface overlooked historical postmortems, trace decision lineage, and monitor
              operational anomalies backed by exact source passages.
            </p>
          </div>

          <ul className="space-y-4 border-t border-white/10 pt-6 text-xs text-sidebar-muted">
            <li className="flex items-start gap-3">
              <BookOpenCheck
                className="mt-0.5 h-4 w-4 shrink-0 text-teal-400"
                strokeWidth={1.75}
                aria-hidden="true"
              />
              <div>
                <p className="font-semibold text-sidebar-ink">Mandatory Evidence Grounding</p>
                <p className="mt-0.5 leading-relaxed">
                  Every Ask Memory answer cites original source passages with character-level
                  highlighting.
                </p>
              </div>
            </li>
            <li className="flex items-start gap-3">
              <ShieldCheck
                className="mt-0.5 h-4 w-4 shrink-0 text-teal-400"
                strokeWidth={1.75}
                aria-hidden="true"
              />
              <div>
                <p className="font-semibold text-sidebar-ink">Authoritative Anomaly Signals</p>
                <p className="mt-0.5 leading-relaxed">
                  Pretrained Isolation Forest predictions paired with clearly separated read-only
                  narratives.
                </p>
              </div>
            </li>
            <li className="flex items-start gap-3">
              <Lock
                className="mt-0.5 h-4 w-4 shrink-0 text-teal-400"
                strokeWidth={1.75}
                aria-hidden="true"
              />
              <div>
                <p className="font-semibold text-sidebar-ink">Read-Only Policy Enforcement</p>
                <p className="mt-0.5 leading-relaxed">
                  Strict role-based access and row-level isolation enforced exclusively by the
                  backend.
                </p>
              </div>
            </li>
          </ul>
        </div>

        <p className="text-xs text-sidebar-muted">
          Read-only organizational intelligence · Zero client-side secrets
        </p>
      </aside>

      {/* Right Authentication Workspace */}
      <main className="lg:col-span-7 flex flex-col justify-center px-4 py-10 sm:px-8 lg:px-12">
        <div className="mx-auto w-full max-w-md space-y-6">
          {/* Mobile Brand Header */}
          <div className="space-y-2 lg:space-y-1.5">
            <div className="flex items-center gap-3 lg:hidden mb-4">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-sidebar text-white font-semibold text-sm">
                E
              </div>
              <div>
                <div className="editorial-heading text-xl font-semibold text-ink">Project Echo</div>
                <p className="text-xs text-ink-secondary">
                  Organizational Memory &amp; Evidence-Backed Discovery
                </p>
              </div>
            </div>
            <h2 className="editorial-heading text-2xl sm:text-3xl font-semibold text-ink">
              {accessPending ? 'Organization access pending' : headingMeta[view].title}
            </h2>
            <p className="text-sm text-ink-secondary">
              {accessPending
                ? 'Your identity is verified, but an administrator must assign organization membership.'
                : headingMeta[view].subtitle}
            </p>
          </div>

          {/* Session expiry / status notice */}
          {sessionNotice && (
            <div
              role="status"
              className="rounded-xl border border-ochre-border bg-ochre-bg px-4 py-3 text-xs text-ochre-text"
            >
              {sessionNotice}
            </div>
          )}

          {/* Positive progress notice (OTP sent, password updated) */}
          {infoNotice && (
            <div
              role="status"
              className="rounded-xl border border-sage-border bg-sage-bg px-4 py-3 text-xs text-sage-text flex items-start gap-2.5"
            >
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} aria-hidden="true" />
              <span>{infoNotice}</span>
            </div>
          )}

          {/* Organization Access Pending / Account Inactive / Conflict Gate */}
          {accessPending ? (
            <div className="card-surface rounded-2xl p-6 sm:p-8 space-y-5">
              <div className="flex items-start gap-3 rounded-xl border border-ochre-border bg-ochre-bg px-4 py-3.5 text-xs text-ochre-text">
                <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} aria-hidden="true" />
                <div className="space-y-1">
                  <p className="font-semibold">
                    {accessPending.code === 'ACCOUNT_INACTIVE'
                      ? 'Account Inactive'
                      : accessPending.code === 'IDENTITY_CONFLICT'
                        ? 'Identity Linking Conflict'
                        : 'Pending Administrator Approval'}
                  </p>
                  <p className="leading-relaxed">{accessPending.message}</p>
                </div>
              </div>

              {accessPending.email && (
                <div className="rounded-xl border border-border bg-canvas px-4 py-3 text-xs">
                  <span className="text-ink-muted">Verified account:</span>{' '}
                  <span className="font-mono font-semibold text-ink">{accessPending.email}</span>
                </div>
              )}

              <p className="text-xs leading-relaxed text-ink-secondary">
                Project Echo does not automatically assign organizations or administrative roles to
                newly registered accounts. Ask an administrator to grant your verified email
                membership in PostgreSQL, then select <strong>Check access again</strong>.
              </p>

              <div className="flex flex-col gap-2.5 sm:flex-row">
                <Button
                  type="button"
                  variant="primary"
                  size="md"
                  loading={isCheckingAccess}
                  onClick={() => void handleRetryAccess()}
                  className="flex-1"
                  iconLeft={<RefreshCw className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />}
                >
                  Check access again
                </Button>
                <Button
                  type="button"
                  variant="secondary"
                  size="md"
                  onClick={() => logout()}
                  iconLeft={<LogOut className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />}
                >
                  Sign out
                </Button>
              </div>
            </div>
          ) : (
            /* Main Authentication Card */
            <div className="card-surface rounded-2xl p-6 sm:p-8 space-y-6">
              {/* Mode Toggle Tabs for Neon Auth (Sign In / Create Account) */}
              {isNeonMode && (view === 'signin' || view === 'signup') && (
                <div
                  role="tablist"
                  aria-label="Authentication mode"
                  className="grid grid-cols-2 rounded-xl border border-border bg-surface-recessed p-1"
                >
                  <button
                    type="button"
                    role="tab"
                    aria-selected={view === 'signin'}
                    onClick={() => switchView('signin')}
                    className={`min-h-[38px] rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
                      view === 'signin'
                        ? 'bg-surface text-ink shadow-xs'
                        : 'text-ink-secondary hover:text-ink'
                    }`}
                  >
                    Sign In
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={view === 'signup'}
                    onClick={() => switchView('signup')}
                    className={`min-h-[38px] rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
                      view === 'signup'
                        ? 'bg-surface text-ink shadow-xs'
                        : 'text-ink-secondary hover:text-ink'
                    }`}
                  >
                    Create Account
                  </button>
                </div>
              )}

              {/* Demo Mode Notices (strictly Demo mode only) */}
              {!isNeonMode && demoStatus === 'available' && (
                <div className="rounded-xl border border-ochre-border bg-ochre-bg px-4 py-3 flex items-start gap-2.5">
                  <ShieldAlert
                    className="mt-0.5 h-4 w-4 shrink-0 text-ochre-text"
                    strokeWidth={1.75}
                    aria-hidden="true"
                  />
                  <div className="text-xs leading-relaxed text-ochre-text">
                    <p className="font-semibold">
                      Demo Authentication — Local/Development Mode Only
                    </p>
                    <p className="mt-0.5 text-ochre-text/90">
                      {demoNotice ||
                        'Uses seeded synthetic accounts for development and evaluation. Never use real production credentials.'}
                    </p>
                  </div>
                </div>
              )}

              {!isNeonMode && demoStatus === 'unavailable' && (
                <div
                  role="status"
                  className="rounded-xl border border-border-strong bg-canvas px-4 py-3 flex items-start gap-2.5"
                >
                  <ShieldAlert
                    className="mt-0.5 h-4 w-4 shrink-0 text-ink-secondary"
                    strokeWidth={1.75}
                    aria-hidden="true"
                  />
                  <div className="text-xs leading-relaxed text-ink-secondary">
                    <p className="font-semibold text-ink">Demo accounts currently unavailable</p>
                    <p className="mt-0.5">
                      Could not load seeded demo accounts from the API. Verify the backend is
                      running and seeded before signing in.
                    </p>
                  </div>
                </div>
              )}

              {!isNeonMode && demoStatus === 'disabled' && (
                <div
                  role="status"
                  className="rounded-xl border border-border bg-canvas px-4 py-3 text-xs leading-relaxed text-ink-secondary"
                >
                  Demo account directory is disabled by the server. Sign in with your configured
                  account credentials.
                </div>
              )}

              {/* VIEW 1: SIGN IN */}
              {view === 'signin' && (
                <form onSubmit={handleSignInSubmit} className="space-y-4" noValidate>
                  <div>
                    <label htmlFor="login-email" className="block text-xs font-semibold text-ink">
                      Email address
                    </label>
                    <input
                      id="login-email"
                      name="email"
                      type="email"
                      autoComplete="email"
                      required
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder={isNeonMode ? 'you@organization.com' : 'analyst@echo.demo'}
                      className="echo-input mt-1.5"
                    />
                  </div>

                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <label htmlFor="login-password" className="block text-xs font-semibold text-ink">
                        Password
                      </label>
                      {isNeonMode && (
                        <button
                          type="button"
                          onClick={() => switchView('reset_request')}
                          className="text-xs font-medium text-accent hover:underline cursor-pointer"
                        >
                          Forgot password?
                        </button>
                      )}
                    </div>
                    <input
                      id="login-password"
                      name="password"
                      type="password"
                      autoComplete={!isNeonMode && demoStatus === 'available' ? 'off' : 'current-password'}
                      required
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="Enter password"
                      className="echo-input mt-1.5"
                    />
                  </div>

                  {fieldError && (
                    <p role="alert" className="text-xs font-medium text-crimson-text">
                      {fieldError}
                    </p>
                  )}

                  {submitError !== null && (
                    <ErrorPanel error={submitError} title="Sign-in failed" />
                  )}

                  {isNeonMode && needsVerificationPrompt && (
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-info-border bg-info-bg px-3.5 py-2.5 text-xs text-info-text">
                      <span>Need to verify your email with an OTP code?</span>
                      <button
                        type="button"
                        onClick={() => switchView('verify_otp')}
                        className="font-semibold underline cursor-pointer"
                      >
                        Enter verification code
                      </button>
                    </div>
                  )}

                  <Button
                    type="submit"
                    variant="primary"
                    size="lg"
                    loading={isSubmitting}
                    className="w-full"
                    iconLeft={<KeyRound className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />}
                    iconRight={<ArrowRight className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />}
                  >
                    {isSubmitting ? 'Signing in...' : 'Sign in to Echo'}
                  </Button>
                </form>
              )}

              {/* VIEW 2: CREATE ACCOUNT (NEON MODE) */}
              {isNeonMode && view === 'signup' && (
                <form onSubmit={handleSignUpSubmit} className="space-y-4" noValidate>
                  <div>
                    <label htmlFor="signup-name" className="block text-xs font-semibold text-ink">
                      Full name
                    </label>
                    <input
                      id="signup-name"
                      name="name"
                      type="text"
                      autoComplete="name"
                      required
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      placeholder="Priya Nair"
                      className="echo-input mt-1.5"
                    />
                  </div>

                  <div>
                    <label htmlFor="signup-email" className="block text-xs font-semibold text-ink">
                      Work email address
                    </label>
                    <input
                      id="signup-email"
                      name="email"
                      type="email"
                      autoComplete="email"
                      required
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="you@organization.com"
                      className="echo-input mt-1.5"
                    />
                  </div>

                  <div>
                    <label htmlFor="signup-password" className="block text-xs font-semibold text-ink">
                      Password
                    </label>
                    <input
                      id="signup-password"
                      name="password"
                      type="password"
                      autoComplete="new-password"
                      required
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="Minimum 8 characters"
                      className="echo-input mt-1.5"
                    />
                  </div>

                  {fieldError && (
                    <p role="alert" className="text-xs font-medium text-crimson-text">
                      {fieldError}
                    </p>
                  )}

                  {submitError !== null && (
                    <ErrorPanel error={submitError} title="Registration failed" />
                  )}

                  <Button
                    type="submit"
                    variant="primary"
                    size="lg"
                    loading={isSubmitting}
                    className="w-full"
                    iconLeft={<UserPlus className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />}
                  >
                    {isSubmitting ? 'Creating account...' : 'Create account'}
                  </Button>
                </form>
              )}

              {/* VIEW 3: EMAIL OTP VERIFICATION (NEON MODE) */}
              {isNeonMode && view === 'verify_otp' && (
                <form onSubmit={handleVerifyOtpSubmit} className="space-y-4" noValidate>
                  <div>
                    <label htmlFor="otp-email" className="block text-xs font-semibold text-ink">
                      Email address
                    </label>
                    <input
                      id="otp-email"
                      name="email"
                      type="email"
                      required
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="you@organization.com"
                      className="echo-input mt-1.5"
                    />
                  </div>

                  <div>
                    <label htmlFor="otp-code" className="block text-xs font-semibold text-ink">
                      Verification code (OTP)
                    </label>
                    <input
                      id="otp-code"
                      name="otp"
                      type="text"
                      inputMode="numeric"
                      autoComplete="one-time-code"
                      required
                      value={otp}
                      onChange={(e) => setOtp(e.target.value)}
                      placeholder="Enter 6-digit code"
                      className="echo-input mt-1.5 font-mono tracking-widest tabular-nums"
                    />
                  </div>

                  {fieldError && (
                    <p role="alert" className="text-xs font-medium text-crimson-text">
                      {fieldError}
                    </p>
                  )}

                  {submitError !== null && (
                    <ErrorPanel error={submitError} title="Verification failed" />
                  )}

                  <Button
                    type="submit"
                    variant="primary"
                    size="lg"
                    loading={isSubmitting}
                    className="w-full"
                    iconLeft={<MailCheck className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />}
                  >
                    {isSubmitting ? 'Verifying...' : 'Verify email & continue'}
                  </Button>

                  <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs">
                    <button
                      type="button"
                      disabled={isResending}
                      onClick={() => void handleResendOtp()}
                      className="font-semibold text-accent hover:underline disabled:opacity-50 cursor-pointer"
                    >
                      {isResending ? 'Resending code...' : 'Resend verification code'}
                    </button>
                    <button
                      type="button"
                      onClick={() => switchView('signin')}
                      className="inline-flex items-center gap-1 text-ink-secondary hover:text-ink cursor-pointer"
                    >
                      <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                      Back to sign in
                    </button>
                  </div>
                </form>
              )}

              {/* VIEW 4: PASSWORD RESET REQUEST (NEON MODE) */}
              {isNeonMode && view === 'reset_request' && (
                <form onSubmit={handleResetRequestSubmit} className="space-y-4" noValidate>
                  <div>
                    <label htmlFor="reset-email" className="block text-xs font-semibold text-ink">
                      Account email address
                    </label>
                    <input
                      id="reset-email"
                      name="email"
                      type="email"
                      autoComplete="email"
                      required
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="you@organization.com"
                      className="echo-input mt-1.5"
                    />
                  </div>

                  {fieldError && (
                    <p role="alert" className="text-xs font-medium text-crimson-text">
                      {fieldError}
                    </p>
                  )}

                  {submitError !== null && (
                    <ErrorPanel error={submitError} title="Reset request failed" />
                  )}

                  <Button
                    type="submit"
                    variant="primary"
                    size="lg"
                    loading={isSubmitting}
                    className="w-full"
                  >
                    {isSubmitting ? 'Sending reset code...' : 'Send password reset code'}
                  </Button>

                  <div className="flex justify-center pt-1">
                    <button
                      type="button"
                      onClick={() => switchView('signin')}
                      className="inline-flex items-center gap-1 text-xs font-medium text-ink-secondary hover:text-ink cursor-pointer"
                    >
                      <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                      Back to sign in
                    </button>
                  </div>
                </form>
              )}

              {/* VIEW 5: PASSWORD RESET CONFIRM WITH OTP (NEON MODE) */}
              {isNeonMode && view === 'reset_confirm' && (
                <form onSubmit={handleResetConfirmSubmit} className="space-y-4" noValidate>
                  <div>
                    <label htmlFor="reset-confirm-email" className="block text-xs font-semibold text-ink">
                      Email address
                    </label>
                    <input
                      id="reset-confirm-email"
                      name="email"
                      type="email"
                      required
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      className="echo-input mt-1.5"
                    />
                  </div>

                  <div>
                    <label htmlFor="reset-otp" className="block text-xs font-semibold text-ink">
                      Reset code (OTP)
                    </label>
                    <input
                      id="reset-otp"
                      name="otp"
                      type="text"
                      inputMode="numeric"
                      autoComplete="one-time-code"
                      required
                      value={otp}
                      onChange={(e) => setOtp(e.target.value)}
                      placeholder="Enter 6-digit code"
                      className="echo-input mt-1.5 font-mono tracking-widest tabular-nums"
                    />
                  </div>

                  <div>
                    <label htmlFor="reset-new-password" className="block text-xs font-semibold text-ink">
                      New password
                    </label>
                    <input
                      id="reset-new-password"
                      name="newPassword"
                      type="password"
                      autoComplete="new-password"
                      required
                      value={newPassword}
                      onChange={(e) => setNewPassword(e.target.value)}
                      placeholder="Minimum 8 characters"
                      className="echo-input mt-1.5"
                    />
                  </div>

                  {fieldError && (
                    <p role="alert" className="text-xs font-medium text-crimson-text">
                      {fieldError}
                    </p>
                  )}

                  {submitError !== null && (
                    <ErrorPanel error={submitError} title="Password reset failed" />
                  )}

                  <Button
                    type="submit"
                    variant="primary"
                    size="lg"
                    loading={isSubmitting}
                    className="w-full"
                  >
                    {isSubmitting ? 'Updating password...' : 'Reset password'}
                  </Button>

                  <div className="flex justify-center pt-1">
                    <button
                      type="button"
                      onClick={() => switchView('signin')}
                      className="inline-flex items-center gap-1 text-xs font-medium text-ink-secondary hover:text-ink cursor-pointer"
                    >
                      <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                      Back to sign in
                    </button>
                  </div>
                </form>
              )}

              {/* Seeded Demo Users Quick-Fill (strictly Demo mode only) */}
              {!isNeonMode && demoStatus === 'available' && demoUsers.length > 0 && (
                <div className="border-t border-border pt-5 space-y-3">
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-ink-secondary">
                    <UserCheck className="h-3.5 w-3.5 text-accent" strokeWidth={1.75} aria-hidden="true" />
                    <span>Seeded demo accounts (click to fill)</span>
                  </div>
                  <div className="space-y-2">
                    {demoUsers.map((option) => (
                      <button
                        key={option.email}
                        type="button"
                        onClick={() => applyDemoUser(option)}
                        className="flex w-full items-center justify-between gap-3 rounded-xl border border-border bg-canvas px-4 py-3 text-left hover:border-accent hover:bg-accent-soft/50 transition-colors cursor-pointer"
                      >
                        <div className="min-w-0">
                          <div className="truncate text-xs font-semibold text-ink">{option.name}</div>
                          <div className="truncate font-mono text-[11px] text-ink-muted">
                            {option.email}
                          </div>
                        </div>
                        <StatusBadge status={option.role} />
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          <p className="text-center text-xs text-ink-muted lg:hidden">
            Read-only organizational memory archive · Access enforced by backend policies
          </p>
        </div>
      </main>
    </div>
  );
}
