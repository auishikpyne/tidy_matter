'use client';

import { useEffect, useState } from 'react';
import { supabase } from '@/lib/supabaseClient';

// Who the signed-in person is, according to the database (never the browser).
export interface StaffMembership {
  firm_id: string;
  firm_name: string;
  role: 'admin' | 'attorney' | 'paralegal';
  full_name: string;
}

export interface ClientMembership {
  person_id: string;
  case_id: string;
  role: 'petitioner' | 'beneficiary';
  full_name: string;
}

export interface Me {
  user_id: string;
  email: string | null;
  kind: 'staff' | 'client' | 'none';
  staff_of: StaffMembership[];
  client_on: ClientMembership[];
}

/** fetch() for our API that sends the signed-in user's login token. */
export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const { data } = await supabase.auth.getSession();
  const headers = new Headers(init.headers);
  if (data.session) headers.set('Authorization', `Bearer ${data.session.access_token}`);
  return fetch(path, { ...init, headers });
}

/** Ask the backend who we are. Returns null when not signed in. */
export async function fetchMe(): Promise<Me | null> {
  const { data } = await supabase.auth.getSession();
  if (!data.session) return null;
  const res = await apiFetch('/api/v2/me');
  if (res.status === 401) return null;
  if (!res.ok) throw new Error(`Could not check your sign-in (${res.status}).`);
  return res.json();
}

export type Access =
  | { status: 'checking' }
  | { status: 'signed_out' }
  | { status: 'wrong_portal'; me: Me }
  | { status: 'error'; message: string }
  | { status: 'allowed'; me: Me };

/**
 * Gate for a portal. Shows the portal only when the database says this person
 * belongs there. Re-checks when the person signs in or out in another tab.
 */
export function usePortalAccess(portal: 'staff' | 'client'): Access {
  const [access, setAccess] = useState<Access>({ status: 'checking' });

  useEffect(() => {
    let cancelled = false;

    const check = async () => {
      try {
        const me = await fetchMe();
        if (cancelled) return;
        if (!me) setAccess({ status: 'signed_out' });
        else if (me.kind !== portal) setAccess({ status: 'wrong_portal', me });
        else setAccess({ status: 'allowed', me });
      } catch (err) {
        if (!cancelled) setAccess({ status: 'error', message: err instanceof Error ? err.message : 'Sign-in check failed.' });
      }
    };

    check();
    const { data } = supabase.auth.onAuthStateChange((event) => {
      if (event === 'SIGNED_IN' || event === 'SIGNED_OUT' || event === 'USER_UPDATED') check();
    });
    return () => {
      cancelled = true;
      data.subscription.unsubscribe();
    };
  }, [portal]);

  return access;
}

/**
 * Send a one-time sign-in link. Only existing accounts get one (no sign-up here),
 * and the message is the same either way so this page cannot be used to test
 * which emails have accounts.
 */
export async function sendSignInLink(email: string, returnPath: string): Promise<{ ok: boolean; message: string }> {
  const { error } = await supabase.auth.signInWithOtp({
    email: email.trim(),
    options: {
      shouldCreateUser: false,
      emailRedirectTo: `${window.location.origin}${returnPath}`,
    },
  });
  // "No such account" gets the same neutral answer as success, so this page
  // cannot reveal who has an account. Every other error is shown honestly:
  // never claim a link was sent when it was not.
  const noSuchAccount = error && ['otp_disabled', 'user_not_found', 'signup_disabled'].includes(error.code ?? '');
  if (error && error.status === 429) {
    return { ok: false, message: 'Too many sign-in requests. Please wait a minute and try again.' };
  }
  if (error && !noSuchAccount) {
    return { ok: false, message: 'Sign-in is not available right now, so no link was sent. Please try again shortly.' };
  }
  return {
    ok: true,
    message: 'If this email belongs to a Tidy Matter account, a sign-in link is on its way. It works once and expires in 15 minutes.',
  };
}

export async function signOut(): Promise<void> {
  await supabase.auth.signOut();
}
