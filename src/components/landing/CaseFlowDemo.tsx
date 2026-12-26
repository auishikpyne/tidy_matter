'use client';

/**
 * Landing-page motion graphic: one sample case moving through Tidy Matter.
 *
 *   0  documents arrive from the client's phone
 *   1  passport is read; each fact is saved with its source
 *   2  birth certificate is read and matched
 *   3  police certificate spells the surname differently -> flagged for review
 *   4  attorney resolves the flag
 *   5  the form is prepared from verified facts; unknown fields stay blank
 *
 * All names and numbers are fictional. With "reduce motion" turned on, the
 * finished state is shown without animation.
 */
import { useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion, useInView, useReducedMotion } from 'framer-motion';
import styles from './CaseFlowDemo.module.css';

const STEP_MS = [2000, 2600, 2200, 2800, 2400, 4200];
const LAST = STEP_MS.length - 1;

const STATUS = [
  'Collecting documents',
  'Reading passport',
  'Reading birth certificate',
  'Mismatch found',
  'Resolved by attorney',
  'Form ready for attorney sign-off',
];

const DOCS = [
  { id: 'passport', name: 'Passport', meta: 'Photo' },
  { id: 'birth', name: 'Birth certificate', meta: 'PDF' },
  { id: 'police', name: 'Police certificate', meta: 'Photo' },
];

// which document is being read at each step
const ACTIVE_DOC: Record<number, string> = { 1: 'passport', 2: 'birth', 3: 'police' };

const FACTS = [
  { label: 'Family name', value: 'CHOWDHURY', source: 'Passport p.1', from: 1 },
  { label: 'Given name', value: 'FARHANA', source: 'Passport p.1', from: 1 },
  { label: 'Date of birth', value: '09 Mar 1996', source: 'Passport p.1', from: 1 },
  { label: 'Passport no.', value: 'BX0482917', source: 'Passport p.1', from: 1 },
  { label: 'Place of birth', value: 'Dhaka', source: 'Birth cert.', from: 2 },
];

const FORM_ROWS = [
  { label: 'Family name', value: 'CHOWDHURY' },
  { label: 'Given name', value: 'FARHANA' },
  { label: 'Date of birth', value: '03/09/1996' },
  { label: 'Place of birth', value: 'Dhaka' },
  { label: 'A-Number', value: null },
];

