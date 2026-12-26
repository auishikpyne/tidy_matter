'use client';

import { Suspense } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import SignInCard from '@/components/auth/SignInCard';

// Clients sign in with a one-time email link. Only people their law firm
// has added to a case can sign in.
function ClientLogin() {
  const params = useSearchParams();
  return (
    <SignInCard
      portal="client"
      audience="Client portal"
      title="Sign in to your case"
      subtitle="Enter the email your law firm has on file. We will send you a one-time sign-in link."
      emailLabel="Email"
      emailPlaceholder="you@example.com"
      returnPath="/client/dashboard"
      initialError={
        params.get('reason') === 'not_client'
          ? 'This account is not linked to a case yet. Please use the invitation from your law firm, or contact them.'
          : params.get('reason') === 'link_expired'
            ? 'This sign-in link has expired or was already used. Enter your email to get a new one.'
            : null
      }
      footer={
        <>
          Questions about your case? Contact your law firm directly. Law firm staff?{' '}
          <Link href="/firm/login">Sign in here</Link>.
        </>
      }
    />
  );
}

export default function ClientLoginPage() {
  return (
    <Suspense>
      <ClientLogin />
    </Suspense>
  );
}
