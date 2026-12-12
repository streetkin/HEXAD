import { useEffect, useState } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Check,
  Copy,
  Network,
  ShieldAlert,
  ShieldCheck,
  TrafficCone,
} from 'lucide-react';
import type { NavSectionId } from './types';

export type GuideId = 'perimeter' | 'quarantine' | 'tools' | 'rules';

interface GuidesViewProps {
  guide: GuideId;
  onGuideChange: (id: GuideId) => void;
  onNavigate: (id: NavSectionId) => void;
  topbarTools: React.ReactNode;
}

const GUIDES: { id: GuideId; title: string; short: string; icon: React.ReactNode }[] = [
  { id: 'perimeter', title: 'Come funziona il perimetro deterministico', short: 'Perimetro deterministico', icon: <ShieldCheck size={18} /> },
  { id: 'quarantine', title: 'HEXAD 2.0: multi-agente e quarantena chirurgica', short: 'Multi-agente & quarantena', icon: <ShieldAlert size={18} /> },
  { id: 'tools', title: 'Collegare i tuoi strumenti', short: 'Antigravity, Claude Code, Cursor', icon: <Network size={18} /> },
  { id: 'rules', title: 'Regole, semafori e AGENTS.md', short: 'Regole & semafori', icon: <TrafficCone size={18} /> },
];

/* ------------------------------------------------------------------ utilità */

function CopyBlock({ code, label }: { code: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      setCopied(false);
    }
  };
  return (
    <div className="gd-code">
      <div className="gd-code-head">
        <span>{label || 'Snippet'}</span>
        <button type="button" className="gd-copy" onClick={copy} aria-label={`Copia ${label || 'snippet'}`}>
          {copied ? <Check size={14} /> : <Copy size={14} />}
          {copied ? 'Copiato' : 'Copia'}
        </button>
      </div>
      <pre>
        <code>{code}</code>
      </pre>
    </div>
  );
}

interface Step {
  id: string;
  label: string;
  sub: string;
  title: string;
  body: React.ReactNode;
}

function StepPager({ steps, index, onIndex }: { steps: Step[]; index: number; onIndex: (i: number) => void }) {
  return (
    <div className="gd-pager">
      <button
        type="button"
        className="btn-pill btn-secondary"
        onClick={() => onIndex(Math.max(0, index - 1))}
        disabled={index === 0}
      >
        <ArrowLeft size={15} /> Indietro
      </button>
      <div className="gd-pager-dots" role="tablist" aria-label="Passi della guida">
        {steps.map((s, i) => (
          <button
            key={s.id}
            type="button"
            role="tab"
            aria-selected={i === index}
            aria-label={`Passo ${i + 1}: ${s.label}`}
            className={`gd-dot ${i === index ? 'is-active' : i < index ? 'is-done' : ''}`}
            onClick={() => onIndex(i)}
          />
        ))}
      </div>
      <button
        type="button"
        className="btn-pill btn-primary"
        onClick={() => onIndex(Math.min(steps.length - 1, index + 1))}
        disabled={index === steps.length - 1}
      >
        Avanti <ArrowRight size={15} />
      </button>
    </div>
  );
}

function StepDetail({ step, index, total }: { step: Step; index: number; total: number }) {
  return (
    <div className="gd-detail" aria-live="polite">
      <span className="gd-detail-step">
        Passo {index + 1} di {total}
      </span>
      <h3>{step.title}</h3>
      <div className="gd-detail-body">{step.body}</div>
    </div>
  );
}

