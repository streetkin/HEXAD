import {
  ArrowRight,
  BadgeCheck,
  BookOpen,
  Calendar,
  CheckCircle2,
  FolderKanban,
  History,
  KeyRound,
  Link2,
  Network,
  ScrollText,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import type { NavSectionId } from './types';
import type { GuideId } from './GuidesView';
import { HEXAD_FACTS } from './hexadFacts';


interface OverviewHomeProps {
  bridgeConnected: boolean;
  bridgeTranscriptExists: boolean;
  collectionActive: boolean;
  isLive: boolean;
  topbarTools: React.ReactNode;
  onNavigate: (id: NavSectionId) => void;
  onOpenGuide: (id: GuideId) => void;
}

const PILLARS: {
  id: string;
  title: string;
  body: string;
  proof: string;
  icon: React.ReactNode;
  guide: GuideId;
}[] = [
  {
    id: 'passports',
    title: 'Passaporti multi-agente',
    body: 'Ogni agente ha un’identità propria con policy firmata (hash della policy). Ogni richiesta è firmata HMAC con nonce: niente richieste anonime, niente replay.',
    proof: 'Firma + nonce anti-replay',
    icon: <BadgeCheck size={20} />,
    guide: 'perimeter',
  },
  {
    id: 'ledger',
    title: 'Audit ledger immutabile + ancora',
    body: 'Ogni decisione finisce in un registro a catena di hash. Un’ancora firmata rivela anche il troncamento delle ultime righe, non solo le modifiche.',
    proof: 'Catena di hash + ancora firmata',
    icon: <ScrollText size={20} />,
    guide: 'perimeter',
  },
  {
    id: 'crypto',
    title: 'Crypto-agility reale',
    body: 'Le chiavi si ruotano a caldo senza fermare il sistema; il keyring sopravvive ai riavvii e il rilascio dopo un incidente richiede un essere umano.',
    proof: 'Rotazione a caldo + rilascio umano',
    icon: <KeyRound size={20} />,
    guide: 'quarantine',
  },
  {
    id: 'quarantine',
    title: 'Quarantena chirurgica anti-DoS',
    body: 'Un agente compromesso viene isolato da solo: gli altri continuano a lavorare. Il suo schema d’attacco diventa un anticorpo per tutti.',
    proof: 'Zero blackout per gli agenti sani',
    icon: <ShieldAlert size={20} />,
    guide: 'quarantine',
  },
  {
    id: 'verified',
    title: `${HEXAD_FACTS.mcpTools} tool MCP · ${HEXAD_FACTS.testsPassed} test verdi`,
    body: 'Il server hexad-master espone 30 strumenti (incluso cybernetic_verify_integrity, in sola lettura). La suite automatica conta 229 test superati.',
    proof: 'pytest: 229 passed, 0 failed',
    icon: <CheckCircle2 size={20} />,
    guide: 'tools',
  },
];

const QUICK_LINKS: { id: NavSectionId; label: string; hint: string; icon: React.ReactNode }[] = [
  { id: 'my-day', label: 'La mia giornata', hint: 'Sessione, cronometro e filo del lavoro', icon: <Calendar size={18} /> },
  { id: 'projects', label: 'Progetti', hint: 'Crea o collega una cartella reale', icon: <FolderKanban size={18} /> },
  { id: 'sessions', label: 'Sessioni', hint: 'Storico e consegne di fine sessione', icon: <History size={18} /> },
  { id: 'governance', label: 'Regole & HEXAD', hint: 'Semafori, AGENTS.md, regole vietate', icon: <ShieldCheck size={18} /> },
  { id: 'connections', label: 'Collegamenti', hint: 'Ponte locale e strumenti AI', icon: <Link2 size={18} /> },
  { id: 'guides', label: 'Guide', hint: '4 guide interattive passo-passo', icon: <BookOpen size={18} /> },
];

const ENGINES = ['oculus', 'coris', 'anima', 'mneme', 'demon', 'peira'];

export function OverviewHome({
  bridgeConnected,
  bridgeTranscriptExists,
  collectionActive,
  isLive,
  topbarTools,
  onNavigate,
  onOpenGuide,
}: OverviewHomeProps) {
  const collectionLabel = !bridgeConnected
    ? { tone: 'off', text: 'Non disponibile', hint: 'Il ponte locale non risponde.' }
    : !bridgeTranscriptExists
      ? { tone: 'warn', text: 'Fonte assente', hint: 'Nessun transcript Antigravity per la conversazione scelta.' }
      : collectionActive
        ? { tone: 'ok', text: 'Raccolta attiva', hint: 'Gli eventi della sessione arrivano dal vivo.' }
        : { tone: 'idle', text: 'Pronta, non attiva', hint: 'Attivala da Collegamenti quando vuoi.' };

  return (
    <>
      <header className="topbar">
        <div className="greeting-block">
          <span className="eyebrow">Panoramica</span>
          <h1>Benvenuto in HEXAD {HEXAD_FACTS.version}</h1>
        </div>
        {topbarTools}
      </header>

      <section className="ov-hero" aria-labelledby="ov-hero-title">
        <div className="ov-hero-text">
          <span className="ov-kicker">Perimetro deterministico di supervisione</span>
          <h2 id="ov-hero-title">Gli agenti AI propongono. HEXAD verifica, decide e registra.</h2>
          <p>
            Ogni azione di un agente passa da controlli deterministici (gate dei comandi, invarianza del codice,
            regole vietate), chiede conferma umana quando serve e lascia una traccia firmata che nessuno può
            riscrivere senza essere scoperto.
          </p>
          <div className="ov-hero-actions">
            <button type="button" className="btn-pill btn-primary" onClick={() => onNavigate('my-day')}>
              Apri La mia giornata <ArrowRight size={16} />
            </button>
            <button type="button" className="btn-pill btn-secondary" onClick={() => onOpenGuide('perimeter')}>
              <BookOpen size={16} /> Come funziona
            </button>
          </div>
        </div>

        <dl className="ov-status" aria-label="Stato reale dei collegamenti">
          <div className="ov-status-row">
            <dt>Ponte locale (5174)</dt>
            <dd>
              <span className={`ov-dot ${bridgeConnected ? 'is-ok' : 'is-off'}`} />
              {bridgeConnected ? 'Connesso' : 'Non raggiungibile'}
            </dd>
          </div>
          <div className="ov-status-row" title={collectionLabel.hint}>
            <dt>Raccolta Antigravity</dt>
            <dd>
              <span className={`ov-dot is-${collectionLabel.tone}`} />
              {collectionLabel.text}
            </dd>
          </div>
          <div className="ov-status-row">
            <dt>Dati mostrati</dt>
            <dd>
              <span className={`mode-badge ${isLive ? 'is-live' : 'is-demo'}`}>{isLive ? 'LIVE' : 'DEMO'}</span>
            </dd>
          </div>
          <div className="ov-status-row">
            <dt>Server hexad-master</dt>
            <dd>
              <Network size={14} aria-hidden="true" /> {HEXAD_FACTS.mcpTools} tool · via MCP
            </dd>
          </div>
          <p className="ov-status-note">{collectionLabel.hint}</p>
        </dl>
      </section>

      <section className="ov-section" aria-labelledby="ov-news-title">
        <div className="ov-section-head">
          <h2 id="ov-news-title">Novità HEXAD {HEXAD_FACTS.version}</h2>
          <span className="ov-section-sub">I cinque pilastri verificati dalle demo e dalla suite automatica</span>
        </div>
        <div className="ov-pillars">
          {PILLARS.map((p, idx) => (
            <article key={p.id} className="ov-pillar">
              <div className="ov-pillar-top">
                <span className="ov-pillar-icon">{p.icon}</span>
                <span className="ov-pillar-index">0{idx + 1}</span>
              </div>
              <h3>{p.title}</h3>
              <p>{p.body}</p>
              <div className="ov-pillar-foot">
                <span className="ov-proof">
                  <CheckCircle2 size={13} aria-hidden="true" /> {p.proof}
                </span>
                <button type="button" className="link-btn" onClick={() => onOpenGuide(p.guide)}>
                  Guida <ArrowRight size={13} />
                </button>
              </div>
            </article>
          ))}
        </div>
      </section>

      <section className="ov-section" aria-labelledby="ov-quick-title">
        <div className="ov-section-head">
          <h2 id="ov-quick-title">Vai a</h2>
        </div>
        <div className="ov-quick">
          {QUICK_LINKS.map((q) => (
            <button key={q.id} type="button" className="ov-quick-tile" onClick={() => onNavigate(q.id)}>
              <span className="ov-quick-icon">{q.icon}</span>
              <span className="ov-quick-text">
                <strong>{q.label}</strong>
                <span>{q.hint}</span>
              </span>
              <ArrowRight size={16} className="ov-quick-arrow" />
            </button>
          ))}
        </div>
      </section>

      <section className="ov-engines" aria-label="I sei motori di HEXAD">
        {ENGINES.map((e) => (
          <div key={e} className="ov-engine">
            <img src={`/brand/${e}/${e}_symbol_color.svg`} alt="" width={28} height={28} />
            <span>{e.toUpperCase()}</span>
          </div>
        ))}
      </section>
    </>
  );
}
