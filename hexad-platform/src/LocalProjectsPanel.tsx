import { useEffect, useState } from 'react';
import { FolderPlus, Link2, CheckCircle2, AlertCircle, FolderOpen } from 'lucide-react';
import { useEscapeKey } from './useEscapeKey';

export interface LocalProvisionedProject {
  id: string;
  name: string;
  workspacePath: string;
  mode: 'create' | 'link';
  manifestPath: string;
  agentsMdPath: string;
  agentsMdCreated?: boolean;
  createdAtIso: string;
  existsOnDisk: boolean;
}

interface LocalProjectsPanelProps {
  bridgeUrl: string;
  onSelectWorkspace?: (workspacePath: string, projectName: string) => void;
}

export function LocalProjectsPanel({ bridgeUrl, onSelectWorkspace }: LocalProjectsPanelProps) {
  const [mode, setMode] = useState<'create' | 'link'>('create');
  const [projectName, setProjectName] = useState('');
  const [baseDir, setBaseDir] = useState('');
  const [existingPath, setExistingPath] = useState('');
  const [projects, setProjects] = useState<LocalProvisionedProject[]>([]);
  const [bridgeAvailable, setBridgeAvailable] = useState<boolean | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);

  // In-app Folder Picker Modal state (100% reliable inside Antigravity browser)
  const [pickerTarget, setPickerTarget] = useState<'base' | 'existing' | null>(null);
  const [pickerPath, setPickerPath] = useState('');
  const [pickerParent, setPickerParent] = useState<string | null>(null);
  const [pickerDirs, setPickerDirs] = useState<Array<{ name: string; path: string }>>([]);
  const [pickerShortcuts, setPickerShortcuts] = useState<Array<{ label: string; path: string }>>([]);
  const [pickerLoading, setPickerLoading] = useState(false);
  const [pickerError, setPickerError] = useState<string | null>(null);
  useEscapeKey(pickerTarget !== null, () => setPickerTarget(null));

  const loadPickerDirectory = async (dirPath: string) => {
    setPickerLoading(true);
    setPickerError(null);
    try {
      const q = dirPath ? `?path=${encodeURIComponent(dirPath)}` : '';
      const resp = await fetch(`${bridgeUrl}/api/projects/list-dirs${q}`);
      const data = await resp.json();
      if (!resp.ok || !data.ok) {
        setPickerError(data.error || 'Impossibile leggere la cartella.');
        return;
      }
      setPickerPath(data.currentPath || '');
      setPickerParent(data.parentPath || null);
      setPickerDirs(Array.isArray(data.directories) ? data.directories : []);
      setPickerShortcuts(Array.isArray(data.shortcuts) ? data.shortcuts : []);
    } catch {
      setPickerError('Ponte locale (5174) non raggiungibile.');
    } finally {
      setPickerLoading(false);
    }
  };

  const handleBrowseFolder = (target: 'base' | 'existing') => {
    setFeedback(null);
    setPickerTarget(target);
    const startDir = target === 'base' ? baseDir : existingPath || baseDir;
    loadPickerDirectory(startDir);
  };

  const handleConfirmPickedFolder = (selectedPath: string) => {
    if (pickerTarget === 'base') {
      setBaseDir(selectedPath);
    } else if (pickerTarget === 'existing') {
      setExistingPath(selectedPath);
      if (!projectName.trim()) {
        const parts = selectedPath.split(/[\\/]/).filter(Boolean);
        if (parts.length > 0) setProjectName(parts[parts.length - 1]);
      }
    }
    setPickerTarget(null);
  };

  const loadLocalProjects = async () => {
    try {
      const resp = await fetch(`${bridgeUrl}/api/projects/local`);
      if (!resp.ok) throw new Error('Bridge non disponibile');
      const data = await resp.json();
      setBridgeAvailable(true);
      if (data.defaultBaseDir && !baseDir) {
        setBaseDir(data.defaultBaseDir);
      }
      if (Array.isArray(data.projects)) {
        setProjects(data.projects);
      }
    } catch {
      setBridgeAvailable(false);
    }
  };

  useEffect(() => {
    loadLocalProjects();
  }, [bridgeUrl]);

  const handleProvision = async (e: React.FormEvent) => {
    e.preventDefault();
    setFeedback(null);
    setSubmitting(true);
    try {
      const resp = await fetch(`${bridgeUrl}/api/projects/provision`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          mode,
          name: projectName.trim(),
          baseDir: baseDir.trim(),
          existingPath: existingPath.trim(),
        }),
      });
      const data = await resp.json();
      if (!resp.ok || !data.ok) {
        setFeedback({ kind: 'err', text: data.error || 'Impossibile preparare la cartella del progetto.' });
        return;
      }
      setProjects(data.projects || []);
      const createdProj: LocalProvisionedProject = data.project;
      setFeedback({
        kind: 'ok',
        text:
          mode === 'create'
            ? `Cartella creata in ${createdProj.workspacePath} con .hexad/project_manifest.json e AGENTS.md pronti per Antigravity / Claude / Cursor.`
            : `Cartella collegata (${createdProj.workspacePath}). Manifest .hexad salvato${createdProj.agentsMdCreated ? ' e AGENTS.md creato.' : ' (AGENTS.md esistente preservato).'}`,
      });
      setProjectName('');
      if (mode === 'link') setExistingPath('');
    } catch {
      setFeedback({
        kind: 'err',
        text: 'Ponte locale HEXAD (porta 5174) non raggiungibile. Avvia la piattaforma con Avvia_HEXAD.bat.',
      });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className="local-projects-card" aria-label="Cartelle progetto sul tuo PC">
      <div className="local-projects-head">
        <div>
          <h2 className="section-heading" style={{ marginBottom: '4px' }}>
            Crea o collega un progetto reale sul tuo PC
          </h2>
          <p style={{ margin: 0, fontSize: '14px', color: 'var(--text-secondary)' }}>
            Prepara automaticamente <code>.hexad/project_manifest.json</code> e <code>AGENTS.md</code> per
            far riconoscere il progetto ad Antigravity, Claude Code o Cursor con regole HEXAD + arsenale BLOODER.
          </p>
        </div>

        <div className="local-mode-switch" role="tablist" aria-label="Modalità cartella progetto">
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'create'}
            className={`local-mode-btn ${mode === 'create' ? 'is-active' : ''}`}
            onClick={() => {
              setMode('create');
              setFeedback(null);
            }}
          >
            <FolderPlus size={15} />
            Crea nuova cartella
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'link'}
            className={`local-mode-btn ${mode === 'link' ? 'is-active' : ''}`}
            onClick={() => {
              setMode('link');
              setFeedback(null);
            }}
          >
            <Link2 size={15} />
            Collega cartella esistente
          </button>
        </div>
      </div>

      <form className="local-projects-form" onSubmit={handleProvision}>
        <div className="local-form-grid">
          <label className="local-field">
            <span>{mode === 'create' ? 'Nome del progetto' : 'Nome progetto (opzionale)'}</span>
            <input
              type="text"
              value={projectName}
              onChange={(e) => setProjectName(e.target.value)}
              placeholder={mode === 'create' ? 'es. Franco Bollino Joe' : 'es. BLOODER'}
              required={mode === 'create'}
            />
          </label>

          {mode === 'create' ? (
            <div className="local-field">
              <label htmlFor="hexad-base-dir-input">Cartella di destinazione sul PC</label>
              <div className="local-input-browse-row">
                <input
                  id="hexad-base-dir-input"
                  type="text"
                  value={baseDir}
                  onChange={(e) => setBaseDir(e.target.value)}
                  placeholder="C:\Users\<utente>\Desktop"
                  required
                />
                <button
                  type="button"
                  className="btn-secondary local-browse-btn"
                  disabled={bridgeAvailable === false}
                  onClick={() => handleBrowseFolder('base')}
                >
                  <FolderOpen size={15} />
                  Sfoglia...
                </button>
              </div>
            </div>
          ) : (
            <div className="local-field">
              <label htmlFor="hexad-existing-dir-input">Percorso della cartella esistente</label>
              <div className="local-input-browse-row">
                <input
                  id="hexad-existing-dir-input"
                  type="text"
                  value={existingPath}
                  onChange={(e) => setExistingPath(e.target.value)}
                  placeholder="C:\Users\<utente>\Desktop\MioProgetto"
                  required
                />
                <button
                  type="button"
                  className="btn-secondary local-browse-btn"
                  disabled={bridgeAvailable === false}
                  onClick={() => handleBrowseFolder('existing')}
                >
                  <FolderOpen size={15} />
                  Sfoglia...
                </button>
              </div>
            </div>
          )}
        </div>

        <div className="local-form-actions">
          <button
            type="submit"
            className="btn-primary"
            disabled={submitting || bridgeAvailable === false}
          >
            {submitting
              ? 'Preparazione in corso...'
              : mode === 'create'
                ? 'Crea cartella e inizializza HEXAD'
                : 'Collega cartella e inizializza HEXAD'}
          </button>
          {bridgeAvailable === false && (
            <span className="local-bridge-warn">
              Ponte locale (porta 5174) non attivo: avvia <code>Avvia_HEXAD.bat</code>.
            </span>
          )}
        </div>
      </form>

      {feedback && (
        <div className={`local-feedback ${feedback.kind === 'ok' ? 'is-ok' : 'is-err'}`} role="status">
          {feedback.kind === 'ok' ? <CheckCircle2 size={16} /> : <AlertCircle size={16} />}
          <span>{feedback.text}</span>
        </div>
      )}

      {projects.length > 0 && (
        <div className="local-projects-list">
          <div className="local-list-title">Progetti locali collegati a HEXAD ({projects.length})</div>
          {projects.map((proj) => (
            <div key={proj.id + proj.workspacePath} className="local-project-row">
              <div className="local-project-info">
                <div className="local-project-name">
                  <FolderOpen size={15} />
                  <strong>{proj.name}</strong>
                  <span className="local-project-badge">
                    {proj.mode === 'create' ? 'Creato da HEXAD' : 'Cartella collegata'}
                  </span>
                </div>
                <div className="local-project-path">{proj.workspacePath}</div>
              </div>
              {onSelectWorkspace && (
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => onSelectWorkspace(proj.workspacePath, proj.name)}
                >
                  Usa in Antigravity
                </button>
              )}
            </div>
          ))}
        </div>
      )}
      {pickerTarget && (
        <div className="hexad-folder-modal-backdrop" role="dialog" aria-modal="true" aria-label="Seleziona cartella sul PC">
          <div className="hexad-folder-modal">
            <div className="hexad-folder-modal-head">
              <div>
                <strong>
                  {pickerTarget === 'base'
                    ? 'Scegli dove creare il nuovo progetto'
                    : 'Scegli la cartella del progetto esistente'}
                </strong>
                <div className="hexad-folder-current-path">{pickerPath || 'Caricamento...'}</div>
              </div>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setPickerTarget(null)}
              >
                Chiudi
              </button>
            </div>

            <div className="hexad-folder-shortcuts">
              {pickerShortcuts.map((sc) => (
                <button
                  key={sc.path}
                  type="button"
                  className="hexad-folder-shortcut-btn"
                  onClick={() => loadPickerDirectory(sc.path)}
                >
                  {sc.label}
                </button>
              ))}
              {pickerParent && (
                <button
                  type="button"
                  className="hexad-folder-shortcut-btn"
                  onClick={() => loadPickerDirectory(pickerParent)}
                >
                  ↑ Cartella superiore
                </button>
              )}
            </div>

            {pickerError && <div className="local-feedback is-err">{pickerError}</div>}

            <div className="hexad-folder-list">
              {pickerLoading ? (
                <div className="hexad-folder-empty">Caricamento cartelle...</div>
              ) : pickerDirs.length === 0 ? (
                <div className="hexad-folder-empty">Nessuna sottocartella in questo percorso.</div>
              ) : (
                pickerDirs.map((d) => (
                  <div key={d.path} className="hexad-folder-item">
                    <button
                      type="button"
                      className="hexad-folder-open-btn"
                      onClick={() => loadPickerDirectory(d.path)}
                    >
                      <FolderOpen size={15} />
                      <span>{d.name}</span>
                    </button>
                    <button
                      type="button"
                      className="hexad-folder-pick-btn"
                      onClick={() => handleConfirmPickedFolder(d.path)}
                    >
                      Seleziona
                    </button>
                  </div>
                ))
              )}
            </div>

            <div className="hexad-folder-modal-foot">
              <button
                type="button"
                className="btn-primary"
                disabled={!pickerPath}
                onClick={() => handleConfirmPickedFolder(pickerPath)}
              >
                Usa cartella corrente
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
