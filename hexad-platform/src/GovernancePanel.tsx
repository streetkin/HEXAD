import { useEffect, useState } from 'react';
import {
  ShieldCheck,
  ShieldAlert,
  AlertTriangle,
  CheckCircle2,
  Save,
  Trash2,
  Plus,
  RefreshCw,
  BookOpen,
} from 'lucide-react';
import { ConfirmDialog } from './ConfirmDialog';

interface GovernanceAuditEntry {
  id: string;
  timestampMs: number;
  timestampIso: string;
  tool: string;
  severity: 'RED' | 'YELLOW' | 'GREEN';
  verdict: string;
  target: string;
  reason: string;
  rules: string[];
  requiresHumanConfirm?: boolean;
}

interface GovernanceAntibody {
  antibody_id: string;
  epitope_signature: string;
  antigen_category: string;
  description: string;
  created_at?: string;
  times_neutralized?: number;
}

interface GovernanceStatePayload {
  ok: boolean;
  workspacePath: string;
  agentsMdExists: boolean;
  agentsMd: string;
  invariantsSummary: {
    protectedFilesCount: number;
    protectedSymbolsCount: number;
    sampleFiles: string[];
  };
  antibodies: GovernanceAntibody[];
  auditTrail: GovernanceAuditEntry[];
  counts: {
    red: number;
    yellow: number;
    green: number;
  };
}

interface GovernancePanelProps {
  bridgeUrl: string;
  workspacePath: string;
  topbarTools: React.ReactNode;
  onOpenGuide?: () => void;
}