/** Diagramma a flusso cliccabile: orizzontale su schermi larghi, verticale su schermi stretti. */
function FlowDiagram({
  steps,
  index,
  onIndex,
  ariaLabel,
}: {
  steps: Step[];
  index: number;
  onIndex: (i: number) => void;
  ariaLabel: string;
}) {
  const nodeState = (i: number) => (i === index ? 'is-active' : i < index ? 'is-done' : '');
  const keyHandler = (i: number) => (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      onIndex(i);
    }
  };

  const W = 196;
  const GAP = 30;
  const hWidth = steps.length * W + (steps.length - 1) * GAP;
  const VH = 74;
  const VGAP = 26;
  const vHeight = steps.length * VH + (steps.length - 1) * VGAP;

  return (
    <div className="gd-flow" role="group" aria-label={ariaLabel}>
      <svg className="gd-flow-h" viewBox={`-4 -4 ${hWidth + 8} 128`} preserveAspectRatio="xMidYMid meet">
        <defs>
          <marker id="gd-arrow-h" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
            <path d="M0,0 L10,5 L0,10 z" className="gd-arrow-head" />
          </marker>
        </defs>
        {steps.map((s, i) => {
          const x = i * (W + GAP);
          return (
            <g key={s.id}>
              {i > 0 && (
                <line
                  x1={x - GAP + 2}
                  y1={60}
                  x2={x - 3}
                  y2={60}
                  className={`gd-edge ${i <= index ? 'is-lit' : ''}`}
                  markerEnd="url(#gd-arrow-h)"
                />
              )}
              <g
                className={`gd-node ${nodeState(i)}`}
                role="button"
                tabIndex={0}
                aria-pressed={i === index}
                aria-label={`${i + 1}. ${s.label}`}
                onClick={() => onIndex(i)}
                onKeyDown={keyHandler(i)}
              >
                <rect x={x} y={12} width={W} height={96} rx={14} />
                <text x={x + 18} y={40} className="gd-node-num">
                  {String(i + 1).padStart(2, '0')}
                </text>
                <text x={x + 18} y={68} className="gd-node-label is-lg">
                  {s.label}
                </text>
                <text x={x + 18} y={91} className="gd-node-sub is-lg">
                  {s.sub}
                </text>
              </g>
            </g>
          );
        })}
      </svg>

      <svg className="gd-flow-v" viewBox={`-4 -4 328 ${vHeight + 8}`} preserveAspectRatio="xMidYMin meet">
        <defs>
          <marker id="gd-arrow-v" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
            <path d="M0,0 L10,5 L0,10 z" className="gd-arrow-head" />
          </marker>
        </defs>
        {steps.map((s, i) => {
          const y = i * (VH + VGAP);
          return (
            <g key={s.id}>
              {i > 0 && (
                <line
                  x1={40}
                  y1={y - VGAP + 2}
                  x2={40}
                  y2={y - 3}
                  className={`gd-edge ${i <= index ? 'is-lit' : ''}`}
                  markerEnd="url(#gd-arrow-v)"
                />
              )}
              <g
                className={`gd-node ${nodeState(i)}`}
                role="button"
                tabIndex={0}
                aria-pressed={i === index}
                aria-label={`${i + 1}. ${s.label}`}
                onClick={() => onIndex(i)}
                onKeyDown={keyHandler(i)}
              >
                <rect x={0} y={y} width={320} height={VH} rx={14} />
                <text x={18} y={y + 44} className="gd-node-num">
                  {String(i + 1).padStart(2, '0')}
                </text>
                <text x={62} y={y + 33} className="gd-node-label">
                  {s.label}
                </text>
                <text x={62} y={y + 55} className="gd-node-sub">
                  {s.sub}
                </text>
              </g>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

/* ------------------------------------------------- guida 1: perimetro */

const PERIMETER_STEPS: Step[] = [
  {
    id: 'request',
    label: 'Richiesta agente',
    sub: 'Chiamata MCP',
    title: 'L’agente chiede di agire',
    body: (
      <>
        <p>
          Un agente vuole eseguire un comando, modificare una funzione protetta o scrivere un file. Invece di farlo
          direttamente, chiama il server MCP <code>hexad-master</code>, per esempio lo strumento{' '}
          <code>demon_action_gate</code> con il comando proposto.
        </p>
        <p className="gd-note">Nessuna decisione viene presa dall’AI: da qui in poi tutto è deterministico.</p>
      </>
    ),
  },
  {
    id: 'sign',
    label: 'Firma + nonce',
    sub: 'HMAC + anti-replay',
    title: 'Identità verificata, niente replay',
    body: (
      <>
        <p>
          Nel livello cibernetico 2.0 ogni richiesta porta la firma HMAC del passaporto dell’agente, un nonce
          monouso e un timestamp. Una richiesta ripetuta, scaduta o con firma sbagliata viene rifiutata prima di
          arrivare al gate.
        </p>
        <ul>
          <li>Il passaporto lega l’agente all’hash della sua policy.</li>
          <li>Il keyring è persistente: la verifica funziona anche dopo un riavvio.</li>
        </ul>
      </>
    ),
  },
  {
    id: 'gate',
    label: 'Action Gate',
    sub: 'Regole · AST · anticorpi',
    title: 'Controlli deterministici',
    body: (
      <>
        <p>Tre controlli indipendenti, sempre uguali per lo stesso input:</p>
        <ul>
          <li>
            <strong>DemonActionGate</strong>: cancellazioni di unità, uscite dal workspace, force push… con tecnica
            MITRE (es. T1485).
          </li>
          <li>
            <strong>HexadGuardian</strong>: invarianza AST delle funzioni protette (il prompt non basta per
            autorizzare una modifica).
          </li>
          <li>
            <strong>Anticorpi</strong>: schemi vietati appresi in <code>.hexad/thymus_antibodies.json</code>.
          </li>
        </ul>
        <CopyBlock
          label="Esito reale di demon_action_gate"
          code={`{
  "command": "Remove-Item C:\\\\* -Recurse -Force",
  "verdict": "BLOCK",
  "matched_rules": ["windows_drive_wipe", "delete_outside_workspace"],
  "mitre_techniques": ["T1485"]
}`}
        />
      </>
    ),
  },
  {
    id: 'human',
    label: 'Consenso umano',
    sub: 'Approvazione firmata',
    title: 'Quando serve, decide una persona',
    body: (
      <>
        <p>
          Se l’esito è <code>REQUIRE_HUMAN</code>, l’azione resta ferma. Solo un’approvazione firmata da un
          approvatore registrato la sblocca, e il nome dell’approvatore finisce nel registro.
        </p>
        <p className="gd-note">Senza approvazione: verdetto REQUIRE_HUMAN, allowed = false.</p>
      </>
    ),
  },
  {
    id: 'ledger',
    label: 'Ledger a catena',
    sub: 'Hash + ancora',
    title: 'Una traccia che non si può riscrivere',
    body: (
      <>
        <p>
          Ogni decisione viene aggiunta a un registro in cui ogni riga contiene l’hash della precedente. Un’ancora
          firmata registra l’ultima posizione: se qualcuno cancella le ultime righe, la verifica lo scopre.
        </p>
        <p>
          Puoi controllarlo in qualsiasi momento, in sola lettura, chiedendo all’agente di usare{' '}
          <code>cybernetic_verify_integrity</code>.
        </p>
      </>
    ),
  },
];

function PerimeterGuide() {
  const [idx, setIdx] = useState(0);
  return (
    <>
      <FlowDiagram
        steps={PERIMETER_STEPS}
        index={idx}
        onIndex={setIdx}
        ariaLabel="Schema del perimetro deterministico"
      />
      <StepDetail step={PERIMETER_STEPS[idx]} index={idx} total={PERIMETER_STEPS.length} />
      <StepPager steps={PERIMETER_STEPS} index={idx} onIndex={setIdx} />
    </>
  );
}

/* -------------------------------------------- guida 2: quarantena */

const QUARANTINE_STEPS: Step[] = [
  {
    id: 'passports',
    label: 'Agenti con passaporto',
    sub: 'Tutti operativi',
    title: 'Quattro agenti, quattro identità',
    body: (
      <p>
        Ogni agente parla con il gateway HEXAD usando il proprio passaporto. Le policy sono diverse per ruolo
        (sviluppo, revisione, operazioni) e ogni richiesta è firmata.
      </p>
    ),
  },
  {
    id: 'anomaly',
    label: 'Comportamento anomalo',
    sub: 'Strike sull’agente X',
    title: 'Un agente inizia a sbagliare',
    body: (
      <p>
        L’agente X tenta ripetutamente azioni bloccate (o richieste con firma non valida). Il gateway conta gli
        strike <strong>solo per quell’identità</strong>: gli altri agenti non ne risentono.
      </p>
    ),
  },
  {
    id: 'isolate',
    label: 'Quarantena chirurgica',
    sub: 'Solo X isolato',
    title: 'Isolamento senza blackout',
    body: (
      <>
        <p>
          Superata la soglia, l’agente X va in quarantena: le sue richieste vengono rifiutate. Gli agenti A, B e C
          continuano a lavorare normalmente. È la differenza con uno spegnimento generale, che sarebbe un
          denial-of-service autoinflitto.
        </p>
        <p className="gd-note">Verificato anche sotto carico concorrente nella demo multi-agente.</p>
      </>
    ),
  },
  {
    id: 'antibody',
    label: 'Anticorpo condiviso',
    sub: 'Lo schema diventa regola',
    title: 'L’attacco diventa una regola per tutti',
    body: (
      <p>
        Lo schema dell’azione malevola viene sintetizzato come anticorpo e registrato con firma. Da quel momento
        qualsiasi agente che provi la stessa azione viene bloccato al primo tentativo.
      </p>
    ),
  },
  {
    id: 'release',
    label: 'Rotazione & rilascio',
    sub: 'Nuova chiave, decide un umano',
    title: 'Crypto-agility e rientro controllato',
    body: (
      <p>
        La chiave dell’agente X viene ruotata a caldo (le altre restano valide). Il rientro dalla quarantena non è
        automatico: serve il rilascio firmato da una persona, che resta nel ledger.
      </p>
    ),
  },
];

function QuarantineDiagram({ step }: { step: number }) {
  const agents = [
    { id: 'A', x: 90, y: 70, role: 'Sviluppo' },
    { id: 'B', x: 90, y: 250, role: 'Revisione' },
    { id: 'C', x: 610, y: 70, role: 'Operazioni' },
    { id: 'X', x: 610, y: 250, role: 'Sospetto' },
  ];
  const hub = { x: 350, y: 160 };
  const xState = step === 0 ? 'ok' : step === 1 ? 'warn' : step === 4 ? 'release' : 'quarantine';

  return (
    <svg className="gd-q" viewBox="0 0 700 330" role="img" aria-label="Schema di quarantena chirurgica multi-agente">
      {agents.map((a) => {
        const isX = a.id === 'X';
        const cls = isX ? `gd-q-link is-${xState}` : 'gd-q-link is-ok';
        return (
          <line key={`l-${a.id}`} x1={a.x} y1={a.y} x2={hub.x} y2={hub.y} className={cls} />
        );
      })}
      {step >= 2 && step < 4 && (
        <g className="gd-q-cut" transform="translate(480 205)">
          <circle r="15" />
          <path d="M-6,-6 L6,6 M6,-6 L-6,6" />
        </g>
      )}

      <g className="gd-q-hub">
        <rect x={hub.x - 92} y={hub.y - 42} width={184} height={84} rx={18} />
        <text x={hub.x} y={hub.y - 6} textAnchor="middle" className="gd-q-hub-title">
          Gateway HEXAD
        </text>
        <text x={hub.x} y={hub.y + 18} textAnchor="middle" className="gd-q-hub-sub">
          firma · gate · ledger
        </text>
      </g>

      {step >= 3 && (
        <g className="gd-q-antibody" transform={`translate(${hub.x} ${hub.y + 82})`}>
          <rect x={-86} y={-17} width={172} height={34} rx={17} />
          <text textAnchor="middle" y={5}>
            Anticorpo condiviso
          </text>
        </g>
      )}

      {agents.map((a) => {
        const isX = a.id === 'X';
        const state = isX ? xState : 'ok';
        return (
          <g key={a.id} className={`gd-q-agent is-${state}`}>
            <circle cx={a.x} cy={a.y} r={38} />
            <text x={a.x} y={a.y + 2} textAnchor="middle" className="gd-q-agent-id">
              {a.id}
            </text>
            <text x={a.x} y={a.y + 20} textAnchor="middle" className="gd-q-agent-role">
              {a.role}
            </text>
            {isX && step === 1 && (
              <text x={a.x} y={a.y - 50} textAnchor="middle" className="gd-q-tag">
                strike 3/3
              </text>
            )}
            {isX && step >= 2 && step < 4 && (
              <text x={a.x} y={a.y - 50} textAnchor="middle" className="gd-q-tag">
                IN QUARANTENA
              </text>
            )}
            {isX && step === 4 && (
              <text x={a.x} y={a.y - 50} textAnchor="middle" className="gd-q-tag">
                chiave ruotata
              </text>
            )}
            {!isX && step >= 3 && (
              <text x={a.x} y={a.y - 50} textAnchor="middle" className="gd-q-tag is-ok">
                protetto
              </text>
            )}
          </g>
        );
      })}

      {step === 4 && (
        <g className="gd-q-human" transform="translate(610 312)">
          <rect x={-70} y={-14} width={140} height={28} rx={14} />
          <text textAnchor="middle" y={5}>
            Approvatore umano
          </text>
        </g>
      )}
    </svg>
  );
}

function QuarantineGuide() {
  const [idx, setIdx] = useState(0);
  return (
    <>
      <div className="gd-q-wrap">
        <QuarantineDiagram step={idx} />
        <div className="gd-q-legend" aria-hidden="true">
          <span>
            <i className="lg-ok" /> operativo
          </span>
          <span>
            <i className="lg-warn" /> sotto osservazione
          </span>
          <span>
            <i className="lg-bad" /> isolato
          </span>
        </div>
      </div>
      <div className="gd-steps-row" role="tablist" aria-label="Passi della quarantena">
        {QUARANTINE_STEPS.map((s, i) => (
          <button
            key={s.id}
            type="button"
            role="tab"
            aria-selected={i === idx}
            className={`gd-step-chip ${i === idx ? 'is-active' : i < idx ? 'is-done' : ''}`}
            onClick={() => setIdx(i)}
          >
            <span className="gd-step-chip-num">{i + 1}</span>
            {s.label}
          </button>
        ))}
      </div>
      <StepDetail step={QUARANTINE_STEPS[idx]} index={idx} total={QUARANTINE_STEPS.length} />
      <StepPager steps={QUARANTINE_STEPS} index={idx} onIndex={setIdx} />
    </>
  );
}

/* ------------------------------------------ guida 3: strumenti */

type ToolId = 'antigravity' | 'claude' | 'cursor';

const MCP_JSON = `{
  "mcpServers": {
    "hexad-master": {
      "command": "python",
      "args": ["Hexad-Engine/hexad_mcp.py"]
    }
  }
}`;

const TOOL_INFO: Record<
  ToolId,
  { name: string; channel: 'bridge' | 'mcp'; summary: string; steps: { text: React.ReactNode; code?: string; codeLabel?: string }[] }
> = {
  antigravity: {
    name: 'Antigravity',
    channel: 'bridge',
    summary:
      'È l’unico strumento che il ponte locale segue dal vivo: legge il transcript della conversazione e porta gli eventi nel filo del lavoro.',
    steps: [
      {
        text: 'Avvia ponte e piattaforma con il file di avvio, oppure a mano:',
        code: 'python hexad-platform\\bridge\\antigravity_bridge_server.py',
        codeLabel: 'PowerShell · ponte locale (porta 5174)',
      },
      {
        text: 'Apri Collegamenti → Configurazione e diagnostica e inserisci l’ID della conversazione Antigravity e il workspace.',
      },
      {
        text: 'Avvia una sessione in La mia giornata e premi “Attiva raccolta nella sessione”. Il badge passa a LIVE solo quando il transcript esiste davvero.',
      },
    ],
  },
  claude: {
    name: 'Claude Code',
    channel: 'mcp',
    summary:
      'Claude Code usa HEXAD tramite MCP: i controlli (gate, invarianza, anticorpi) passano da hexad-master e i semafori compaiono in Regole & HEXAD. Le conversazioni di Claude Code non vengono raccolte dal ponte.',
    steps: [
      {
        text: 'Nella radice del progetto è già presente .mcp.json con il server hexad-master:',
        code: MCP_JSON,
        codeLabel: '.mcp.json',
      },
      {
        text: 'In alternativa, registralo da terminale nella cartella del progetto:',
        code: 'claude mcp add hexad-master -- python Hexad-Engine/hexad_mcp.py',
        codeLabel: 'PowerShell',
      },
      {
        text: 'Dopo un aggiornamento di HEXAD riavvia la sessione di Claude Code: un server avviato prima espone ancora i tool vecchi (devono essere 30, incluso cybernetic_verify_integrity).',
      },
    ],
  },
  cursor: {
    name: 'Cursor',
    channel: 'mcp',
    summary:
      'Come Claude Code, Cursor passa da MCP. I controlli sono registrati nel registro del progetto; le chat di Cursor non vengono raccolte dal ponte.',
    steps: [
      {
        text: 'Crea .cursor/mcp.json nella radice del progetto (percorso assoluto consigliato):',
        code: `{
  "mcpServers": {
    "hexad-master": {
      "command": "python",
      "args": ["C:\\\\percorso\\\\del\\\\progetto\\\\Hexad-Engine\\\\hexad_mcp.py"]
    }
  }
}`,
        codeLabel: '.cursor/mcp.json',
      },
      {
        text: 'Apri le impostazioni MCP di Cursor e verifica che hexad-master risulti attivo con 30 tool.',
      },
    ],
  },
};

function ToolsDiagram({ tool, onTool }: { tool: ToolId; onTool: (t: ToolId) => void }) {
  const tools: { id: ToolId; y: number }[] = [
    { id: 'antigravity', y: 50 },
    { id: 'claude', y: 150 },
    { id: 'cursor', y: 250 },
  ];
  const key = (t: ToolId) => (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      onTool(t);
    }
  };
  return (
    <svg className="gd-tools" viewBox="0 0 700 300" role="group" aria-label="Canali di collegamento degli strumenti">
      {/* canali */}
      <path d="M190,50 C260,50 270,70 330,70" className={`gd-ch is-bridge ${tool === 'antigravity' ? 'is-lit' : ''}`} />
      <path d="M190,150 C260,150 270,215 330,215" className={`gd-ch is-mcp ${tool === 'claude' ? 'is-lit' : ''}`} />
      <path d="M190,250 C260,250 270,215 330,215" className={`gd-ch is-mcp ${tool === 'cursor' ? 'is-lit' : ''}`} />
      <path d="M490,70 C540,70 540,150 560,150" className={`gd-ch is-bridge ${tool === 'antigravity' ? 'is-lit' : ''}`} />
      <path d="M490,215 C540,215 540,150 560,150" className={`gd-ch is-mcp ${tool !== 'antigravity' ? 'is-lit' : ''}`} />

      {tools.map((t) => (
        <g
          key={t.id}
          className={`gd-node ${tool === t.id ? 'is-active' : ''}`}
          role="button"
          tabIndex={0}
          aria-pressed={tool === t.id}
          onClick={() => onTool(t.id)}
          onKeyDown={key(t.id)}
        >
          <rect x={20} y={t.y - 28} width={170} height={56} rx={14} />
          <text x={105} y={t.y + 6} textAnchor="middle" className="gd-node-label">
            {TOOL_INFO[t.id].name}
          </text>
        </g>
      ))}

      <g className="gd-box">
        <rect x={330} y={40} width={160} height={60} rx={14} />
        <text x={410} y={66} textAnchor="middle" className="gd-node-label">
          Ponte 5174
        </text>
        <text x={410} y={86} textAnchor="middle" className="gd-node-sub">
          live · transcript
        </text>
      </g>
      <g className="gd-box">
        <rect x={330} y={185} width={160} height={60} rx={14} />
        <text x={410} y={211} textAnchor="middle" className="gd-node-label">
          hexad-master
        </text>
        <text x={410} y={231} textAnchor="middle" className="gd-node-sub">
          MCP stdio · 30 tool
        </text>
      </g>
      <g className="gd-box is-core">
        <rect x={560} y={110} width={125} height={80} rx={16} />
        <text x={622} y={146} textAnchor="middle" className="gd-node-label">
          Piattaforma
        </text>
        <text x={622} y={168} textAnchor="middle" className="gd-node-sub">
          filo · semafori
        </text>
      </g>
    </svg>
  );
}

function ToolsGuide() {
  const [tool, setTool] = useState<ToolId>('claude');
  const info = TOOL_INFO[tool];
  return (
    <>
      <div className="gd-tool-switch" role="tablist" aria-label="Strumento">
        {(Object.keys(TOOL_INFO) as ToolId[]).map((t) => (
          <button
            key={t}
            type="button"
            role="tab"
            aria-selected={tool === t}
            className={`gd-step-chip ${tool === t ? 'is-active' : ''}`}
            onClick={() => setTool(t)}
          >
            {TOOL_INFO[t].name}
            <span className={`gd-channel-tag is-${TOOL_INFO[t].channel}`}>
              {TOOL_INFO[t].channel === 'bridge' ? 'live nel ponte' : 'via MCP'}
            </span>
          </button>
        ))}
      </div>
      <ToolsDiagram tool={tool} onTool={setTool} />

      <div className="gd-honest">
        <div>
          <strong>Live nel ponte</strong>
          <span>Solo Antigravity: eventi della conversazione letti dal transcript.</span>
        </div>
        <div>
          <strong>Via MCP</strong>
          <span>Claude Code e Cursor: controlli e semafori sì, conversazioni no.</span>
        </div>
      </div>

      <div className="gd-detail">
        <span className="gd-detail-step">{info.name}</span>
        <p className="gd-lead">{info.summary}</p>
        <ol className="gd-steps-list">
          {info.steps.map((s, i) => (
            <li key={i}>
              <p>{s.text}</p>
              {s.code && <CopyBlock code={s.code} label={s.codeLabel} />}
            </li>
          ))}
        </ol>
        <CopyBlock
          label="Prova di collegamento da chiedere all'agente"
          code="Usa lo strumento hexad_status_telemetry e poi cybernetic_verify_integrity sul workspace corrente."
        />
      </div>
    </>
  );
}

/* --------------------------------------- guida 4: regole e semafori */

const RULES_STEPS: Step[] = [
  {
    id: 'agents',
    label: 'AGENTS.md',
    sub: 'Le regole del progetto',
    title: 'Regole lette dall’agente',
    body: (
      <>
        <p>
          <code>AGENTS.md</code> nella radice del progetto contiene le regole operative che Antigravity, Claude Code
          e Cursor leggono all’inizio del lavoro. Lo modifichi in Regole &amp; HEXAD → Regole progetto.
        </p>
        <p className="gd-note">
          “Salva regole” scrive davvero il file su disco: la piattaforma chiede sempre conferma prima.
        </p>
      </>
    ),
  },
  {
    id: 'antibodies',
    label: 'Regole vietate',
    sub: 'Anticorpi',
    title: 'Schemi che non devono mai passare',
    body: (
      <p>
        Le regole vietate (anticorpi) sono espressioni regolari salvate in{' '}
        <code>.hexad/thymus_antibodies.json</code>: wipe di dischi, force push, drop di database, placeholder che
        fingono codice implementato. Puoi aggiungerle o rimuoverle in Regole &amp; HEXAD → Regole vietate.
      </p>
    ),
  },
  {
    id: 'first',
    label: 'Il primo semaforo',
    sub: 'Una chiamata MCP',
    title: 'Fai comparire il primo semaforo',
    body: (
      <>
        <p>
          I semafori arrivano da <code>.hexad/audit_trail.jsonl</code>, scritto dal server MCP a ogni controllo. Con
          l’agente collegato via MCP (guida 3), chiedigli:
        </p>
        <CopyBlock
          label="Prompt per un semaforo ROSSO (non esegue nulla)"
          code="Usa demon_action_gate per valutare questo comando, senza eseguirlo: rm -rf /"
        />
        <CopyBlock
          label="Prompt per un semaforo VERDE"
          code="Usa demon_action_gate per valutare questo comando, senza eseguirlo: git status"
        />
        <p>Entro pochi secondi il semaforo compare in Regole &amp; HEXAD → Semafori live.</p>
      </>
    ),
  },
  {
    id: 'read',
    label: 'Leggere i colori',
    sub: 'Rosso · giallo · verde',
    title: 'Cosa significa ogni colore',
    body: (
      <ul>
        <li>
          <strong>Rosso</strong>: bloccato (gate, anticorpo o funzione protetta modificata).
        </li>
        <li>
          <strong>Giallo</strong>: serve conferma umana (es. modifica a codice protetto da verificare).
        </li>
        <li>
          <strong>Verde</strong>: approvato dai controlli deterministici.
        </li>
      </ul>
    ),
  },
];

function TrafficLight({ step }: { step: number }) {
  const lit = step === 3 ? 'all' : step === 2 ? 'red' : 'none';
  return (
    <svg className="gd-light" viewBox="0 0 520 220" role="img" aria-label="Dal controllo MCP al semaforo">
      <g className="gd-box">
        <rect x={10} y={80} width={120} height={60} rx={14} />
        <text x={70} y={106} textAnchor="middle" className="gd-node-label">
          Agente
        </text>
        <text x={70} y={126} textAnchor="middle" className="gd-node-sub">
          chiamata MCP
        </text>
      </g>
      <line x1={130} y1={110} x2={186} y2={110} className={`gd-edge ${step >= 2 ? 'is-lit' : ''}`} />
      <g className="gd-box">
        <rect x={186} y={80} width={150} height={60} rx={14} />
        <text x={261} y={106} textAnchor="middle" className="gd-node-label">
          audit_trail
        </text>
        <text x={261} y={126} textAnchor="middle" className="gd-node-sub">
          .hexad/*.jsonl
        </text>
      </g>
      <line x1={336} y1={110} x2={400} y2={110} className={`gd-edge ${step >= 2 ? 'is-lit' : ''}`} />
      <g className="gd-tl">
        <rect x={400} y={10} width={96} height={200} rx={26} className="gd-tl-body" />
        <circle cx={448} cy={55} r={24} className={`gd-tl-lamp is-red ${lit === 'red' || lit === 'all' ? 'is-on' : ''}`} />
        <circle cx={448} cy={110} r={24} className={`gd-tl-lamp is-yellow ${lit === 'all' ? 'is-on' : ''}`} />
        <circle cx={448} cy={165} r={24} className={`gd-tl-lamp is-green ${lit === 'all' ? 'is-on' : ''}`} />
      </g>
    </svg>
  );
}

function RulesGuide({ onNavigate }: { onNavigate: (id: NavSectionId) => void }) {
  const [idx, setIdx] = useState(0);
  return (
    <>
      <div className="gd-split">
        <TrafficLight step={idx} />
        <div className="gd-steps-col" role="tablist" aria-label="Passi">
          {RULES_STEPS.map((s, i) => (
            <button
              key={s.id}
              type="button"
              role="tab"
              aria-selected={i === idx}
              className={`gd-step-chip is-block ${i === idx ? 'is-active' : i < idx ? 'is-done' : ''}`}
              onClick={() => setIdx(i)}
            >
              <span className="gd-step-chip-num">{i + 1}</span>
              <span>
                {s.label}
                <small>{s.sub}</small>
              </span>
            </button>
          ))}
        </div>
      </div>
      <StepDetail step={RULES_STEPS[idx]} index={idx} total={RULES_STEPS.length} />
      <StepPager steps={RULES_STEPS} index={idx} onIndex={setIdx} />
      <button type="button" className="btn-pill btn-secondary gd-goto" onClick={() => onNavigate('governance')}>
        <ShieldCheck size={16} /> Apri Regole &amp; HEXAD
      </button>
    </>
  );
}

/* ------------------------------------------------------------ vista */

export function GuidesView({ guide, onGuideChange, onNavigate, topbarTools }: GuidesViewProps) {
  const current = GUIDES.find((g) => g.id === guide) ?? GUIDES[0];

  useEffect(() => {
    document.querySelector('.main-area')?.scrollTo?.({ top: 0 });
  }, [guide]);

  return (
    <>
      <header className="topbar">
        <div className="greeting-block">
          <span className="eyebrow">
            <BookOpen size={13} aria-hidden="true" /> Guide interattive
          </span>
          <h1>{current.title}</h1>
        </div>
        {topbarTools}
      </header>

      <div className="gd-layout">
        <nav className="gd-index" aria-label="Elenco guide">
          {GUIDES.map((g, i) => (
            <button
              key={g.id}
              type="button"
              className={`gd-index-item ${g.id === guide ? 'is-active' : ''}`}
              aria-current={g.id === guide ? 'page' : undefined}
              onClick={() => onGuideChange(g.id)}
            >
              <span className="gd-index-num">{i + 1}</span>
              <span className="gd-index-icon">{g.icon}</span>
              <span className="gd-index-text">{g.short}</span>
            </button>
          ))}
        </nav>

        <section className="gd-stage" key={guide}>
          {guide === 'perimeter' && <PerimeterGuide />}
          {guide === 'quarantine' && <QuarantineGuide />}
          {guide === 'tools' && <ToolsGuide />}
          {guide === 'rules' && <RulesGuide onNavigate={onNavigate} />}
        </section>
      </div>
    </>
  );
}
