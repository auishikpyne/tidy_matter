'use client';

import { useState, useEffect, useRef, useMemo } from 'react';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { usePortalAccess, signOut } from '@/lib/session';
import styles from './layout.module.css';

// An email link that expired or was already used comes back with an error in the
// address (#error_code=...). Read it before the sign-in library clears it.
const LINK_FAILED = typeof window !== 'undefined' && /error_code=|error_description=/.test(window.location.hash);

export default function FirmLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();

  const [dropdownOpen, setDropdownOpen] = useState(false);
  const [isCollapsed, setIsCollapsed] = useState(false);
  // Phones and narrow windows: the sidebar is a drawer that slides over the page.
  const [isNarrow, setIsNarrow] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const dropdownRef = useRef<HTMLDivElement>(null);

  // Load saved collapsed state
  useEffect(() => {
    const saved = localStorage.getItem('verdikt_sidebar_collapsed');
    if (saved !== null) {
      // Read after the first render on purpose: the server cannot see browser storage,
      // so reading it earlier would draw a different first screen than the server did.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setIsCollapsed(saved === 'true');
    }
  }, []);

  useEffect(() => {
    const mq = window.matchMedia('(max-width: 768px)');
    const update = () => { setIsNarrow(mq.matches); if (!mq.matches) setDrawerOpen(false); };
    update();
    mq.addEventListener('change', update);
    return () => mq.removeEventListener('change', update);
  }, []);

  // Close the drawer when a page is picked (checked during render, React's pattern for
  // resetting state when a value changes), and on Escape.
  const [drawerPath, setDrawerPath] = useState(pathname);
  if (drawerPath !== pathname) {
    setDrawerPath(pathname);
    setDrawerOpen(false);
  }
  useEffect(() => {
    if (!drawerOpen) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setDrawerOpen(false); };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [drawerOpen]);

  const toggleSidebar = () => {
    if (isNarrow) { setDrawerOpen((o) => !o); return; }
    setIsCollapsed(prev => {
      const next = !prev;
      localStorage.setItem('verdikt_sidebar_collapsed', String(next));
      return next;
    });
  };

  // If we are on the login page, render full screen without sidebar/header
  const isLoginPage = pathname === '/firm/login';

  // Access comes from the database (via /api/v2/me), never from browser storage.
  const access = usePortalAccess('staff');

  // Who is signed in, from the database: name, email and their real role at the firm.
  const attorney = useMemo(() => {
    if (access.status !== 'allowed') return null;
    const membership = access.me.staff_of[0];
    const roleName = ({ admin: 'Admin', attorney: 'Attorney', paralegal: 'Paralegal' } as Record<string, string>)[membership.role] ?? 'Staff';
    return { name: membership.full_name, email: access.me.email || '', roleName, isParalegal: membership.role === 'paralegal' };
  }, [access]);

  // Set when we are already sending someone away with an explanation, so the
  // plain "signed out" redirect that follows does not replace it.
  const leavingWithReason = useRef(false);

  useEffect(() => {
    if (isLoginPage) return;
    if (access.status === 'wrong_portal') {
      leavingWithReason.current = true;
      router.replace('/firm/login?reason=not_staff');
      signOut();
    } else if (access.status === 'signed_out') {
      if (!leavingWithReason.current) router.replace(LINK_FAILED ? '/firm/login?reason=link_expired' : '/firm/login');
    }
  }, [access, isLoginPage, router]);

  // Close dropdown on outside click
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target as Node)) {
        setDropdownOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const handleSignOut = async () => {
    try {
      await signOut();
    } catch {
      // ignore
    }
    router.replace('/firm/login');
  };

  const isActive = (path: string) => {
    return pathname.startsWith(path) ? styles.navLinkActive : '';
  };

  // If on login page, directly render children
  if (isLoginPage) {
    return <>{children}</>;
  }

  if (access.status === 'error') {
    return (
      <div style={{ padding: '3rem', textAlign: 'center', color: '#b91c1c' }} role="alert">
        {access.message} <button type="button" onClick={() => window.location.reload()}>Try again</button>
      </div>
    );
  }
  // Wait for the database to confirm who this is; the effect above redirects otherwise.
  if (access.status !== 'allowed' || !attorney) return null;
  const currentProfile = attorney;
  const initial = currentProfile.name ? currentProfile.name.trim().charAt(0).toUpperCase() : 'A';

  // Clean name for display (strip redundant prefix titles like "Atty." or "Attorney")
  const collapsed = isCollapsed && !isNarrow;
  const displayName = currentProfile.name.replace(/^(Attorney|Atty\.)\s*/i, '').trim();

  return (
    <div className={styles.layout}>
      {drawerOpen && <div className={styles.backdrop} onClick={() => setDrawerOpen(false)} aria-hidden="true" />}
      {/* Sidebar (a drawer on phones) */}
      <aside className={`${styles.sidebar} ${collapsed ? styles.sidebarCollapsed : ''} ${drawerOpen ? styles.sidebarOpen : ''}`}
             aria-label="Main menu">
        <div className={`${styles.firmBrand} ${collapsed ? styles.firmBrandCollapsed : ''}`}>
          {collapsed ? (
            <button 
              type="button" 
              onClick={toggleSidebar}
              className={styles.brandLogoMark}
              title="Expand Sidebar"
              style={{ background: 'transparent', border: 'none', cursor: 'pointer' }}
            >
              T
            </button>
          ) : (
            <>
              <span style={{ color: '#0d1b2e' }}>Tidy Matter</span>
            </>
          )}
        </div>

        <nav className={styles.nav}>
          <Link 
            href="/firm/dashboard" 
            className={`${styles.navLink} ${collapsed ? styles.navLinkCollapsed : ''} ${isActive('/firm/dashboard') || isActive('/firm/cases')}`}
            title={collapsed ? "Cases" : undefined}
          >
            <span className={styles.navIcon}>
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <rect x="3" y="3" width="7" height="7"/>
                <rect x="14" y="3" width="7" height="7"/>
                <rect x="14" y="14" width="7" height="7"/>
                <rect x="3" y="14" width="7" height="7"/>
              </svg>
            </span>
            <span className={collapsed ? styles.navTextHidden : styles.navText}>Cases</span>
          </Link>

          <Link
            href="/firm/research"
            className={`${styles.navLink} ${collapsed ? styles.navLinkCollapsed : ''} ${isActive('/firm/research')}`}
            title={collapsed ? "Legal research" : undefined}
          >
            <span className={styles.navIcon}>
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="11" cy="11" r="7"/>
                <line x1="21" y1="21" x2="16.65" y2="16.65"/>
              </svg>
            </span>
            <span className={collapsed ? styles.navTextHidden : styles.navText}>Legal research</span>
          </Link>

          <Link
            href="/firm/rules"
            className={`${styles.navLink} ${collapsed ? styles.navLinkCollapsed : ''} ${isActive('/firm/rules')}`}
            title={collapsed ? "Rules" : undefined}
          >
            <span className={styles.navIcon}>
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M9 11l3 3L22 4"/>
                <path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>
              </svg>
            </span>
            <span className={collapsed ? styles.navTextHidden : styles.navText}>Rules</span>
          </Link>

          <Link 
            href="/firm/sources" 
            className={`${styles.navLink} ${collapsed ? styles.navLinkCollapsed : ''} ${isActive('/firm/sources')}`}
            title={collapsed ? "Sources" : undefined}
          >
            <span className={styles.navIcon}>
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/>
                <path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>
              </svg>
            </span>
            <span className={collapsed ? styles.navTextHidden : styles.navText}>Sources</span>
          </Link>


          <Link 
            href="/firm/settings" 
            className={`${styles.navLink} ${collapsed ? styles.navLinkCollapsed : ''} ${isActive('/firm/settings')}`}
            title={collapsed ? "Team" : undefined}
          >
            <span className={styles.navIcon}>
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="12" cy="12" r="3"/>
                <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z"/>
              </svg>
            </span>
            <span className={collapsed ? styles.navTextHidden : styles.navText}>Team</span>
          </Link>

          <button 
            type="button"
            onClick={handleSignOut}
            className={`${styles.navLink} ${collapsed ? styles.navLinkCollapsed : ''}`}
            title={collapsed ? "Sign out" : undefined}
            style={{background: 'transparent', border: 'none', cursor: 'pointer', textAlign: 'left', marginTop: 'auto'}}
          >
            <span className={styles.navIcon}>
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
                <polyline points="16 17 21 12 16 7" />
                <line x1="21" y1="12" x2="9" y2="12" />
              </svg>
            </span>
            <span className={collapsed ? styles.navTextHidden : styles.navText}>Sign out</span>
          </button>
        </nav>
      </aside>

      {/* Main Content Area */}
      <main className={styles.mainContent}>
        {/* Header */}
        <header className={styles.header}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
            <button
              type="button"
              onClick={toggleSidebar}
              className={styles.headerToggleBtn}
              title={isNarrow ? 'Menu' : collapsed ? "Expand sidebar" : "Minimize sidebar (Full page view)"}
              aria-label={isNarrow ? (drawerOpen ? 'Close menu' : 'Open menu') : collapsed ? "Expand sidebar" : "Minimize sidebar"}
              aria-expanded={isNarrow ? drawerOpen : undefined}
            >
              {isNarrow ? (
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                  <line x1="4" y1="6" x2="20" y2="6" /><line x1="4" y1="12" x2="20" y2="12" /><line x1="4" y1="18" x2="20" y2="18" />
                </svg>
              ) : (
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <rect x="3" y="3" width="18" height="18" rx="2" ry="2"/>
                <line x1="9" y1="3" x2="9" y2="21"/>
                {collapsed ? (
                  <polyline points="13 10 15 12 13 14" />
                ) : (
                  <polyline points="15 10 13 12 15 14" />
                )}
              </svg>
              )}
            </button>
          </div>

          <div className={styles.userProfile} style={{ marginLeft: 'auto' }} ref={dropdownRef}>
            <button 
              type="button" 
              className={styles.profileBtn}
              onClick={() => setDropdownOpen(!dropdownOpen)}
              title="Click to view profile & options"
            >
              <div className={styles.avatar}>{initial}</div>
              <div className={styles.profileMeta}>
                <span className={styles.profileName}>{displayName}</span>
                <span className={`${styles.roleBadge} ${currentProfile.isParalegal ? styles.roleBadgeParalegal : styles.roleBadgeAttorney}`}>
                  {currentProfile.roleName}
                </span>
              </div>
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="#64748b" strokeWidth="2" style={{ marginLeft: '2px' }}>
                <polyline points="6 9 12 15 18 9" />
              </svg>
            </button>

            {/* Profile Menu Dropdown */}
            {dropdownOpen && (
              <div className={styles.profileDropdown}>
                <div className={styles.dropdownHeader}>
                  <div className={styles.dropdownName}>{displayName}</div>
                  <div className={styles.dropdownEmail}>{currentProfile.email}</div>
                  <div className={styles.dropdownMeta}>
                    <span className={`${styles.roleBadge} ${currentProfile.isParalegal ? styles.roleBadgeParalegal : styles.roleBadgeAttorney}`}>
                      {currentProfile.roleName}
                    </span>
                  </div>
                </div>

                <button
                  type="button"
                  onClick={handleSignOut}
                  className={styles.dropdownActionBtn}
                >
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                    <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
                    <polyline points="16 17 21 12 16 7" />
                    <line x1="21" y1="12" x2="9" y2="12" />
                  </svg>
                  <span>Sign out</span>
                </button>
              </div>
            )}
          </div>
        </header>

        {/* Dynamic Page Content */}
        {/* Every screen brings its own page padding; on phones the layout adds none around them. */}
        <div className={`${styles.pageContent} ${styles.pageContentFlush}`}>
          {children}
        </div>
      </main>
    </div>
  );
}
