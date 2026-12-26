'use client';

import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useCallback, useEffect, useRef, useState } from 'react';
import { usePortalAccess, signOut } from '@/lib/session';
import { apiJson } from '@/lib/api';
import { useLiveMessages } from '@/components/messages/MessageThread';
import styles from './layout.module.css';

// An email link that expired or was already used comes back with an error in the
// address (#error_code=...). Read it before the sign-in library clears it.
const LINK_FAILED = typeof window !== 'undefined' && /error_code=|error_description=/.test(window.location.hash);

export default function ClientLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const isLoginPage = pathname === '/client/login';

  // Access comes from the database (via /api/v2/me), never from browser storage.
  const access = usePortalAccess('client');
  const clientName = access.status === 'allowed' ? access.me.client_on[0]?.full_name ?? '' : '';

  // Set when we are already sending someone away with an explanation, so the
  // plain "signed out" redirect that follows does not replace it.
  const leavingWithReason = useRef(false);

  useEffect(() => {
    if (isLoginPage) return;
    if (access.status === 'wrong_portal') {
      leavingWithReason.current = true;
      router.replace('/client/login?reason=not_client');
      signOut();
    } else if (access.status === 'signed_out' && !leavingWithReason.current) {
      router.replace(LINK_FAILED ? '/client/login?reason=link_expired' : '/client/login');
    }
  }, [access, isLoginPage, router]);

  const isActive = (path: string) => pathname?.startsWith(path) ? styles.active : '';

  // Unread messages from the firm, kept current as they arrive.
  const allowed = access.status === 'allowed';
  const [unread, setUnread] = useState<{ person_id: string; count: number } | null>(null);
  const loadUnread = useCallback(() => {
    if (!allowed) return;
    apiJson<{ person_id: string; count: number }>('/api/v2/me/messages/unread').then(setUnread).catch(() => {});
  }, [allowed]);
  useEffect(() => { loadUnread(); }, [loadUnread, pathname]);
  useEffect(() => {
    window.addEventListener('verdikt:messages-read', loadUnread);
    return () => window.removeEventListener('verdikt:messages-read', loadUnread);
  }, [loadUnread]);
  useLiveMessages(unread && `person_id=eq.${unread.person_id}`, loadUnread);
  const unreadCount = pathname?.startsWith('/client/messages') ? 0 : unread?.count ?? 0;

  if (isLoginPage) {
    return <>{children}</>;
  }

  if (access.status === 'error') {
    return (
      <div style={{ padding: '3rem 16px', textAlign: 'center', color: '#b91c1c' }} role="alert">
        {access.message} <button type="button" onClick={() => window.location.reload()}>Try again</button>
      </div>
    );
  }
  // Show nothing until the database confirms this person is a client on a case.
  if (access.status !== 'allowed') return null;

  return (
    <div className={styles.layout}>
      <header className={styles.header}>
        <div className={styles.logo}>
          Tidy Matter
        </div>

        <nav className={styles.nav} aria-label="Client portal">
          <Link href="/client/dashboard" className={`${styles.navLink} ${isActive('/client/dashboard')}`}>
            My documents
          </Link>
          <Link href="/client/messages" className={`${styles.navLink} ${isActive('/client/messages')}`}>
            Messages
            {unreadCount > 0 && <span className={styles.count} aria-label={`${unreadCount} new`}>{unreadCount}</span>}
          </Link>
        </nav>

        <div className={styles.userProfile}>
          <div className={styles.avatar}>
            {clientName ? clientName.split(' ').map(n => n[0]).join('').substring(0, 2).toUpperCase() : 'U'}
          </div>
          <span className={styles.userName}>{clientName}</span>
          <button 
            onClick={async () => {
              await signOut();
              router.replace('/client/login');
            }}
            className={styles.signOut}
          >
            Sign out
          </button>
        </div>
      </header>

      <main className={styles.main}>
        {children}
      </main>
    </div>
  );
}
