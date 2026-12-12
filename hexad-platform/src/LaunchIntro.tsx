import { useEffect, useState } from 'react';
import { useEscapeKey } from './useEscapeKey';

interface LaunchIntroProps {
  bridgeUrl: string;
}

const INTRO_STEPS = [
  'Caricamento identità e asset HEXAD',
  'Verifica ponte locale Antigravity (5174)',
  'Sincronizzazione motori OCULUS · CORIS · ANIMA · MNEME · DEMON · PEIRA',
  'Spazio di lavoro pronto',
];

const ENGINE_MARKS = [
  { id: 'oculus', label: 'OCULUS', src: '/brand/oculus/oculus_symbol_color.svg' },
  { id: 'coris', label: 'CORIS', src: '/brand/coris/coris_symbol_color.svg' },
  { id: 'anima', label: 'ANIMA', src: '/brand/anima/anima_symbol_color.svg' },
  { id: 'mneme', label: 'MNEME', src: '/brand/mneme/mneme_symbol_color.svg' },
  { id: 'demon', label: 'DEMON', src: '/brand/demon/demon_symbol_color.svg' },
  { id: 'peira', label: 'PEIRA', src: '/brand/peira/peira_symbol_color.svg' },
];

export function LaunchIntro({ bridgeUrl }: LaunchIntroProps) {
  const [visible, setVisible] = useState<boolean>(() => {
    if (typeof window === 'undefined') return false;
    if (navigator.webdriver) return false;
    return sessionStorage.getItem('hexad_intro_seen') !== '1';
  });
  const [closing, setClosing] = useState(false);
  const [stepIndex, setStepIndex] = useState(0);
  const [bridgeOnline, setBridgeOnline] = useState<boolean | null>(null);
  useEscapeKey(visible, () => {
    sessionStorage.setItem('hexad_intro_seen', '1');
    setVisible(false);
  });

  useEffect(() => {
    if (!visible) return;
    let cancelled = false;

    fetch(`${bridgeUrl}/api/status`)
      .then((res) => {
        if (!cancelled) setBridgeOnline(res.ok);
      })
      .catch(() => {
        if (!cancelled) setBridgeOnline(false);
      });

    const t1 = window.setTimeout(() => setStepIndex(1), 420);
    const t2 = window.setTimeout(() => setStepIndex(2), 900);
    const t3 = window.setTimeout(() => setStepIndex(3), 1450);
    const t4 = window.setTimeout(() => {
      setClosing(true);
      sessionStorage.setItem('hexad_intro_seen', '1');
    }, 1900);
    const t5 = window.setTimeout(() => setVisible(false), 2350);

    return () => {
      cancelled = true;
      window.clearTimeout(t1);
      window.clearTimeout(t2);
      window.clearTimeout(t3);
      window.clearTimeout(t4);
      window.clearTimeout(t5);
    };
  }, [visible, bridgeUrl]);

  if (!visible) return null;

  const progressPct = Math.round(((stepIndex + 1) / INTRO_STEPS.length) * 100);

  return (
    <div
      className={`hexad-launch-overlay ${closing ? 'is-closing' : ''}`}
      role="dialog"
      aria-label="Avvio piattaforma HEXAD"
    >
      <div className="hexad-launch-card">
        <img
          src="/brand/hexad/hexad_horizontal_dark_bg.svg"
          alt="HEXAD"
          className="hexad-launch-logo"
        />

        <div className="hexad-launch-engines" aria-hidden="true">
          {ENGINE_MARKS.map((eng, idx) => (
            <div
              key={eng.id}
              className={`hexad-launch-engine-chip ${stepIndex >= 2 || idx <= stepIndex + 1 ? 'is-lit' : ''}`}
              style={{ transitionDelay: `${idx * 70}ms` }}
            >
              <img src={eng.src} alt={eng.label} width={22} height={22} />
              <span>{eng.label}</span>
            </div>
          ))}
        </div>

        <div className="hexad-launch-progress-track">
          <div className="hexad-launch-progress-fill" style={{ width: `${progressPct}%` }} />
        </div>

        <div className="hexad-launch-status-row">
          <span>{INTRO_STEPS[stepIndex]}</span>
          <span className={`hexad-launch-bridge-pill ${bridgeOnline ? 'is-ok' : ''}`}>
            {bridgeOnline === null
              ? 'Verifica ponte...'
              : bridgeOnline
                ? 'Ponte 5174 connesso'
                : 'Modalità locale'}
          </span>
        </div>

        <button
          type="button"
          className="hexad-launch-skip"
          onClick={() => {
            sessionStorage.setItem('hexad_intro_seen', '1');
            setVisible(false);
          }}
        >
          Entra subito
        </button>
      </div>
    </div>
  );
}
