import type { ReactNode } from 'react';
import Link from 'next/link';
import styles from './page.module.css';
import CaseFlowDemo from '@/components/landing/CaseFlowDemo';
import Reveal from '@/components/landing/Reveal';

const CONTACT = 'mailto:sales@tidymatter.com?subject=Tidy%20Matter%20pilot';

// The public website (scripts/build_website.sh) is this same page: with the demo video, and without
// the sign-in buttons until the app itself is online.
const WEBSITE_ONLY = process.env.NEXT_PUBLIC_WEBSITE_ONLY === '1';

const FEATURES = [
  {
    title: 'Document collection',
    body: 'A checklist for each case. Clients upload from their phone.',
    status: null,
    icon: (
      <path d="M12 3v12m0 0-4-4m4 4 4-4M5 17v2a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-2" />
    ),
  },
  {
    title: 'Document review',
    body: 'Reads every document and cross-checks names and dates.',
    status: null,
    icon: (
      <>
        <rect x="5" y="3" width="14" height="18" rx="2" />
        <path d="M9 8h6M9 12h6M9 16h3" />
      </>
    ),
  },
  {
    title: 'Form preparation',
    body: 'Fills the USCIS forms. Every answer shows its source.',
    status: null,
    icon: (
      <>
        <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
        <path d="M14 3v5h5M9 14l2 2 4-4" />
      </>
    ),
  },
];

const STEPS = [
  { n: '01', title: 'Invite the client', body: 'A secure link, no password.' },
  { n: '02', title: 'Client uploads', body: 'Straight from their phone.' },
  { n: '03', title: 'Tidy Matter checks', body: 'Every fact is read and cross-checked.' },
  { n: '04', title: 'Your attorneys decide', body: 'Three approvals before filing.' },
];

const PRINCIPLES = [
  { title: 'Accuracy before speed', body: 'When unsure, Tidy Matter asks your team instead of guessing.' },
  { title: 'Attorneys decide', body: 'Nothing is filed without your approval.' },
  { title: 'Every fact has a source', body: 'See the document each answer came from.' },
];

function Icon({ children }: { children: ReactNode }) {
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      {children}
    </svg>
  );
}