export default function CaseFlowDemo() {
  const reduceMotion = useReducedMotion();
  const ref = useRef<HTMLDivElement>(null);
  const inView = useInView(ref, { amount: 0.3 });
  const [step, setStep] = useState(0);

  useEffect(() => {
    if (reduceMotion || !inView) return;
    const timer = setTimeout(() => setStep((s) => (s === LAST ? 0 : s + 1)), STEP_MS[step]);
    return () => clearTimeout(timer);
  }, [step, inView, reduceMotion]);

  const s = reduceMotion ? LAST : step;
  const showForm = s === LAST;
  const flagged = s >= 3;
  const resolved = s >= 4;

  return (
    <div
      ref={ref}
      className={styles.frame}
      role="img"
      aria-label="Animated example: client documents are read, a surname mismatch is flagged and resolved by an attorney, and the form is prepared from verified facts."
    >
      <div className={styles.chrome}>
        <div className={styles.dots} aria-hidden>
          <span />
          <span />
          <span />
        </div>
        <div className={styles.caseTitle}>
          Sample case · Chowdhury
        </div>
      </div>

      <div className={styles.statusBar}>
        <span className={`${styles.statusDot} ${flagged && !resolved ? styles.dotAmber : ''} ${showForm || resolved ? styles.dotGreen : ''}`} />
        <AnimatePresence mode="wait">
          <motion.span
            key={s}
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -6 }}
            transition={{ duration: 0.25 }}
          >
            {STATUS[s]}
          </motion.span>
        </AnimatePresence>
        <div className={styles.progress} aria-hidden>
          {STEP_MS.map((_, i) => (
            <span key={i} className={i <= s ? styles.progressOn : ''} />
          ))}
        </div>
      </div>

      <div className={styles.body}>
        {/* Left: documents */}
        <div className={styles.docs}>
          <div className={styles.colLabel}>Client documents</div>
          {DOCS.map((doc, i) => {
            const active = ACTIVE_DOC[s] === doc.id;
            const isPolice = doc.id === 'police';
            return (
              <motion.div
                key={doc.id}
                className={`${styles.doc} ${active ? styles.docActive : ''} ${isPolice && flagged && !resolved ? styles.docFlag : ''}`}
                initial={reduceMotion ? false : { opacity: 0, x: -16 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ delay: reduceMotion ? 0 : 0.2 + i * 0.25, duration: 0.4 }}
              >
                <div className={styles.docThumb} aria-hidden>
                  <span />
                  <span />
                  <span />
                  {active && <i className={styles.scanLine} />}
                </div>
                <div className={styles.docText}>
                  <div className={styles.docName}>{doc.name}</div>
                  <div className={styles.docMeta}>{doc.meta}</div>
                </div>
                <div className={styles.docState}>
                  {active ? (
                    <span className={styles.reading}>Reading</span>
                  ) : isPolice && flagged ? (
                    resolved ? <span className={styles.ok}>✓</span> : <span className={styles.warn}>!</span>
                  ) : (doc.id === 'passport' && s >= 2) || (doc.id === 'birth' && s >= 3) ? (
                    <span className={styles.ok}>✓</span>
                  ) : null}
                </div>
              </motion.div>
            );
          })}
        </div>

        {/* Right: case record, then the form */}
        <div className={styles.panel}>
          <AnimatePresence mode="wait">
            {!showForm ? (
              <motion.div
                key="record"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0, y: -8 }}
                transition={{ duration: 0.3 }}
              >
                <div className={styles.colLabel}>Case record</div>
                <div className={styles.facts}>
                  {FACTS.map((f, i) => {
                    const visible = s >= f.from;
                    return (
                      <div key={f.label} className={styles.fact}>
                        <span className={styles.factLabel}>{f.label}</span>
                        {visible ? (
                          <motion.span
                            className={styles.factValue}
                            initial={reduceMotion ? false : { opacity: 0, x: 8 }}
                            animate={{ opacity: 1, x: 0 }}
                            transition={{ delay: reduceMotion ? 0 : (i % 4) * 0.35, duration: 0.3 }}
                          >
                            {f.value}
                            <em className={styles.source}>{f.source}</em>
                          </motion.span>
                        ) : (
                          <span className={styles.placeholder} />
                        )}
                      </div>
                    );
                  })}
                </div>

                <AnimatePresence>
                  {flagged && (
                    <motion.div
                      key="flag"
                      className={`${styles.flag} ${resolved ? styles.flagResolved : ''}`}
                      initial={{ opacity: 0, y: 10 }}
                      animate={{ opacity: 1, y: 0 }}
                      exit={{ opacity: 0 }}
                      transition={{ duration: 0.35 }}
                    >
                      {!resolved ? (
                        <>
                          <div className={styles.flagTitle}>Surname differs between documents</div>
                          <div className={styles.flagCompare}>
                            <span>
                              Passport <b>CHOWDHURY</b>
                            </span>
                            <span>
                              Police cert. <b>CHOWDHURI</b>
                            </span>
                          </div>
                          <div className={styles.flagFoot}>Sent to attorney review</div>
                        </>
                      ) : (
                        <>
                          <div className={styles.flagTitle}>Resolved by attorney</div>
                          <div className={styles.flagFoot}>Corrected certificate requested from client · note saved to case</div>
                        </>
                      )}
                    </motion.div>
                  )}
                </AnimatePresence>
              </motion.div>
            ) : (
              <motion.div
                key="form"
                initial={reduceMotion ? false : { opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.35 }}
              >
                <div className={styles.colLabel}>USCIS form</div>
                <div className={styles.form}>
                  {FORM_ROWS.map((row, i) => (
                    <div key={row.label} className={styles.formRow}>
                      <span className={styles.formLabel}>{row.label}</span>
                      {row.value ? (
                        <motion.span
                          className={styles.formValue}
                          initial={reduceMotion ? false : { clipPath: 'inset(0 100% 0 0)' }}
                          animate={{ clipPath: 'inset(0 0% 0 0)' }}
                          transition={{ delay: reduceMotion ? 0 : 0.3 + i * 0.4, duration: 0.5, ease: 'linear' }}
                        >
                          {row.value}
                        </motion.span>
                      ) : (
                        <span className={styles.formMissing}>Needs input</span>
                      )}
                    </div>
                  ))}
                </div>
                <div className={styles.formFoot}>
                  <span>Filled only from verified facts. Unknown fields stay blank.</span>
                  <span className={styles.signoff}>Awaiting attorney sign-off</span>
                </div>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </div>
    </div>
  );
}
