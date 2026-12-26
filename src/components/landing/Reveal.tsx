'use client';

import { motion, useReducedMotion } from 'framer-motion';
import type { ReactNode } from 'react';
import styles from './Reveal.module.css';

/**
 * Fades and lifts its content into view once.
 *
 * immediate: for content at the top of the page. Uses a CSS animation that
 * starts as soon as the HTML arrives, so the hero never sits blank while
 * JavaScript loads. Everything else animates when scrolled into view.
 */
export default function Reveal({
  children,
  delay = 0,
  className,
  immediate = false,
}: {
  children: ReactNode;
  delay?: number;
  className?: string;
  immediate?: boolean;
}) {
  const reduceMotion = useReducedMotion();

  if (immediate) {
    return (
      <div
        className={`${styles.fadeUp} ${className ?? ''}`}
        style={{ animationDelay: `${delay}s` }}
      >
        {children}
      </div>
    );
  }

  return (
    <motion.div
      className={className}
      initial={reduceMotion ? false : { opacity: 0, y: 18 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.25 }}
      transition={{ duration: 0.55, delay, ease: [0.22, 1, 0.36, 1] }}
    >
      {children}
    </motion.div>
  );
}
