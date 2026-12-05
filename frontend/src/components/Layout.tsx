import {
  Clock3,
  FileUp,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquareText,
  PlugZap,
  Settings,
  Sparkles,
  X,
} from 'lucide-react';
import { useEffect, useState, type ComponentType } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router';
import { useAuth } from '../contexts/AuthContext';
import { ModeBanner } from './ModeBanner';
import { StatusBadge } from './StatusBadge';

interface NavItem {
  to: string;
  label: string;
  icon: ComponentType<{ className?: string; strokeWidth?: number; 'aria-hidden'?: boolean }>;
  end?: boolean;
}

const NAV_ITEMS: NavItem[] = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/ask', label: 'Ask Memory', icon: MessageSquareText },
  { to: '/discoveries', label: 'Discoveries', icon: Sparkles },
  { to: '/timeline', label: 'Timeline & Decisions', icon: Clock3 },
  { to: '/documents', label: 'Documents', icon: FileUp },
  { to: '/sources', label: 'Sources', icon: PlugZap },
  { to: '/settings', label: 'Settings', icon: Settings },
];

export function Layout() {
  const { user, organization, mode, logout } = useAuth();
  const [openMenuPath, setOpenMenuPath] = useState<string | null>(null);
  const location = useLocation();
  const navigate = useNavigate();

  const mobileMenuOpen = openMenuPath === location.pathname;
  const closeMobileMenu = () => setOpenMenuPath(null);
  const toggleMobileMenu = () =>
    setOpenMenuPath((prev) => (prev === location.pathname ? null : location.pathname));

  // Close mobile drawer on Escape
  useEffect(() => {
    if (!mobileMenuOpen) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpenMenuPath(null);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [mobileMenuOpen]);

  const handleSignOut = () => {
    logout();
    navigate('/login', { replace: true });
  };

  const renderNavLinks = () => (
    <nav aria-label="Primary navigation" className="flex-1 space-y-1 px-3 py-4">
      {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
        <NavLink
          key={to}
          to={to}
          end={end}
          className={({ isActive }) =>
            `group relative flex items-center gap-3 rounded-sm px-3 py-2.5 text-[13.5px] font-medium transition-colors ${
              isActive
                ? 'bg-sidebar-hover text-white'
                : 'text-sidebar-muted hover:bg-sidebar-hover/70 hover:text-white'
            }`
          }
        >
          {({ isActive }) => (
            <>
              {isActive && (
                <span
                  aria-hidden="true"
                  className="absolute inset-y-1.5 left-0 w-[3px] rounded-r bg-accent"
                />
              )}
              <Icon
                className={`h-4 w-4 shrink-0 ${
                  isActive ? 'text-white' : 'text-sidebar-muted group-hover:text-white'
                }`}
                strokeWidth={1.5}
                aria-hidden={true}
              />
              <span>{label}</span>
            </>
          )}
        </NavLink>
      ))}
    </nav>
  );

  return (
    <div className="min-h-screen bg-canvas text-ink flex">
      {/* Skip link for keyboard navigation */}
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded focus:bg-accent focus:px-3 focus:py-2 focus:text-xs focus:font-medium focus:text-white"
      >
        Skip to main content
      </a>

      {/* Desktop persistent sidebar */}
      <aside
        aria-label="Sidebar"
        className="hidden lg:flex lg:w-64 lg:shrink-0 lg:flex-col bg-sidebar text-white border-r border-sidebar-border"
      >
        <div className="flex h-16 items-center gap-3 border-b border-sidebar-border px-5">
          <div
            aria-hidden="true"
            className="flex h-7 w-7 items-center justify-center rounded-sm border border-accent/60 bg-accent/20 text-xs font-semibold tracking-tight text-white"
          >
            E
          </div>
          <div className="min-w-0">
            <div className="editorial-heading text-base font-semibold tracking-tight text-white">
              Project Echo
            </div>
            <div className="truncate text-[11px] text-sidebar-muted">
              Organizational Memory
            </div>
          </div>
        </div>

        {renderNavLinks()}

        <div className="border-t border-sidebar-border px-4 py-4 space-y-3">
          {organization && (
            <div className="text-xs">
              <div className="text-[10px] tracking-wider text-sidebar-muted uppercase">
                Organization
              </div>
              <div className="mt-0.5 truncate font-medium text-white">
                {organization.name}
              </div>
            </div>
          )}
          <div className="text-[11px] leading-relaxed text-sidebar-muted">
            Read-only intelligence. Never executes automated production actions.
          </div>
        </div>
      </aside>

      {/* Mobile slide-over drawer */}
      {mobileMenuOpen && (
        <div
          className="fixed inset-0 z-40 flex lg:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="Mobile navigation menu"
        >
          <div
            className="fixed inset-0 bg-ink/50"
            onClick={closeMobileMenu}
            aria-hidden="true"
          />
          <div className="relative z-10 flex w-64 max-w-[80vw] flex-col bg-sidebar text-white shadow-xl">
            <div className="flex h-16 items-center justify-between border-b border-sidebar-border px-5">
              <span className="editorial-heading text-base font-semibold text-white">
                Project Echo
              </span>
              <button
                type="button"
                onClick={closeMobileMenu}
                aria-label="Close navigation menu"
                className="rounded p-1.5 text-sidebar-muted hover:bg-sidebar-hover hover:text-white"
              >
                <X className="h-5 w-5" strokeWidth={1.5} aria-hidden="true" />
              </button>
            </div>
            {renderNavLinks()}
          </div>
        </div>
      )}

      {/* Main content shell */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex min-h-16 flex-wrap items-center justify-between gap-3 border-b border-border bg-surface/95 px-4 py-2.5 backdrop-blur-xs sm:px-6 lg:px-8">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={toggleMobileMenu}
              aria-expanded={mobileMenuOpen}
              aria-label="Toggle navigation menu"
              className="inline-flex items-center justify-center rounded border border-border bg-surface p-2 text-ink-secondary hover:bg-surface-recessed hover:text-ink lg:hidden"
            >
              <Menu className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
            </button>

            <ModeBanner mode={mode} />
          </div>

          <div className="flex items-center gap-3">
            {user && (
              <div className="flex items-center gap-2.5 text-right">
                <div className="hidden sm:block">
                  <div className="text-xs font-medium text-ink">{user.name}</div>
                  <div className="text-[11px] text-ink-muted">{user.email}</div>
                </div>
                <StatusBadge status={user.role} />
              </div>
            )}

            <button
              type="button"
              onClick={handleSignOut}
              aria-label="Sign out"
              className="inline-flex items-center gap-1.5 rounded border border-border bg-surface px-2.5 py-1.5 text-xs font-medium text-ink-secondary hover:border-border-strong hover:bg-surface-recessed hover:text-ink"
            >
              <LogOut className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
              <span className="hidden sm:inline">Sign out</span>
            </button>
          </div>
        </header>

        <main
          id="main-content"
          tabIndex={-1}
          className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6 lg:px-8 lg:py-8 focus:outline-none"
        >
          <Outlet />
        </main>
      </div>
    </div>
  );
}
