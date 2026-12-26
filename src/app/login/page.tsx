import { redirect } from 'next/navigation';

// Old sign-in page (it accepted a "demo bypass" flag). Staff sign in at /firm/login.
export default function LoginPage() {
  redirect('/firm/login');
}
