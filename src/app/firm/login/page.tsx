'use client';

import { Suspense } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import SignInCard from '@/components/auth/SignInCard';

// Staff sign in with a one-time email link. There is no self-registration:
// firms are created by the setup script and staff join by invitation.
function FirmLogin() {
  const params = useSearchParams();
  return (
    <SignInCard
      portal="staff"
      audience="For law firm staff"
      title="Sign in to your firm"
      subtitle="Enter your work email and we will send you a one-time sign-in link."
      emailLabel="Work email"
      emailPlaceholder="name@yourfirm.com"
      returnPath="/firm/dashboard"
      initialError={
        params.get('reason') === 'not_staff'
          ? 'This account is not a member of a firm on Tidy Matter. Ask your firm administrator for an invitation.'
          : params.get('reason') === 'link_expired'
            ? 'This sign-in link has expired or was already used. Enter your email to get a new one.'
            : null
      }
      footer={
        <>
          Are you a client?{' '}
          <Link href="/client/login">Go to the client portal</Link>.
        </>
      }
    />
  );
}

export default function FirmLoginPage() {
  return (
    <Suspense>
      <FirmLogin />
    </Suspense>
  );
}