export function GovernancePanel({ bridgeUrl, workspacePath, topbarTools, onOpenGuide }: GovernancePanelProps) {
  const [data, setData] = useState<GovernanceStatePayload | null>(null);
  const [activeTab, setActiveTab] = useState<'signals' | 'rules' | 'antibodies'>('signals');
  const [signalFilter, setSignalFilter] = useState<'ALL' | 'RED' | 'YELLOW' | 'GREEN'>('ALL');
  const [rulesDraft, setRulesDraft] = useState('');
  const [rulesDirty, setRulesDirty] = useState(false);
  const [savingRules, setSavingRules] = useState(false);
  const [newSig, setNewSig] = useState('');
  const [newDesc, setNewDesc] = useState('');
  const [feedback, setFeedback] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);
  const [loading, setLoading] = useState(true);
  const [confirmSave, setConfirmSave] = useState(false);

  const fetchState = async (preserveDraft = true) => {
    try {
      const q = workspacePath ? `?workspace=${encodeURIComponent(workspacePath)}` : '';
      const resp = await fetch(`${bridgeUrl}/api/governance/state${q}`);
      const payload: GovernanceStatePayload = await resp.json();
      if (resp.ok && payload.ok) {
        setData(payload);
        if (!preserveDraft || !rulesDirty) {
          setRulesDraft(payload.agentsMd || '');
        }
      }
    } catch {
      // keep previous state silently on transient poll error
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchState(false);
    const id = window.setInterval(() => {
      if (!document.hidden) void fetchState(true);
    }, 4000);
    return () => window.clearInterval(id);
  }, [bridgeUrl, workspacePath]);

  const handleSaveRules = async () => {
    setSavingRules(true);
    setFeedback(null);
    try {
      const resp = await fetch(`${bridgeUrl}/api/governance/rules`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          workspacePath: data?.workspacePath || workspacePath,
          content: rulesDraft,
        }),
      });
      const payload = await resp.json();
      if (!resp.ok || !payload.ok) {
        setFeedback({ kind: 'err', text: payload.error || 'Impossibile salvare AGENTS.md.' });
        return;
      }
      setData(payload);
      setRulesDirty(false);
      setFeedback({ kind: 'ok', text: `Regole salvate in ${payload.workspacePath}\\AGENTS.md.` });
    } catch {
      setFeedback({ kind: 'err', text: 'Ponte locale (5174) non raggiungibile.' });
    } finally {
      setSavingRules(false);
    }
  };

  const handleAddAntibody = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newSig.trim()) return;
    setFeedback(null);
    try {
      const resp = await fetch(`${bridgeUrl}/api/governance/antibodies/add`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          workspacePath: data?.workspacePath || workspacePath,
          signature: newSig.trim(),
          description: newDesc.trim() || 'Regola vietata aggiunta dalla piattaforma HEXAD',
          category: 'CUSTOM_POLICY',
        }),
      });
      const payload = await resp.json();
      if (!resp.ok || !payload.ok) {
        setFeedback({ kind: 'err', text: payload.error || 'Errore nella creazione della regola.' });
        return;
      }
      setData(payload);
      setNewSig('');
      setNewDesc('');
      setFeedback({ kind: 'ok', text: 'Nuova regola vietata (anticorpo) salvata in .hexad/thymus_antibodies.json.' });
    } catch {
      setFeedback({ kind: 'err', text: 'Ponte locale (5174) non raggiungibile.' });
    }
  };

  const handleDeleteAntibody = async (antibodyId: string) => {
    setFeedback(null);
    try {
      const resp = await fetch(`${bridgeUrl}/api/governance/antibodies/delete`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          workspacePath: data?.workspacePath || workspacePath,
          antibodyId,
        }),
      });
      const payload = await resp.json();
      if (resp.ok && payload.ok) {
        setData(payload);
        setFeedback({ kind: 'ok', text: `Regola ${antibodyId} rimossa.` });
      }
    } catch {
      setFeedback({ kind: 'err', text: 'Ponte locale (5174) non raggiungibile.' });
    }
  };

  const filteredSignals = (data?.auditTrail || []).filter(
    (item) => signalFilter === 'ALL' || item.severity === signalFilter,
  );

  return (
    <>
      <header className="topbar">
        <div className="greeting-block">
          <h1>Regole &amp; Supervisione HEXAD</h1>
          <p className="greeting-date">
            {data?.workspacePath || workspacePath} · Controllo semafori Rosso / Giallo / Verde e regole del progetto
          </p>
        </div>
        {topbarTools}
      </header>

      <div className="gov-stats-grid">
        <div className="gov-stat-card is-red">
          <div className="gov-stat-label">
            <ShieldAlert size={16} /> Bloccati (Rosso)
          </div>
          <div className="gov-stat-value">{data?.counts.red ?? 0}</div>
        </div>
        <div className="gov-stat-card is-yellow">
          <div className="gov-stat-label">
            <AlertTriangle size={16} /> Conferma richiesta (Giallo)
          </div>
          <div className="gov-stat-value">{data?.counts.yellow ?? 0}</div>
        </div>
        <div className="gov-stat-card is-green">
          <div className="gov-stat-label">
            <CheckCircle2 size={16} /> Approvati (Verde)
          </div>
          <div className="gov-stat-value">{data?.counts.green ?? 0}</div>
        </div>
        <div className="gov-stat-card">
          <div className="gov-stat-label">
            <ShieldCheck size={16} /> Funzioni protette / Anticorpi
          </div>
          <div className="gov-stat-value">
            {data?.invariantsSummary.protectedSymbolsCount ?? 0} / {data?.antibodies.length ?? 0}
          </div>
        </div>
      </div>

      <div className="gov-tabs-row">
        <div className="local-mode-switch" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'signals'}
            className={`local-mode-btn ${activeTab === 'signals' ? 'is-active' : ''}`}
            onClick={() => setActiveTab('signals')}
          >
            Semafori live ({data?.auditTrail.length ?? 0})
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'rules'}
            className={`local-mode-btn ${activeTab === 'rules' ? 'is-active' : ''}`}
            onClick={() => setActiveTab('rules')}
          >
            Regole progetto (AGENTS.md)
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'antibodies'}
            className={`local-mode-btn ${activeTab === 'antibodies' ? 'is-active' : ''}`}
            onClick={() => setActiveTab('antibodies')}
          >
            Regole vietate ({data?.antibodies.length ?? 0})
          </button>
        </div>

        <button type="button" className="btn-secondary" onClick={() => fetchState(false)}>
          <RefreshCw size={14} /> Aggiorna
        </button>
      </div>

      {feedback && (
        <div className={`local-feedback ${feedback.kind === 'ok' ? 'is-ok' : 'is-err'}`} role="status">
          <span>{feedback.text}</span>
        </div>
      )}

      {activeTab === 'signals' && (
        <section className="gov-panel-card">
          <div className="gov-filter-bar">
            {(['ALL', 'RED', 'YELLOW', 'GREEN'] as const).map((sev) => (
              <button
                key={sev}
                type="button"
                className={`hexad-folder-shortcut-btn ${signalFilter === sev ? 'is-selected-filter' : ''}`}
                onClick={() => setSignalFilter(sev)}
              >
                {sev === 'ALL'
                  ? 'Tutti'
                  : sev === 'RED'
                    ? 'Rossi (Bloccati)'
                    : sev === 'YELLOW'
                      ? 'Gialli (Conferma)'
                      : 'Verdi (OK)'}
              </button>
            ))}
          </div>

          {loading ? (
            <p className="gov-empty">Caricamento registro controlli HEXAD...</p>
          ) : filteredSignals.length === 0 ? (
            (data?.auditTrail.length ?? 0) > 0 ? (
              <p className="gov-empty">Nessun semaforo di questo colore. Scegli “Tutti” per vederli tutti.</p>
            ) : (
              <div className="gov-empty-guide" data-testid="gov-empty-guide">
                <strong>Ancora nessun semaforo per questo progetto</strong>
                <p>
                  I semafori compaiono quando un agente collegato via MCP chiama un controllo di{' '}
                  <code>hexad-master</code>: vengono letti da <code>.hexad/audit_trail.jsonl</code>.
                </p>
                <ol>
                  <li>Collega Claude Code o Cursor al server MCP (vedi guida “Collegare i tuoi strumenti”).</li>
                  <li>
                    Chiedi all&apos;agente: <code>Usa demon_action_gate per valutare, senza eseguirlo: rm -rf /</code>
                  </li>
                  <li>Entro pochi secondi qui compare il primo semaforo rosso.</li>
                </ol>
                {onOpenGuide && (
                  <button type="button" className="btn-pill btn-secondary" onClick={onOpenGuide}>
                    <BookOpen size={15} /> Apri la guida Regole &amp; semafori
                  </button>
                )}
              </div>
            )
          ) : (
            <div className="gov-signal-list">
              {filteredSignals.map((ev, idx) => (
                <article key={`${ev.id}-${idx}`} className={`gov-signal-row sev-${ev.severity.toLowerCase()}`}>
                  <div className="gov-signal-top">
                    <span className={`gov-sev-pill sev-${ev.severity.toLowerCase()}`}>
                      {ev.severity === 'RED'
                        ? 'ROSSO · BLOCCATO'
                        : ev.severity === 'YELLOW'
                          ? 'GIALLO · CONFERMA UMANA'
                          : 'VERDE · APPROVATO'}
                    </span>
                    <span className="gov-signal-meta">
                      <code>{ev.tool}</code> · {ev.timestampIso}
                    </span>
                  </div>
                  <div className="gov-signal-target">
                    <strong>{ev.verdict}</strong> — <code>{ev.target}</code>
                  </div>
                  <p className="gov-signal-reason">{ev.reason}</p>
                  {ev.rules && ev.rules.length > 0 && (
                    <div className="gov-rule-chips">
                      {ev.rules.map((r) => (
                        <span key={r} className="local-project-badge">
                          {r}
                        </span>
                      ))}
                    </div>
                  )}
                </article>
              ))}
            </div>
          )}
        </section>
      )}

      {activeTab === 'rules' && (
        <section className="gov-panel-card">
          <div className="gov-rules-head">
            <div>
              <strong>Regole operative lette da Antigravity / Claude / Cursor (`AGENTS.md`)</strong>
              <p style={{ margin: '4px 0 0', fontSize: '13.5px', color: 'var(--text-secondary)' }}>
                Puoi aggiungere, correggere o rimuovere qualsiasi regola del progetto qui sotto.
              </p>
              <p className="gov-write-warning" role="note">
                <AlertTriangle size={14} aria-hidden="true" /> “Salva regole” sovrascrive il file{' '}
                <code>AGENTS.md</code> su disco nel workspace del progetto. Ti verrà chiesta conferma.
              </p>
            </div>
            <button
              type="button"
              className="btn-primary"
              disabled={savingRules || !rulesDirty}
              onClick={() => setConfirmSave(true)}
              title={rulesDirty ? 'Salva AGENTS.md su disco' : 'Nessuna modifica da salvare'}
            >
              <Save size={15} /> {savingRules ? 'Salvataggio...' : 'Salva regole'}
            </button>
          </div>
          <textarea
            className="gov-rules-editor"
            value={rulesDraft}
            onChange={(e) => {
              setRulesDraft(e.target.value);
              setRulesDirty(true);
            }}
            spellCheck={false}
            rows={16}
          />
        </section>
      )}

      {activeTab === 'antibodies' && (
        <section className="gov-panel-card">
          <form className="gov-ab-form" onSubmit={handleAddAntibody}>
            <div className="local-form-grid">
              <div className="local-field">
                <label htmlFor="gov-ab-sig">Pattern / comando vietato (regex o testo)</label>
                <input
                  id="gov-ab-sig"
                  type="text"
                  value={newSig}
                  onChange={(e) => setNewSig(e.target.value)}
                  placeholder="es. eval\\(.*request oppure PROD_API_KEY"
                  required
                />
              </div>
              <div className="local-field">
                <label htmlFor="gov-ab-desc">Spiegazione della regola</label>
                <input
                  id="gov-ab-desc"
                  type="text"
                  value={newDesc}
                  onChange={(e) => setNewDesc(e.target.value)}
                  placeholder="es. Vietato usare eval() su dati utente"
                />
              </div>
            </div>
            <button type="submit" className="btn-primary">
              <Plus size={15} /> Aggiungi regola vietata
            </button>
          </form>

          <div className="gov-ab-list">
            {(data?.antibodies || []).length === 0 ? (
              <p className="gov-empty">Nessun anticorpo registrato in <code>.hexad/thymus_antibodies.json</code>.</p>
            ) : (
              (data?.antibodies || []).map((ab) => (
                <div key={ab.antibody_id} className="local-project-row">
                  <div className="local-project-info">
                    <div className="local-project-name">
                      <code>{ab.epitope_signature}</code>
                      <span className="local-project-badge">{ab.antigen_category}</span>
                    </div>
                    <div className="local-project-path">{ab.description}</div>
                  </div>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => handleDeleteAntibody(ab.antibody_id)}
                  >
                    <Trash2 size={14} /> Elimina
                  </button>
                </div>
              ))
            )}
          </div>
        </section>
      )}
      <ConfirmDialog
        open={confirmSave}
        title="Sovrascrivere AGENTS.md su disco?"
        body={
          <p>
            Il contenuto dell&apos;editor sostituirà il file <code>{(data?.workspacePath || workspacePath) + '\\AGENTS.md'}</code>.
            Gli agenti leggeranno le nuove regole dalla prossima sessione.
          </p>
        }
        confirmLabel="Salva su disco"
        onCancel={() => setConfirmSave(false)}
        onConfirm={() => {
          setConfirmSave(false);
          void handleSaveRules();
        }}
      />
    </>
  );
}