export default function LandingPage() {
  return (
    <div className={styles.page}>
      <header className={styles.header}>
        <div className={styles.headerInner}>
          <Link href="/" className={styles.logo} aria-label="Tidy Matter home">
            <span className={styles.logoMark} aria-hidden>T</span>
            Tidy Matter
          </Link>
          <nav className={styles.nav} aria-label="Main">
            {WEBSITE_ONLY && <a href="#demo">Demo</a>}
            <a href="#product">Product</a>
            <a href="#how">How it works</a>
            <a href="#principles">Principles</a>
          </nav>
          <div className={styles.headerActions}>
            {WEBSITE_ONLY ? (
              <a href={CONTACT} className={styles.darkBtnSm}>Request a pilot</a>
            ) : (
              <>
                <Link href="/client/login" className={styles.linkBtn}>Client portal</Link>
                <Link href="/firm/login" className={styles.darkBtnSm}>Firm sign in</Link>
              </>
            )}
          </div>
        </div>
      </header>

      <main>
        {/* Hero */}
        <section className={styles.hero}>
          <div className={styles.heroText}>
            <Reveal immediate>
              <p className={styles.eyebrow}>
                <span className={styles.eyebrowDot} aria-hidden />
                For U.S. immigration law firms
              </p>
            </Reveal>
            <Reveal immediate delay={0.08}>
              <h1 className={styles.title}>
                From client documents to reviewed forms, without the retyping.
              </h1>
            </Reveal>
            <Reveal immediate delay={0.16}>
              <p className={styles.lead}>
                AI prepares every case. Your attorneys approve every decision.
              </p>
            </Reveal>
            <Reveal immediate delay={0.24} className={styles.ctas}>
              <a href={CONTACT} className={styles.darkBtn}>Request a pilot</a>
              {WEBSITE_ONLY ? (
                <a href="#demo" className={styles.ghostBtn}>Watch the demo</a>
              ) : (
                <a href="#how" className={styles.ghostBtn}>See how it works</a>
              )}
            </Reveal>
          </div>
          <Reveal immediate delay={0.2} className={styles.heroDemo}>
            <CaseFlowDemo />
            <p className={styles.demoNote}>Sample case. Names and numbers are fictional.</p>
          </Reveal>
        </section>

        {/* Demo video (public website only) */}
        {WEBSITE_ONLY && (
          <section id="demo" className={`${styles.section} ${styles.demo}`}>
            <Reveal className={styles.sectionHead}>
              <p className={styles.kicker}>Demo</p>
              <h2 className={styles.h2}>One case, start to finish</h2>
            </Reveal>
            <video className={styles.video} src="/demo.mp4" poster="/demo-poster.jpg" controls playsInline preload="none" aria-label="Tidy Matter demo video, 4 minutes, with subtitles" />
            <p className={styles.demoNote}>4 minutes, with subtitles. The people and documents are invented.</p>
          </section>
        )}

        {/* Features */}
        <section id="product" className={styles.section}>
          <Reveal className={styles.sectionHead}>
            <p className={styles.kicker}>Product</p>
            <h2 className={styles.h2}>The work Tidy Matter takes off your desk</h2>
          </Reveal>
          <div className={styles.features}>
            {FEATURES.map((f, i) => (
              <Reveal key={f.title} delay={i * 0.06} className={styles.feature}>
                <div className={styles.featureIcon}>
                  <Icon>{f.icon}</Icon>
                </div>
                <h3 className={styles.h3}>
                  {f.title}
                  {f.status && <span className={styles.tag}>{f.status}</span>}
                </h3>
                <p className={styles.body}>{f.body}</p>
              </Reveal>
            ))}
          </div>
        </section>

        {/* How it works */}
        <section id="how" className={`${styles.section} ${styles.sectionAlt}`}>
          <div className={styles.sectionInner}>
            <Reveal className={styles.sectionHead}>
              <p className={styles.kicker}>How it works</p>
              <h2 className={styles.h2}>Four steps, one case record</h2>
            </Reveal>
            <ol className={styles.steps}>
              {STEPS.map((step, i) => (
                <li key={step.n}>
                  <Reveal delay={i * 0.12} className={styles.step}>
                    <span className={styles.stepNum}>{step.n}</span>
                    <h3 className={styles.h3}>{step.title}</h3>
                    <p className={styles.body}>{step.body}</p>
                  </Reveal>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* Principles */}
        <section id="principles" className={`${styles.section} ${styles.sectionDark}`}>
          <div className={styles.sectionInner}>
            <Reveal className={styles.sectionHead}>
              <p className={styles.kickerLight}>Principles</p>
              <h2 className={styles.h2Light}>Built for legal work</h2>
            </Reveal>
            <div className={styles.principles}>
              {PRINCIPLES.map((p, i) => (
                <Reveal key={p.title} delay={i * 0.08} className={styles.principle}>
                  <h3 className={styles.h3Light}>{p.title}</h3>
                  <p className={styles.bodyLight}>{p.body}</p>
                </Reveal>
              ))}
            </div>
          </div>
        </section>

        {/* CTA */}
        <section className={styles.cta}>
          <Reveal className={styles.ctaInner}>
            <h2 className={styles.h2}>Join the pilot</h2>
            <div className={styles.ctas}>
              <a href={CONTACT} className={styles.darkBtn}>Request a pilot</a>
              {WEBSITE_ONLY ? (
                <a href="#demo" className={styles.ghostBtn}>Watch the demo</a>
              ) : (
                <Link href="/firm/login" className={styles.ghostBtn}>Firm sign in</Link>
              )}
            </div>
          </Reveal>
        </section>
      </main>

      <footer className={styles.footer}>
        <div className={styles.footerInner}>
          <div className={styles.logo}>
            <span className={styles.logoMark} aria-hidden>T</span>
            Tidy Matter
          </div>
          <p className={styles.disclaimer}>
            Software for law firms. Not a law firm, and not legal advice.
          </p>
          <p className={styles.copyright}>© 2026 Tidy Matter</p>
        </div>
      </footer>
    </div>
  );
}
