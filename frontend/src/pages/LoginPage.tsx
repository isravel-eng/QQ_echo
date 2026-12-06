import { useEffect, useState, type FormEvent } from 'react';
import {
  ArrowRight,
  BookOpenCheck,
  KeyRound,
  Lock,
  ShieldAlert,
  ShieldCheck,
  UserCheck,
} from 'lucide-react';
import { Navigate, useLocation, useNavigate } from 'react-router';
import { ErrorPanel } from '../components/ErrorPanel';
import { StatusBadge } from '../components/StatusBadge';
import { Button } from '../components/ui/Button';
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
  const [demoStatus, setDemoStatus] = useState<'loading' | 'available' | 'disabled' | 'unavailable'>(
    'loading',
  );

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
    const exactPassword = option.password_hint.trim().split(/\s+/)[0] || '';
    setEmail(option.email.trim());
    setPassword(exactPassword);
    setFieldError(null);
    setSubmitError(null);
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
          {/* Mobile & Compact Brand Header */}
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
              Sign in to workspace
            </h2>
            <p className="text-sm text-ink-secondary">
              Access your organization&apos;s verified knowledge archive and discovery feed.
            </p>
          </div>

          {/* Session expiry notice */}
          {sessionNotice && (
            <div
              role="status"
              className="rounded-xl border border-ochre-border bg-ochre-bg px-4 py-3 text-xs text-ochre-text"
            >
              {sessionNotice}
            </div>
          )}

          {/* Main Sign-in Card */}
          <div className="card-surface rounded-2xl p-6 sm:p-8 space-y-6">
            {demoStatus === 'available' && (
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

            {demoStatus === 'unavailable' && (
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
                    Could not load seeded demo accounts from the API. Verify the backend is running
                    and seeded before signing in.
                  </p>
                </div>
              </div>
            )}

            {demoStatus === 'disabled' && (
              <div
                role="status"
                className="rounded-xl border border-border bg-canvas px-4 py-3 text-xs leading-relaxed text-ink-secondary"
              >
                Demo account directory is disabled by the server. Sign in with your configured
                account credentials.
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-4" noValidate>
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
                  placeholder="analyst@echo.demo"
                  className="echo-input mt-1.5"
                />
              </div>

              <div>
                <label htmlFor="login-password" className="block text-xs font-semibold text-ink">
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

            {/* Seeded Demo Users Quick-Fill */}
            {demoStatus === 'available' && demoUsers.length > 0 && (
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

          <p className="text-center text-xs text-ink-muted lg:hidden">
            Read-only organizational memory archive · Access enforced by backend policies
          </p>
        </div>
      </main>
    </div>
  );
}
