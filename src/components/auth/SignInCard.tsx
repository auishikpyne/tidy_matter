'use client';

import { useEffect, useState, type ReactNode } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { fetchMe, sendSignInLink, signOut } from '@/lib/session';
import styles from './SignInCard.module.css';

interface SignInCardProps {
  /** Which portal this card signs people into. */
  portal: 'staff' | 'client';
  audience: string;
  title: string;
  subtitle: string;
  emailLabel: string;
  emailPlaceholder: string;
  /** Where the email link brings the person back to. */
  returnPath: string;
  /** Shown when someone was sent here because they do not belong to this portal. */
  initialError?: string | null;
  footer: ReactNode;
}

/**
 * One sign-in design for the whole product: one-time email links, no
 * passwords, no self-registration. Used by the firm and client portals.
 */
export default function SignInCard(props: SignInCardProps) {
  const { portal, returnPath } = props;
  const router = useRouter();
  const [email, setEmail] = useState('');
  const [sending, setSending] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(props.initialError ?? null);

  // Already signed in to this portal? Go straight in.
  useEffect(() => {
    fetchMe()
      .then((me) => {
        if (me?.kind === portal) router.replace(returnPath);
      })
      .catch(() => {});
  }, [portal, returnPath, router]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setSending(true);
    // Sign out any other account in this browser first
    await signOut();
    const result = await sendSignInLink(email, returnPath);
    setSending(false);
    if (result.ok) setNotice(result.message);
    else setError(result.message);
  };

  return (
    <div className={styles.page}>
      <header className={styles.topBar}>
        <Link href="/" className={styles.logo} aria-label="Tidy Matter home">
          <span className={styles.logoMark} aria-hidden>T</span>
          Tidy Matter
        </Link>
      </header>

      <main className={styles.main}>
        <div className={styles.card}>
          <p className={styles.audience}>{props.audience}</p>
          <h1 className={styles.title}>{props.title}</h1>
          <p className={styles.subtitle}>{props.subtitle}</p>

          {error && (
            <p className={styles.error} role="alert">
              {error}
            </p>
          )}

          {notice ? (
            <div className={styles.form}>
              <p className={styles.notice} role="status">
                {notice}
              </p>
              <button type="button" className={styles.textButton} onClick={() => setNotice(null)}>
                Use a different email
              </button>
            </div>
          ) : (
            <form onSubmit={handleSubmit} className={styles.form}>
              <label className={styles.label} htmlFor="signin-email">
                {props.emailLabel}
              </label>
              <input
                id="signin-email"
                type="email"
                required
                autoComplete="email"
                inputMode="email"
                className={styles.input}
                placeholder={props.emailPlaceholder}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
              <button type="submit" disabled={sending} className={styles.button}>
                {sending ? 'Sending…' : 'Email me a sign-in link'}
              </button>
            </form>
          )}

          <div className={styles.footer}>{props.footer}</div>
        </div>
      </main>
    </div>
  );
}
