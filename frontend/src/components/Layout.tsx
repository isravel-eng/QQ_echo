import {
  Clock3,
  FileUp,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquareText,
  PlugZap,
  Settings,
  ShieldCheck,
  Sparkles,
  X,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router';
import { useAuth } from '../contexts/AuthContext';
import { ModeBanner } from './ModeBanner';
import { StatusBadge } from './StatusBadge';

interface NavItem {
  to: string;
  label: string;
  icon: typeof LayoutDashboard;
  end?: boolean;
}

interface NavGroup {
  title: string;
  items: NavItem[];
}

const NAV_GROUPS: NavGroup[] = [
  {
    title: 'Overview',
    items: [{ to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true }],
  },
  {
    title: 'Intelligence',
    items: [
      { to: '/ask', label: 'Ask Memory', icon: MessageSquareText },
      { to: '/discoveries', label: 'Discoveries', icon: Sparkles },
      { to: '/timeline', label: 'Timeline & Decisions', icon: Clock3 },
    ],
  },
  {
    title: 'Knowledge',
    items: [
      { to: '/documents', label: 'Documents', icon: FileUp },
      { to: '/sources', label: 'Sources', icon: PlugZap },
    ],
  },
  {
    title: 'Administration',
    items: [{ to: '/settings', label: 'Settings', icon: Settings }],
  },
];

function getRouteContext(pathname: string): { section: string; title: string } {
  if (pathname === '/') return { section: 'Overview', title: 'Memory Dashboard' };
  if (pathname.startsWith('/ask')) return { section: 'Intelligence', title: 'Ask Memory' };
  if (pathname.startsWith('/discoveries/')) {
    return { section: 'Intelligence', title: 'Discovery Comparison' };
  }
  if (pathname.startsWith('/discoveries')) {
    return { section: 'Intelligence', title: 'Forgotten Knowledge' };
  }
  if (pathname.startsWith('/timeline')) {
    return { section: 'Intelligence', title: 'Timeline & Decisions' };
  }
  if (pathname.startsWith('/decisions/')) {
    return { section: 'Intelligence', title: 'Decision Record' };
  }
  if (pathname.startsWith('/evidence/')) {
    return { section: 'Evidence', title: 'Source Evidence Viewer' };
  }
  if (pathname.startsWith('/documents')) return { section: 'Knowledge', title: 'Documents & Upload' };
  if (pathname.startsWith('/sources')) return { section: 'Knowledge', title: 'Sources & Connectors' };
  if (pathname.startsWith('/settings')) return { section: 'Administration', title: 'Settings & Governance' };
  return { section: 'Workspace', title: 'Project Echo' };
}

function getInitials(name?: string | null): string {
  if (!name) return 'U';
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return 'U';
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

export function Layout() {
  const { user, organization, mode, logout } = useAuth();
  const [mobileOpen, setMobileOpen] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();

  const routeCtx = getRouteContext(location.pathname);

  useEffect(() => {
    if (!mobileOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setMobileOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [mobileOpen]);

  const handleLogout = () => {
    logout();
    navigate('/login', { replace: true });
  };

  const renderNavGroups = (onNavigate?: () => void) => (
    <nav aria-label="Primary navigation" className="flex-1 overflow-y-auto px-3.5 py-5 space-y-6">
      {NAV_GROUPS.map((group) => (
        <div key={group.title} className="space-y-1.5">
          <div className="px-3 text-[11px] font-semibold tracking-wider text-sidebar-muted/75 uppercase">
            {group.title}
          </div>
          <ul className="space-y-1">
            {group.items.map(({ to, label, icon: Icon, end }) => (
              <li key={to}>
                <NavLink
                  to={to}
                  end={end}
                  onClick={onNavigate}
                  className={({ isActive }) =>
                    `group flex min-h-[40px] items-center gap-3 rounded-lg px-3 py-2 text-[13.5px] font-medium transition-colors ${
                      isActive
                        ? 'bg-sidebar-active text-sidebar-ink shadow-xs ring-1 ring-white/10'
                        : 'text-sidebar-muted hover:bg-sidebar-hover/70 hover:text-sidebar-ink'
                    }`
                  }
                >
                  {({ isActive }) => (
                    <>
                      <Icon
                        className={`h-[18px] w-[18px] shrink-0 transition-colors ${
                          isActive
                            ? 'text-teal-400'
                            : 'text-sidebar-muted group-hover:text-sidebar-ink'
                        }`}
                        strokeWidth={1.75}
                        aria-hidden="true"
                      />
                      <span className="truncate">{label}</span>
                    </>
                  )}
                </NavLink>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </nav>
  );

  const renderBrandHeader = () => (
    <div className="flex h-16 items-center gap-3 border-b border-white/10 px-5">
      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-accent text-white font-semibold text-sm shadow-xs">
        E
      </div>
      <div className="min-w-0">
        <div className="editorial-heading truncate text-base font-semibold text-sidebar-ink leading-tight">
          Project Echo
        </div>
        <div className="truncate text-[11px] text-sidebar-muted">
          Organizational Memory
        </div>
      </div>
    </div>
  );

  const renderSidebarFooter = () => (
    <div className="border-t border-white/10 p-4 space-y-2.5">
      <div className="rounded-lg bg-sidebar-surface/75 px-3 py-2.5 border border-white/5">
        <div className="truncate text-xs font-semibold text-sidebar-ink">
          {organization?.name ?? 'Echo Workspace'}
        </div>
        <div className="mt-1 flex items-center gap-1.5 text-[11px] text-sidebar-muted">
          <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-teal-400" strokeWidth={1.75} aria-hidden="true" />
          <span className="truncate">Read-only intelligence</span>
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-canvas text-ink flex">
      {/* Skip to main content */}
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-lg focus:bg-accent focus:px-4 focus:py-2.5 focus:text-xs focus:font-semibold focus:text-white focus:shadow-lg"
      >
        Skip to main content
      </a>

      {/* Desktop Left Sidebar */}
      <aside className="hidden lg:flex lg:w-[252px] lg:shrink-0 lg:flex-col bg-sidebar text-sidebar-ink border-r border-sidebar-border sticky top-0 h-screen">
        {renderBrandHeader()}
        {renderNavGroups()}
        {renderSidebarFooter()}
      </aside>

      {/* Mobile Navigation Drawer */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 flex lg:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="Mobile navigation menu"
        >
          <div
            className="fixed inset-0 bg-sidebar/65 backdrop-blur-[2px]"
            onClick={() => setMobileOpen(false)}
          />
          <div className="relative z-10 flex w-72 max-w-[85vw] flex-col bg-sidebar text-sidebar-ink shadow-2xl">
            <div className="flex h-16 items-center justify-between border-b border-white/10 px-5">
              <div className="flex items-center gap-3 min-w-0">
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-accent text-white font-semibold text-sm">
                  E
                </div>
                <span className="editorial-heading truncate text-base font-semibold text-sidebar-ink">
                  Project Echo
                </span>
              </div>
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation menu"
                className="rounded-lg p-1.5 text-sidebar-muted hover:bg-sidebar-hover hover:text-sidebar-ink cursor-pointer"
              >
                <X className="h-5 w-5" strokeWidth={1.75} aria-hidden="true" />
              </button>
            </div>
            {renderNavGroups(() => setMobileOpen(false))}
            {renderSidebarFooter()}
          </div>
        </div>
      )}

      {/* Main Content Shell */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Sticky Enterprise Top Bar */}
        <header
          role="banner"
          className="sticky top-0 z-30 flex min-h-16 flex-wrap items-center justify-between gap-3 border-b border-border bg-surface/95 px-4 py-2.5 backdrop-blur-xs sm:px-6 lg:px-9"
        >
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileOpen((prev) => !prev)}
              aria-label="Toggle navigation menu"
              aria-expanded={mobileOpen}
              className="inline-flex h-10 w-10 items-center justify-center rounded-lg border border-border bg-surface text-ink hover:bg-surface-recessed lg:hidden cursor-pointer"
            >
              <Menu className="h-5 w-5" strokeWidth={1.75} aria-hidden="true" />
            </button>

            <div className="hidden sm:flex items-center gap-2 min-w-0 text-xs">
              <span className="font-medium text-ink-muted">{routeCtx.section}</span>
              <span className="text-border-strong" aria-hidden="true">
                /
              </span>
              <span className="truncate font-semibold text-ink">{routeCtx.title}</span>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-end gap-2.5 sm:gap-3.5 min-w-0">
            <ModeBanner mode={mode} />

            <div className="hidden sm:block h-5 w-px bg-border" aria-hidden="true" />

            {user && (
              <div className="flex items-center gap-2.5 min-w-0">
                <div
                  aria-hidden="true"
                  className="hidden sm:flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-accent-border bg-accent-soft text-xs font-semibold text-accent"
                >
                  {getInitials(user.name)}
                </div>
                <div className="hidden md:block text-right leading-tight min-w-0">
                  <div className="truncate text-xs font-semibold text-ink max-w-[140px]">
                    {user.name}
                  </div>
                  <div className="truncate text-[11px] text-ink-muted max-w-[140px]">
                    {user.email}
                  </div>
                </div>
                <StatusBadge status={user.role} />
              </div>
            )}

            <button
              type="button"
              onClick={handleLogout}
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-border-strong bg-surface px-3 py-1.5 text-xs font-medium text-ink-secondary hover:bg-surface-recessed hover:text-ink cursor-pointer"
            >
              <LogOut className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
              <span className="hidden sm:inline">Sign out</span>
            </button>
          </div>
        </header>

        {/* Page Container */}
        <main
          id="main-content"
          tabIndex={-1}
          className="mx-auto w-full max-w-[1440px] flex-1 px-4 py-6 sm:px-6 lg:px-9 lg:py-8 focus:outline-none"
        >
          <Outlet />
        </main>
      </div>
    </div>
  );
}
