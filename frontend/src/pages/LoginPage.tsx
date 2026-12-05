import { useEffect, useState, type FormEvent } from 'react';
import { ArrowRight, KeyRound, Loader2, ShieldAlert, UserCheck } from 'lucide-react';
import { Navigate, useLocation, useNavigate } from 'react-router';
import { ErrorPanel } from '../components/ErrorPanel';
import { StatusBadge } from '../components/StatusBadge';
import { useAuth } from '../contexts/AuthContext';
import { api, ApiError } from '../services/api';
import type { DemoUserOption } from '../types/api';

export function LoginPage() {
  const { isAuthenticated, login, sessionNotice, clearSessionNotice } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const fromPath =
    (location.state as { from?: { pathname?: string } } | null)?.from?.pathname || '/';

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<unknown>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const [demoUsers, setDemoUsers] = useState<DemoUserOption[]>([]);
  const [demoNotice, setDemoNotice] = useState<string | null>(null);
  const [demoStatus, setDemoStatus] = useState<'loading' | 'available' | 'disabled' | 'unavailable'>('loading');

  useEffect(() => {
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
        // 404 outside demo mode is expected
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
  }, []);

  if (isAuthenticated) {
    return <Navigate to={fromPath} replace />;
  }

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isSubmitting) return;

    const trimmedEmail = email.trim();
    if (!trimmedEmail || !password) {
      setFieldError('Enter both your email address and password.');
      return;
    }

    setFieldError(null);
    setSubmitError(null);
    clearSessionNotice();
    setIsSubmitting(true);

    try {
      await login(trimmedEmail, password);
      navigate(fromPath, { replace: true });
    } catch (err) {
      setSubmitError(err);
    } finally {
      setIsSubmitting(false);
    }
  };

  const applyDemoUser = (option: DemoUserOption) => {
    // Use exact API-advertised demo credentials (strip any trailing annotation defensively).
    const exactPassword = option.password_hint.trim().split(/\s+/)[0] || '';
    setEmail(option.email.trim());
    setPassword(exactPassword);
    setFieldError(null);
    setSubmitError(null);
  };

  return (
    <div className="min-h-screen bg-canvas flex flex-col justify-center px-4 py-12 sm:px-6 lg:px-8">
      <div className="mx-auto w-full max-w-md space-y-6">
        {/* Editorial masthead */}
        <div className="space-y-2 text-center">
          <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-sm bg-sidebar text-sm font-semibold text-white">
            E
          </div>
          <h1 className="editorial-heading text-3xl font-semibold text-ink">Project Echo</h1>
          <p className="text-sm text-ink-secondary">
            Organizational Memory &amp; Evidence-Backed Discovery
          </p>
        </div>

        {/* Session expiry notice */}
        {sessionNotice && (
          <div
            role="status"
            className="rounded-md border border-ochre-border bg-ochre-bg px-4 py-3 text-xs text-ochre-text"
          >
            {sessionNotice}
          </div>
        )}

        {/* Main sign-in card */}
        <div className="card-surface rounded-md p-6 sm:p-8 space-y-6">
          {demoStatus === 'available' && (
            <div className="rounded border border-ochre-border bg-ochre-bg px-3.5 py-2.5 flex items-start gap-2.5">
              <ShieldAlert
                className="mt-0.5 h-4 w-4 shrink-0 text-ochre-text"
                strokeWidth={1.5}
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

          {demoStatus === 'unavailable' && (
            <div
              role="status"
              className="rounded border border-border-strong bg-recessed px-3.5 py-2.5 flex items-start gap-2.5"
            >
              <ShieldAlert
                className="mt-0.5 h-4 w-4 shrink-0 text-ink-secondary"
                strokeWidth={1.5}
                aria-hidden="true"
              />
              <div className="text-xs leading-relaxed text-ink-secondary">
                <p className="font-semibold text-ink">Demo accounts currently unavailable</p>
                <p className="mt-0.5">
                  Could not load seeded demo accounts from the API. Verify the backend is running
                  and seeded before signing in.
                </p>
              </div>
            </div>
          )}

          {demoStatus === 'disabled' && (
            <div
              role="status"
              className="rounded border border-border bg-recessed px-3.5 py-2.5 text-xs leading-relaxed text-ink-secondary"
            >
              Demo account directory is disabled by the server. Sign in with your configured account
              credentials.
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4" noValidate>
            <div>
              <label htmlFor="login-email" className="block text-xs font-medium text-ink">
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
                placeholder="analyst@echo.demo"
                className="mt-1.5 block w-full rounded border border-border-strong bg-surface px-3 py-2 text-sm text-ink placeholder:text-ink-muted focus:border-accent"
              />
            </div>

            <div>
              <label htmlFor="login-password" className="block text-xs font-medium text-ink">
                Password
              </label>
              <input
                id="login-password"
                name="password"
                type="password"
                autoComplete={demoStatus === 'available' ? 'off' : 'current-password'}
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter password"
                className="mt-1.5 block w-full rounded border border-border-strong bg-surface px-3 py-2 text-sm text-ink placeholder:text-ink-muted focus:border-accent"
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

            <button
              type="submit"
              disabled={isSubmitting}
              className="flex w-full items-center justify-center gap-2 rounded bg-accent px-4 py-2.5 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-60"
            >
              {isSubmitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.5} aria-hidden="true" />
                  Signing in...
                </>
              ) : (
                <>
                  <KeyRound className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
                  Sign in to Echo
                  <ArrowRight className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
                </>
              )}
            </button>
          </form>

          {/* Seeded Demo Users Quick-Fill */}
          {demoStatus === 'available' && demoUsers.length > 0 && (
            <div className="border-t border-border pt-5 space-y-3">
              <div className="flex items-center gap-1.5 text-[11px] font-medium tracking-wider text-ink-muted uppercase">
                <UserCheck className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
                <span>Seeded demo accounts (click to fill)</span>
              </div>
              <div className="space-y-2">
                {demoUsers.map((option) => (
                  <button
                    key={option.email}
                    type="button"
                    onClick={() => applyDemoUser(option)}
                    className="flex w-full items-center justify-between gap-3 rounded border border-border bg-canvas px-3.5 py-2.5 text-left hover:border-accent hover:bg-accent-soft/40"
                  >
                    <div className="min-w-0">
                      <div className="truncate text-xs font-medium text-ink">{option.name}</div>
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

        <p className="text-center text-xs text-ink-muted">
          Read-only organizational memory archive · Access enforced by backend policies
        </p>
      </div>
    </div>
  );
}
