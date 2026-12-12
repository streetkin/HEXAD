import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowRight,
  ArrowUp,
  BarChart3,
  BookOpen,
  Database,
  Calendar,
  Check,
  CheckCircle2,
  ChevronDown,
  FileText,
  FolderKanban,
  History,
  LayoutDashboard,
  Link2,
  Menu,
  MessageSquare,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Pause,
  PenLine,
  Play,
  RotateCcw,
  Send,
  ShieldCheck,
  Sparkles,
  Square,
  Sun,
  Terminal,
  Trash2,
  Users,
  X,
} from 'lucide-react';
import {
  AIInstrumentId,
  CollectionWindow,
  DemoDocument,
  EventOriginKind,
  NavSectionId,
  PersistedPlatformState,
  SessionHandover,
  TimelineEvent,
  TimelineEventType,
  WorkSession,
} from './types';
import {
  closeOpenSegments,
  computeActiveMs,
  computeActiveMsForProject,
  computePauseMs,
  computePauseMsForProject,
  formatDurationClock,
  formatDurationHuman,
  formatFullItalianDate,
  formatSessionRangeLabel,
  formatTimeOfDay,
  getSessionProjectIds,
  sessionTouchesProject,
} from './timeUtils';
import {
  AI_INSTRUMENTS,
  buildInitialPlatformState,
  composeDeterministicHandover,
  DEMO_DOCUMENTS,
  DEMO_PROJECTS,
  DEMO_TEAM_MEMBERS,
  INITIAL_TASKS,
  SIMULATED_AI_SCENARIOS,
} from './demoData';
import { LaunchIntro } from './LaunchIntro';
import { LocalProjectsPanel } from './LocalProjectsPanel';
import { GovernancePanel } from './GovernancePanel';
import { OverviewHome } from './OverviewHome';
import { GuidesView, type GuideId } from './GuidesView';
import { ConfirmDialog } from './ConfirmDialog';
import { useEscapeKey } from './useEscapeKey';

const STORAGE_KEY = 'hexad_platform_v1_state';
const THEME_STORAGE_KEY = 'hexad_theme';
const SIDEBAR_STORAGE_KEY = 'hexad_sidebar_collapsed';
/** Intervallo di polling del ponte locale; sospeso quando la scheda non è visibile. */
const BRIDGE_POLL_MS = 3000;
type ThemeMode = 'dark' | 'light';

/** Etichette leggibili per l'esito degli strumenti (il valore tecnico resta in `data-outcome` e nel titolo). */
const TOOL_OUTCOME_LABELS: Record<string, string> = {
  DONE: 'Completato',
  IN_PROGRESS: 'In corso',
  RUNNING_ASYNC: 'In esecuzione',
  ERROR: 'Errore',
  CANCELED: 'Annullato',
};

function loadThemePreference(): ThemeMode {
  try {
    return window.localStorage.getItem(THEME_STORAGE_KEY) === 'light' ? 'light' : 'dark';
  } catch {
    return 'dark';
  }
}
const EXCERPT_CHAR_LIMIT = 150;
const BRIDGE_BASE_URL = 'http://127.0.0.1:5174';
const DEFAULT_AGY_CONVERSATION_ID = 'a4ad0870-3599-419b-985b-fb6b586719b1';
const DEFAULT_AGY_WORKSPACE = 'c:\\Users\\<utente>\\Desktop\\HEXAD';

/**
 * Classifica la provenienza dell'evento senza MAI basarsi su numeri di step fissi (es. 951-958)
 * o sui nomi/ID delle sessioni:
 * 1. Usa la modalità di acquisizione esplicita (`ev.acquisitionMode`) registrata dal ponte;
 * 2. Per gli eventi già presenti privi di `acquisitionMode`, ricostruisce la provenienza
 *    dalle finestre di raccolta registrate (`windows`) cercando la corrispondenza su
 *    `conversationId` e `minStepIndex <= stepIndex <= maxStepIndex`;
 * 3. Se non è possibile determinarla dalle finestre registrate, restituisce `'undetermined_origin'`
 *    ("Provenienza non determinata"), senza mai trasformare importazioni storiche in eventi live.
 */
function classifyEventOrigin(
  ev: TimelineEvent,
  windows: CollectionWindow[] = [],
): EventOriginKind {
  if (ev.isSimulated || ev.source === 'simulated_demo') {
    return 'simulated_demo';
  }
  if (ev.source === 'antigravity_transcript') {
    if (ev.acquisitionMode === 'prospective_live') {
      return 'live_collection';
    }
    if (ev.acquisitionMode === 'historical_import') {
      return 'historical_import';
    }
    if (ev.acquisitionMode === 'undetermined') {
      return 'undetermined_origin';
    }
    // Ricostruzione dalle finestre registrate per gli eventi già presenti senza acquisitionMode
    if (ev.conversationId && typeof ev.stepIndex === 'number' && windows.length > 0) {
      for (const w of windows) {
        if (w.conversationId !== ev.conversationId) continue;
        const minIdx = typeof w.minStepIndex === 'number' ? w.minStepIndex : 0;
        const maxIdx = typeof w.maxStepIndex === 'number' ? w.maxStepIndex : null;
        if (ev.stepIndex >= minIdx && (maxIdx === null || ev.stepIndex <= maxIdx)) {
          if (w.mode === 'historical_import') {
            return 'historical_import';
          }
          if (w.mode === 'prospective_live') {
            return 'live_collection';
          }
        }
      }
    }
    return 'undetermined_origin';
  }
  return 'manual_or_system';
}

/**
 * Chiave primaria stabile di ordinamento (timestamp di origine dell'evento).
 * Usa `originTimestampMs` quando presente, altrimenti `timestampMs`.
 * Non usa mai `outcomeReceivedTimestampMs` o `receivedTimestampMs`, così l'aggiornamento
 * dell'esito non sposta mai la posizione dell'evento.
 */
function getEventOriginSortMs(ev: TimelineEvent): number {
  return typeof ev.originTimestampMs === 'number' ? ev.originTimestampMs : ev.timestampMs;
}

/**
 * Ordinamento cronologico inverso (più recenti in alto) basato sul timestamp di origine
 * e con criterio di spareggio deterministico e stabile (`stepIndex` decrescente, poi `id` lessicografico).
 */
function compareEventsNewestFirst(a: TimelineEvent, b: TimelineEvent): number {
  const timeA = getEventOriginSortMs(a);
  const timeB = getEventOriginSortMs(b);
  if (timeB !== timeA) {
    return timeB - timeA;
  }
  const stepA = typeof a.stepIndex === 'number' ? a.stepIndex : -1;
  const stepB = typeof b.stepIndex === 'number' ? b.stepIndex : -1;
  if (stepB !== stepA) {
    return stepB - stepA;
  }
  if (b.timestampMs !== a.timestampMs) {
    return b.timestampMs - a.timestampMs;
  }
  return a.id.localeCompare(b.id);
}

/**
 * Riassume l'azione dell'evento in modo compatto per la riga principale.
 */
function getCompactActionLabel(ev: TimelineEvent): string {
  if (ev.type === 'SESSION_STATE') {
    return ev.title || 'Stato sessione';
  }
  if (ev.type === 'NOTE') {
    return 'Nota operatore';
  }
  if (ev.type === 'DOCUMENT') {
    return `Documento · ${ev.title}`;
  }
  if (ev.source === 'antigravity_transcript') {
    if (ev.activityKind === 'TURN_START' || ev.type === 'PROMPT') {
      return 'Prompt inviato';
    }
    if (ev.activityKind === 'TURN_RESPONSE') {
      return 'Risposta agente';
    }
    if (ev.activityKind === 'ASYNC_TASK_COMPLETION') {
      return `Conclusione task asincrono${ev.asyncTaskId ? ` (${ev.asyncTaskId.split('/').pop()})` : ''}`;
    }
    if (ev.toolName) {
      const actionMap: Record<string, string> = {
        write_file: 'Scrittura file',
        edit_file: 'Modifica file',
        read_file: 'Lettura file',
        run_command: 'Esecuzione comando',
      };
      return actionMap[ev.toolName] || `Strumento ${ev.toolName}`;
    }
  }
  if (ev.type === 'PROMPT') {
    return 'Prompt inviato';
  }
  if (ev.type === 'RESPONSE') {
    return 'Risposta AI';
  }
  return ev.title;
}

function normalizeLoadedSession(s: WorkSession): WorkSession {
  return {
    ...s,
    segments: s.segments.map((seg) => ({
      ...seg,
      projectId: seg.projectId || s.projectId,
    })),
    draftHandover: s.draftHandover || {
      activitiesCompleted: '',
      resultsAchieved: '',
      openIssues: '',
      nextSteps: '',
    },
    hasDraftEdits: Boolean(s.hasDraftEdits),
    isClosingDraft: Boolean(s.isClosingDraft),
  };
}

function loadPersistedState(): PersistedPlatformState {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) {
      return buildInitialPlatformState(Date.now());
    }
    const parsed = JSON.parse(raw) as PersistedPlatformState;
    if (!parsed || parsed.version !== 1 || !Array.isArray(parsed.archivedSessions)) {
      return buildInitialPlatformState(Date.now());
    }
    return {
      ...parsed,
      activeSession: parsed.activeSession
        ? normalizeLoadedSession(parsed.activeSession)
        : null,
      archivedSessions: parsed.archivedSessions.map(normalizeLoadedSession),
    };
  } catch {
    return buildInitialPlatformState(Date.now());
  }
}

export default function App() {
  const [platformState, setPlatformState] = useState<PersistedPlatformState>(() =>
    loadPersistedState(),
  );
  const [activeNav, setActiveNav] = useState<NavSectionId>('overview');
  const [guideId, setGuideId] = useState<GuideId>('perimeter');

  // Sidebar collassabile su desktop (stato salvato) e drawer a scomparsa sotto i 900px
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(() => {
    try {
      return window.localStorage.getItem(SIDEBAR_STORAGE_KEY) === '1';
    } catch {
      return false;
    }
  });
  useEffect(() => {
    try {
      window.localStorage.setItem(SIDEBAR_STORAGE_KEY, sidebarCollapsed ? '1' : '0');
    } catch {
      /* preferenza non salvabile */
    }
  }, [sidebarCollapsed]);
  const [drawerOpen, setDrawerOpen] = useState<boolean>(false);
  useEscapeKey(drawerOpen, () => setDrawerOpen(false));
  useEffect(() => {
    const mq = window.matchMedia('(min-width: 900px)');
    const onChange = () => {
      if (mq.matches) setDrawerOpen(false);
    };
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);
  useEffect(() => {
    document.body.classList.toggle('no-scroll', drawerOpen);
    return () => document.body.classList.remove('no-scroll');
  }, [drawerOpen]);

  const navigate = (id: NavSectionId) => {
    setActiveNav(id);
    setDrawerOpen(false);
    window.scrollTo({ top: 0 });
  };
  const openGuide = (id: GuideId) => {
    setGuideId(id);
    navigate('guides');
  };

  // Azioni distruttive sui dati locali: sempre dopo conferma esplicita
  const [pendingDataAction, setPendingDataAction] = useState<'clean' | 'reset' | null>(null);

  // Tema dell'interfaccia (scuro predefinito); la scelta resta salvata su questo browser
  const [theme, setTheme] = useState<ThemeMode>(() => loadThemePreference());
  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch {
      /* preferenza non salvabile: il tema resta valido per la sessione corrente */
    }
  }, [theme]);
  const [nowMs, setNowMs] = useState<number>(() => Date.now());

  // Selection controls for starting a new session when idle
  const [draftProjectId, setDraftProjectId] = useState<string>(
    () => platformState.selectedProjectId || 'proj-business-call',
  );
  const [draftTaskId, setDraftTaskId] = useState<string>(
    () => platformState.selectedTaskId || 'task-bc-1',
  );

  // Compact project/activity selector open/close state in "La mia giornata"
  const [isEditingContext, setIsEditingContext] = useState<boolean>(false);

  // Filter for timeline in "La mia giornata"
  const [timelineFilter, setTimelineFilter] = useState<'ALL' | TimelineEventType>('ALL');

  // Provenance filter ("ALL_ACTIVE" hides simulations by default during live collection, or when live events exist and user hasn't forced them)
  const [provenanceFilter, setProvenanceFilter] = useState<
    'ALL' | 'LIVE' | 'HISTORICAL' | 'UNDETERMINED' | 'SIMULATED'
  >('ALL');
  const [showSimulationsInLive, setShowSimulationsInLive] = useState<boolean>(false);

  // Expanded long events & technical details in "Il filo del lavoro"
  const [expandedEventIds, setExpandedEventIds] = useState<Record<string, boolean>>({});
  const [expandedDetailIds, setExpandedDetailIds] = useState<Record<string, boolean>>({});

  // Scroll container & reading-position preservation when new events arrive at the top
  const streamScrollRef = useRef<HTMLDivElement | null>(null);
  const isReadingHistoryRef = useRef<boolean>(false);
  const prevScrollSnapshotRef = useRef<{
    scrollHeight: number;
    scrollTop: number;
    topEventId: string | null;
    knownIds: Set<string>;
  }>({
    scrollHeight: 0,
    scrollTop: 0,
    topEventId: null,
    knownIds: new Set(),
  });
  const [unreadNewEventsCount, setUnreadNewEventsCount] = useState<number>(0);

  // Note input
  const [noteInput, setNoteInput] = useState<string>('');

  // Selected AI instrument for simulation
  const [selectedInstrument, setSelectedInstrument] = useState<AIInstrumentId>('claude');

  // Modals: Local Document Preview & Read-Only Archived Session Viewer
  const [previewDoc, setPreviewDoc] = useState<DemoDocument | null>(null);
  const [inspectedSessionId, setInspectedSessionId] = useState<string | null>(null);

  // Filters for "Progetti" & "Sessioni"
  const [selectedProjectViewId, setSelectedProjectViewId] = useState<string>('proj-business-call');
  const [sessionProjectFilter, setSessionProjectFilter] = useState<string>('ALL');

  // --- Real Antigravity Bridge Connection & Binding State ---
  const [bridgeConnected, setBridgeConnected] = useState<boolean>(false);
  const [bridgeStoreReadable, setBridgeStoreReadable] = useState<boolean>(true);
  const [bridgeTranscriptExists, setBridgeTranscriptExists] = useState<boolean>(false);
  const [bridgeLastError, setBridgeLastError] = useState<string | null>(null);
  const [bridgeWindows, setBridgeWindows] = useState<CollectionWindow[]>([]);
  const browserStateExportedRef = useRef<boolean>(false);
  const [bridgeStats, setBridgeStats] = useState<{
    lastSeenStepIndex: number;
    ignoredOutOfWindowCount: number;
    ingestedEventsCount: number;
    sessionEventsCount: number;
    conversationEventsCount: number;
    totalStoredEventsCount: number;
  }>({
    lastSeenStepIndex: -1,
    ignoredOutOfWindowCount: 0,
    ingestedEventsCount: 0,
    sessionEventsCount: 0,
    conversationEventsCount: 0,
    totalStoredEventsCount: 0,
  });
  const [agyConversationInput, setAgyConversationInput] = useState<string>(
    () =>
      platformState.activeSession?.antigravityBinding?.conversationId ||
      DEFAULT_AGY_CONVERSATION_ID,
  );
  const [agyWorkspaceInput, setAgyWorkspaceInput] = useState<string>(
    () =>
      platformState.activeSession?.antigravityBinding?.workspacePath ||
      DEFAULT_AGY_WORKSPACE,
  );
  const [isEditingAgyBinding, setIsEditingAgyBinding] = useState<boolean>(false);

  // Live clock tick every 250ms (computed strictly from timestamps)
  useEffect(() => {
    const timer = window.setInterval(() => {
      setNowMs(Date.now());
    }, 250);
    return () => window.clearInterval(timer);
  }, []);

  // Persist to localStorage on every state change
  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(platformState));
    } catch {
      // Ignore storage quota errors in restricted frames
    }
  }, [platformState]);

  const activeSession = platformState.activeSession;
  // Un transcript assente, un archivio illeggibile o un ponte irraggiungibile non può MAI apparire come raccolta funzionante
  const isAgyCollectionActive = Boolean(
    activeSession?.antigravityBinding?.collectionActive &&
      bridgeConnected &&
      bridgeStoreReadable &&
      bridgeTranscriptExists,
  );

  // Poll the local Antigravity Bridge (`http://127.0.0.1:5174`) for real connection status & events
  useEffect(() => {
    let cancelled = false;

    const pollBridge = async () => {
      try {
        const targetConv =
          agyConversationInput.trim() ||
          activeSession?.antigravityBinding?.conversationId ||
          DEFAULT_AGY_CONVERSATION_ID;
        const params = new URLSearchParams();
        if (activeSession?.id) params.set('sessionId', activeSession.id);
        if (targetConv) params.set('conversationId', targetConv);

        const statusRes = await window.fetch(
          `${BRIDGE_BASE_URL}/api/status?${params.toString()}`,
          {
            method: 'GET',
            cache: 'no-store',
          },
        );
        if (!statusRes.ok) {
          if (!cancelled) {
            setBridgeConnected(false);
            setBridgeTranscriptExists(false);
          }
          return;
        }
        const statusData = await statusRes.json();
        if (cancelled) return;

        const isReachable = Boolean(statusData.bridgeReachable ?? statusData.connected);
        const isStoreRead = statusData.storeReadable !== false;
        const isSourceAvail = Boolean(
          statusData.sourceAvailable ?? statusData.transcriptExists,
        );
        setBridgeConnected(isReachable);
        setBridgeStoreReadable(isStoreRead);
        setBridgeTranscriptExists(isSourceAvail);
        setBridgeLastError(
          statusData.storeError || statusData.binding?.lastError || statusData.error || null,
        );

        // Esporta una sola volta in sola lettura lo stato localStorage del browser reale dell'utente (non di test)
        if (isReachable && !browserStateExportedRef.current && !navigator.webdriver) {
          browserStateExportedRef.current = true;
          try {
            const rawLs = window.localStorage.getItem(STORAGE_KEY);
            if (rawLs) {
              window
                .fetch(`${BRIDGE_BASE_URL}/api/export-browser-state`, {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({
                    rawLocalStorage: rawLs,
                    userAgent: navigator.userAgent,
                    webdriver: Boolean(navigator.webdriver),
                  }),
                })
                .catch(() => {});
            }
          } catch {
            // Ignore export errors
          }
        }

        if (statusData.stats) {
          setBridgeStats({
            lastSeenStepIndex: statusData.stats.lastSeenStepIndex ?? -1,
            ignoredOutOfWindowCount: statusData.stats.ignoredOutOfWindowCount ?? 0,
            ingestedEventsCount: statusData.stats.ingestedEventsCount ?? 0,
            sessionEventsCount: statusData.stats.sessionEventsCount ?? 0,
            conversationEventsCount: statusData.stats.conversationEventsCount ?? 0,
            totalStoredEventsCount: statusData.stats.totalStoredEventsCount ?? 0,
          });
        }
        const statusWindows: CollectionWindow[] = Array.isArray(statusData.windows)
          ? statusData.windows
          : [];
        if (statusWindows.length > 0) {
          setBridgeWindows(statusWindows);
        }

        // Allinea lo stato di raccolta della sessione se il ponte segnala raccolta attiva/inattiva per questa sessione
        if (activeSession?.id && statusData.binding) {
          const b = statusData.binding;
          const serverSaysWorking = Boolean(
            isStoreRead &&
              b.active &&
              b.effectiveCollectionWorking &&
              b.sessionId === activeSession.id &&
              isSourceAvail,
          );
          const localSaysActive = Boolean(
            activeSession.antigravityBinding?.collectionActive,
          );
          if ((!isSourceAvail || !isStoreRead || !b.active) && localSaysActive) {
            setPlatformState((prev) => {
              if (!prev.activeSession) return prev;
              return {
                ...prev,
                activeSession: {
                  ...prev.activeSession,
                  antigravityBinding: prev.activeSession.antigravityBinding
                    ? {
                        ...prev.activeSession.antigravityBinding,
                        collectionActive: false,
                      }
                    : undefined,
                },
              };
            });
          } else if (serverSaysWorking && !localSaysActive) {
            setPlatformState((prev) => {
              if (!prev.activeSession || prev.activeSession.id !== activeSession.id)
                return prev;
              return {
                ...prev,
                activeSession: {
                  ...prev.activeSession,
                  antigravityBinding: {
                    conversationId: b.conversationId || targetConv,
                    workspacePath: b.workspacePath || DEFAULT_AGY_WORKSPACE,
                    collectionActive: true,
                    boundAtMs: b.collectionStartedAtMs || Date.now(),
                    minStepIndex: b.minStepIndex ?? null,
                  },
                },
              };
            });
          }
        }

        if (activeSession?.id) {
          const eventsRes = await window.fetch(
            `${BRIDGE_BASE_URL}/api/events?sessionId=${encodeURIComponent(activeSession.id)}`,
            {
              method: 'GET',
              cache: 'no-store',
            },
          );
          if (eventsRes.ok && !cancelled) {
            const eventsData = await eventsRes.json();
            const incomingEvents: TimelineEvent[] = Array.isArray(eventsData.events)
              ? eventsData.events
              : [];
            const activeWindows: CollectionWindow[] = Array.isArray(eventsData.windows)
              ? eventsData.windows
              : statusWindows;
            if (activeWindows.length > 0) {
              setBridgeWindows(activeWindows);
            }
            if (incomingEvents.length > 0 || activeWindows.length > 0) {
              setPlatformState((prev) => {
                const sess = prev.activeSession;
                if (!sess || sess.id !== activeSession.id) return prev;
                const existingById = new Map<string, number>();
                sess.events.forEach((ev, idx) => existingById.set(ev.id, idx));

                let changed = false;
                const nextEvents = [...sess.events];

                for (const inc of incomingEvents) {
                  const existingIdx = existingById.get(inc.id);
                  if (existingIdx === undefined) {
                    nextEvents.push(inc);
                    existingById.set(inc.id, nextEvents.length - 1);
                    changed = true;
                  } else {
                    const cur = nextEvents[existingIdx];
                    const resolvedAcqMode =
                      cur.acquisitionMode === 'historical_import' ||
                      cur.acquisitionMode === 'prospective_live'
                        ? cur.acquisitionMode
                        : inc.acquisitionMode;
                    if (
                      cur.content !== inc.content ||
                      cur.toolOutcome !== inc.toolOutcome ||
                      cur.correlationStatus !== inc.correlationStatus ||
                      cur.acquisitionMode !== resolvedAcqMode ||
                      (cur.affectedFiles?.length ?? 0) !== (inc.affectedFiles?.length ?? 0)
                    ) {
                      nextEvents[existingIdx] = {
                        ...cur,
                        ...inc,
                        acquisitionMode: resolvedAcqMode,
                        receivedTimestampMs:
                          cur.receivedTimestampMs ?? inc.receivedTimestampMs,
                      };
                      changed = true;
                    }
                  }
                }

                // Ricostruisci la provenienza per eventuali eventi Antigravity già presenti privi di acquisitionMode
                for (let i = 0; i < nextEvents.length; i++) {
                  const ev = nextEvents[i];
                  if (
                    ev.source === 'antigravity_transcript' &&
                    ev.acquisitionMode !== 'prospective_live' &&
                    ev.acquisitionMode !== 'historical_import'
                  ) {
                    const origin = classifyEventOrigin(ev, activeWindows);
                    const reconstructedMode =
                      origin === 'live_collection'
                        ? 'prospective_live'
                        : origin === 'historical_import'
                        ? 'historical_import'
                        : 'undetermined';
                    if (ev.acquisitionMode !== reconstructedMode) {
                      nextEvents[i] = {
                        ...ev,
                        acquisitionMode: reconstructedMode,
                      };
                      changed = true;
                    }
                  }
                }

                if (!changed) return prev;
                return {
                  ...prev,
                  activeSession: {
                    ...sess,
                    events: nextEvents,
                  },
                };
              });
            }
          }
        }
      } catch {
        if (!cancelled) {
          setBridgeConnected(false);
          setBridgeTranscriptExists(false);
        }
      }
    };

    pollBridge();
    const intervalId = window.setInterval(() => {
      if (!document.hidden) void pollBridge();
    }, BRIDGE_POLL_MS);
    const onVisible = () => {
      if (!document.hidden) void pollBridge();
    };
    document.addEventListener('visibilitychange', onVisible);
    return () => {
      cancelled = true;
      window.clearInterval(intervalId);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [activeSession?.id, agyConversationInput]);
  const isClosingSession = Boolean(activeSession?.isClosingDraft);
  const handoverDraft: SessionHandover = activeSession?.draftHandover ?? {
    activitiesCompleted: '',
    resultsAchieved: '',
    openIssues: '',
    nextSteps: '',
  };

  const allTasks = platformState.tasks.length > 0 ? platformState.tasks : INITIAL_TASKS;

  // Keep draft project/task aligned when project changes
  const availableTasksForDraftProject = useMemo(
    () => allTasks.filter((t) => t.projectId === draftProjectId),
    [allTasks, draftProjectId],
  );

  useEffect(() => {
    if (
      availableTasksForDraftProject.length > 0 &&
      !availableTasksForDraftProject.some((t) => t.id === draftTaskId)
    ) {
      setDraftTaskId(availableTasksForDraftProject[0].id);
    }
  }, [availableTasksForDraftProject, draftTaskId]);

  const activeSessionTasks = useMemo(() => {
    if (!activeSession) return [];
    return allTasks.filter((t) => t.projectId === activeSession.projectId);
  }, [activeSession, allTasks]);

  const currentProject = useMemo(() => {
    const pid = activeSession ? activeSession.projectId : draftProjectId;
    return DEMO_PROJECTS.find((p) => p.id === pid) ?? DEMO_PROJECTS[0];
  }, [activeSession, draftProjectId]);

  const currentTask = useMemo(() => {
    const tid = activeSession ? activeSession.currentTaskId : draftTaskId;
    return allTasks.find((t) => t.id === tid) ?? allTasks[0];
  }, [activeSession, draftTaskId, allTasks]);

  // Computed live durations from non-overlapping timestamp segments
  const activeMs = useMemo(
    () => (activeSession ? computeActiveMs(activeSession.segments, nowMs) : 0),
    [activeSession, nowMs],
  );

  const pauseMs = useMemo(
    () => (activeSession ? computePauseMs(activeSession.segments, nowMs) : 0),
    [activeSession, nowMs],
  );

  // Inspected read-only session lookup
  const inspectedSession = useMemo(() => {
    if (!inspectedSessionId) return null;
    if (activeSession && activeSession.id === inspectedSessionId) return activeSession;
    return (
      platformState.archivedSessions.find((s) => s.id === inspectedSessionId) ?? null
    );
  }, [inspectedSessionId, activeSession, platformState.archivedSessions]);

  // --- Workflow Actions ---

  // 1. Start new session (prevents double start if one is already open)
  const handleStartSession = () => {
    if (platformState.activeSession) return;
    const ts = Date.now();
    const proj = DEMO_PROJECTS.find((p) => p.id === draftProjectId) ?? DEMO_PROJECTS[0];
    const task =
      allTasks.find((t) => t.id === draftTaskId && t.projectId === proj.id) ??
      allTasks.find((t) => t.projectId === proj.id)!;

    const newSession: WorkSession = {
      id: `sess-${ts}`,
      title: `${proj.name} — ${task.title}`,
      projectId: proj.id,
      currentTaskId: task.id,
      ownerName: 'Raffaele Di Tullo',
      status: 'ACTIVE',
      declaredStartMs: ts,
      declaredEndMs: null,
      segments: [
        {
          id: `seg-start-${ts}`,
          kind: 'ACTIVE',
          projectId: proj.id,
          taskId: task.id,
          startMs: ts,
          endMs: null,
        },
      ],
      events: [
        {
          id: `evt-start-${ts}`,
          timestampMs: ts,
          type: 'SESSION_STATE',
          projectId: proj.id,
          taskId: task.id,
          title: 'Sessione avviata',
          content: `Avvio sessione su ${proj.name} — ${task.title}.`,
          isSimulated: false,
        },
      ],
      draftHandover: {
        activitiesCompleted: '',
        resultsAchieved: '',
        openIssues: '',
        nextSteps: '',
      },
      hasDraftEdits: false,
      isClosingDraft: false,
      finalHandover: null,
    };

    setIsEditingContext(false);
    setPlatformState((prev) => ({
      ...prev,
      selectedProjectId: proj.id,
      selectedTaskId: task.id,
      activeSession: newSession,
    }));
    setNowMs(ts);
  };

  // Helper to notify local Antigravity Bridge of binding/collection changes
  const syncBridgeBinding = async (payload: {
    active: boolean;
    sessionId: string | null;
    projectId: string | null;
    taskId: string | null;
    conversationId: string;
    workspacePath: string;
  }) => {
    try {
      const res = await window.fetch(`${BRIDGE_BASE_URL}/api/binding`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (res.ok) {
        const data = await res.json();
        setBridgeConnected(Boolean(data.bridgeReachable ?? data.connected));
        setBridgeTranscriptExists(Boolean(data.sourceAvailable ?? data.transcriptExists));
        setBridgeLastError(data.binding?.lastError || data.error || null);
        if (data.stats) {
          setBridgeStats((prev) => ({
            ...prev,
            lastSeenStepIndex: data.stats.lastSeenStepIndex ?? prev.lastSeenStepIndex,
            ignoredOutOfWindowCount:
              data.stats.ignoredOutOfWindowCount ?? prev.ignoredOutOfWindowCount,
            ingestedEventsCount: data.stats.ingestedEventsCount ?? prev.ingestedEventsCount,
            sessionEventsCount: data.stats.sessionEventsCount ?? prev.sessionEventsCount,
            conversationEventsCount:
              data.stats.conversationEventsCount ?? prev.conversationEventsCount,
            totalStoredEventsCount:
              data.stats.totalStoredEventsCount ?? prev.totalStoredEventsCount,
          }));
        }
        return data;
      }
    } catch {
      setBridgeConnected(false);
      setBridgeTranscriptExists(false);
    }
    return null;
  };

  // Toggle explicit Antigravity real collection ("Attiva raccolta" / "Interrompi raccolta")
  const handleToggleAntigravityCollection = async () => {
    if (!activeSession || !bridgeConnected) return;
    const nextActive = !Boolean(isAgyCollectionActive);
    const convId = agyConversationInput.trim() || DEFAULT_AGY_CONVERSATION_ID;
    const wsPath = agyWorkspaceInput.trim() || DEFAULT_AGY_WORKSPACE;
    const ts = Date.now();

    const bridgeResp = await syncBridgeBinding({
      active: nextActive,
      sessionId: activeSession.id,
      projectId: activeSession.projectId,
      taskId: activeSession.currentTaskId,
      conversationId: convId,
      workspacePath: wsPath,
    });

    const actuallyWorking = Boolean(
      nextActive &&
        bridgeResp?.effectiveCollectionWorking &&
        (bridgeResp?.sourceAvailable ?? bridgeResp?.transcriptExists),
    );
    const minStep = bridgeResp?.binding?.minStepIndex ?? null;

    if (nextActive && !actuallyWorking) {
      // Un transcript assente non deve mai risultare come raccolta attiva funzionante
      setPlatformState((prev) => {
        const sess = prev.activeSession;
        if (!sess) return prev;
        return {
          ...prev,
          activeSession: {
            ...sess,
            antigravityBinding: {
              conversationId: convId,
              workspacePath: wsPath,
              collectionActive: false,
              boundAtMs: ts,
              minStepIndex: null,
            },
          },
        };
      });
      return;
    }

    const stateEvent: TimelineEvent = {
      id: `evt-agy-bind-${ts}`,
      timestampMs: ts,
      type: 'SESSION_STATE',
      source: 'system_session',
      projectId: activeSession.projectId,
      taskId: activeSession.currentTaskId,
      title: actuallyWorking
        ? 'Raccolta Antigravity attivata'
        : 'Raccolta Antigravity interrotta',
      content: actuallyWorking
        ? `Collegata conversazione ${convId} (${wsPath}). Raccolta automatica attiva dallo step #${
            minStep ?? 'corrente'
          }.`
        : 'Raccolta automatica da Antigravity interrotta dall’utente.',
      isSimulated: false,
    };

    setIsEditingAgyBinding(false);
    setPlatformState((prev) => {
      const sess = prev.activeSession;
      if (!sess) return prev;
      return {
        ...prev,
        activeSession: {
          ...sess,
          antigravityBinding: {
            conversationId: convId,
            workspacePath: wsPath,
            collectionActive: actuallyWorking,
            boundAtMs: ts,
            minStepIndex: minStep,
          },
          events: [...sess.events, stateEvent],
        },
      };
    });
  };

  // 2a. Switch project or task during active session (preserving previous segments' projectId)
  const handleSwitchProjectInSession = (newProjectId: string) => {
    if (!activeSession) {
      setDraftProjectId(newProjectId);
      return;
    }
    if (activeSession.projectId === newProjectId) return;
    const ts = Date.now();
    const proj = DEMO_PROJECTS.find((p) => p.id === newProjectId);
    const firstTask = allTasks.find((t) => t.projectId === newProjectId);
    if (!proj || !firstTask) return;

    if (activeSession.antigravityBinding?.collectionActive) {
      void syncBridgeBinding({
        active: true,
        sessionId: activeSession.id,
        projectId: proj.id,
        taskId: firstTask.id,
        conversationId: activeSession.antigravityBinding.conversationId,
        workspacePath: activeSession.antigravityBinding.workspacePath,
      });
    }

    const switchEvent: TimelineEvent = {
      id: `evt-proj-${ts}`,
      timestampMs: ts,
      type: 'SESSION_STATE',
      projectId: proj.id,
      taskId: firstTask.id,
      title: `Cambio progetto: ${proj.name}`,
      content: `Passaggio a ${proj.name} — ${firstTask.title}.`,
      isSimulated: false,
    };

    setPlatformState((prev) => {
      const sess = prev.activeSession;
      if (!sess) return prev;
      const closedSegs = closeOpenSegments(sess.segments, ts);
      const nextKind = sess.status === 'PAUSED' ? 'PAUSE' : 'ACTIVE';
      return {
        ...prev,
        selectedProjectId: proj.id,
        selectedTaskId: firstTask.id,
        activeSession: {
          ...sess,
          projectId: proj.id,
          currentTaskId: firstTask.id,
          segments: [
            ...closedSegs,
            {
              id: `seg-proj-${ts}`,
              kind: nextKind,
              projectId: proj.id,
              taskId: firstTask.id,
              startMs: ts,
              endMs: null,
            },
          ],
          events: [...sess.events, switchEvent],
        },
      };
    });
  };

  const handleSwitchTask = (newTaskId: string) => {
    if (!activeSession) {
      setDraftTaskId(newTaskId);
      setIsEditingContext(false);
      return;
    }
    if (activeSession.currentTaskId === newTaskId) {
      setIsEditingContext(false);
      return;
    }
    const ts = Date.now();
    const taskObj = allTasks.find((t) => t.id === newTaskId);
    if (!taskObj) return;

    if (activeSession.antigravityBinding?.collectionActive) {
      void syncBridgeBinding({
        active: true,
        sessionId: activeSession.id,
        projectId: taskObj.projectId,
        taskId: taskObj.id,
        conversationId: activeSession.antigravityBinding.conversationId,
        workspacePath: activeSession.antigravityBinding.workspacePath,
      });
    }

    const switchEvent: TimelineEvent = {
      id: `evt-switch-${ts}`,
      timestampMs: ts,
      type: 'SESSION_STATE',
      projectId: taskObj.projectId,
      taskId: taskObj.id,
      title: 'Cambio attività',
      content: `Passaggio all’attività: ${taskObj.title}.`,
      isSimulated: false,
    };

    setIsEditingContext(false);
    setPlatformState((prev) => {
      const sess = prev.activeSession;
      if (!sess) return prev;
      const closedSegs = closeOpenSegments(sess.segments, ts);
      const nextKind = sess.status === 'PAUSED' ? 'PAUSE' : 'ACTIVE';
      return {
        ...prev,
        selectedTaskId: taskObj.id,
        activeSession: {
          ...sess,
          projectId: taskObj.projectId,
          currentTaskId: taskObj.id,
          segments: [
            ...closedSegs,
            {
              id: `seg-task-${ts}`,
              kind: nextKind,
              projectId: taskObj.projectId,
              taskId: taskObj.id,
              startMs: ts,
              endMs: null,
            },
          ],
          events: [...sess.events, switchEvent],
        },
      };
    });
  };

  // 2b. Add operator note
  const handleAddNote = (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    const trimmed = noteInput.trim();
    if (!trimmed || !activeSession) return;
    const ts = Date.now();

    const noteEvent: TimelineEvent = {
      id: `evt-note-${ts}`,
      timestampMs: ts,
      type: 'NOTE',
      projectId: activeSession.projectId,
      taskId: activeSession.currentTaskId,
      title: 'Nota',
      content: trimmed,
      isSimulated: false,
    };

    setNoteInput('');
    setPlatformState((prev) => {
      if (!prev.activeSession) return prev;
      return {
        ...prev,
        activeSession: {
          ...prev.activeSession,
          events: [...prev.activeSession.events, noteEvent],
        },
      };
    });
  };

  // 3. Pause / Resume without duplicate intervals
  const handleTogglePause = () => {
    if (!activeSession) return;
    const ts = Date.now();

    setPlatformState((prev) => {
      const sess = prev.activeSession;
      if (!sess) return prev;
      const closedSegs = closeOpenSegments(sess.segments, ts);

      if (sess.status === 'ACTIVE') {
        const pauseEvent: TimelineEvent = {
          id: `evt-pause-${ts}`,
          timestampMs: ts,
          type: 'SESSION_STATE',
          projectId: sess.projectId,
          taskId: sess.currentTaskId,
          title: 'Sessione in pausa',
          content: 'Sessione messa in pausa.',
          isSimulated: false,
        };
        return {
          ...prev,
          activeSession: {
            ...sess,
            status: 'PAUSED',
            segments: [
              ...closedSegs,
              {
                id: `seg-pause-${ts}`,
                kind: 'PAUSE',
                projectId: sess.projectId,
                taskId: sess.currentTaskId,
                startMs: ts,
                endMs: null,
              },
            ],
            events: [...sess.events, pauseEvent],
          },
        };
      } else if (sess.status === 'PAUSED') {
        const resumeEvent: TimelineEvent = {
          id: `evt-resume-${ts}`,
          timestampMs: ts,
          type: 'SESSION_STATE',
          projectId: sess.projectId,
          taskId: sess.currentTaskId,
          title: 'Sessione ripresa',
          content: 'Sessione ripresa.',
          isSimulated: false,
        };
        return {
          ...prev,
          activeSession: {
            ...sess,
            status: 'ACTIVE',
            segments: [
              ...closedSegs,
              {
                id: `seg-active-${ts}`,
                kind: 'ACTIVE',
                projectId: sess.projectId,
                taskId: sess.currentTaskId,
                startMs: ts,
                endMs: null,
              },
            ],
            events: [...sess.events, resumeEvent],
          },
        };
      }
      return prev;
    });
    setNowMs(ts);
  };

  // Simulate AI activity (explicitly demonstrative)
  const handleSimulateAiActivity = () => {
    if (!activeSession) return;
    const ts = Date.now();
    const matchingPresets = SIMULATED_AI_SCENARIOS.filter(
      (p) => p.projectId === activeSession.projectId && p.instrumentId === selectedInstrument,
    );
    const fallbackPresets = SIMULATED_AI_SCENARIOS.filter(
      (p) => p.instrumentId === selectedInstrument,
    );
    const pool =
      matchingPresets.length > 0
        ? matchingPresets
        : fallbackPresets.length > 0
        ? fallbackPresets
        : SIMULATED_AI_SCENARIOS;

    const index = platformState.simulationCounter % pool.length;
    const preset = pool[index];

    const promptEvent: TimelineEvent = {
      id: `evt-sim-prompt-${ts}`,
      timestampMs: ts,
      type: 'PROMPT',
      projectId: activeSession.projectId,
      taskId: activeSession.currentTaskId,
      title: preset.promptTitle,
      content: preset.promptContent,
      instrumentId: preset.instrumentId,
      documentId: preset.relatedDocId,
      isSimulated: true,
    };

    const responseEvent: TimelineEvent = {
      id: `evt-sim-resp-${ts + 1}`,
      timestampMs: ts + 800,
      type: 'RESPONSE',
      projectId: activeSession.projectId,
      taskId: activeSession.currentTaskId,
      title: preset.responseTitle,
      content: preset.responseContent,
      instrumentId: preset.instrumentId,
      documentId: preset.relatedDocId,
      isSimulated: true,
    };

    setShowSimulationsInLive(true);
    setPlatformState((prev) => {
      if (!prev.activeSession) return prev;
      return {
        ...prev,
        simulationCounter: prev.simulationCounter + 1,
        activeSession: {
          ...prev.activeSession,
          events: [...prev.activeSession.events, promptEvent, responseEvent],
        },
      };
    });
  };

  // 4. Open editable closing handover draft ("Termina sessione")
  // Preserves user draft edits if already modified; otherwise composes from recorded data.
  const handleOpenCloseDraft = () => {
    if (!activeSession) return;
    const ts = Date.now();
    setPlatformState((prev) => {
      const sess = prev.activeSession;
      if (!sess) return prev;
      const nextDraft = sess.hasDraftEdits
        ? sess.draftHandover
        : composeDeterministicHandover(sess, DEMO_PROJECTS, allTasks, ts);
      return {
        ...prev,
        activeSession: {
          ...sess,
          draftHandover: nextDraft,
          isClosingDraft: true,
        },
      };
    });
  };

  // Update a field in the persisted handover draft before confirmation
  const handleUpdateDraftField = (
    field: keyof Omit<SessionHandover, 'confirmedAtMs'>,
    value: string,
  ) => {
    setPlatformState((prev) => {
      const sess = prev.activeSession;
      if (!sess) return prev;
      return {
        ...prev,
        activeSession: {
          ...sess,
          hasDraftEdits: true,
          draftHandover: {
            ...sess.draftHandover,
            [field]: value,
          },
        },
      };
    });
  };

  // Close the handover editor without losing draft edits ("Continua sessione" / "Annulla")
  const handleDismissCloseDraft = () => {
    setPlatformState((prev) => {
      const sess = prev.activeSession;
      if (!sess) return prev;
      return {
        ...prev,
        activeSession: {
          ...sess,
          isClosingDraft: false,
        },
      };
    });
  };

  // 5. Confirm and archive session ("Conferma e chiudi")
  const handleConfirmAndCloseSession = () => {
    if (!activeSession) return;
    const ts = Date.now();
    if (activeSession.antigravityBinding?.collectionActive) {
      void syncBridgeBinding({
        active: false,
        sessionId: activeSession.id,
        projectId: activeSession.projectId,
        taskId: activeSession.currentTaskId,
        conversationId: activeSession.antigravityBinding.conversationId,
        workspacePath: activeSession.antigravityBinding.workspacePath,
      });
    }
    const finalizedSegments = closeOpenSegments(activeSession.segments, ts);
    const closeEvent: TimelineEvent = {
      id: `evt-close-${ts}`,
      timestampMs: ts,
      type: 'SESSION_STATE',
      projectId: activeSession.projectId,
      taskId: activeSession.currentTaskId,
      title: 'Sessione conclusa',
      content: 'Consegna di fine sessione confermata e archiviata.',
      isSimulated: false,
    };

    const finalHandover: SessionHandover = {
      ...activeSession.draftHandover,
      confirmedAtMs: ts,
    };

    const closedSession: WorkSession = {
      ...activeSession,
      status: 'ARCHIVED',
      declaredEndMs: ts,
      segments: finalizedSegments,
      events: [...activeSession.events, closeEvent],
      draftHandover: finalHandover,
      isClosingDraft: false,
      antigravityBinding: activeSession.antigravityBinding
        ? { ...activeSession.antigravityBinding, collectionActive: false }
        : undefined,
      finalHandover,
    };

    setPlatformState((prev) => ({
      ...prev,
      activeSession: null,
      archivedSessions: [closedSession, ...prev.archivedSessions],
    }));
    setInspectedSessionId(closedSession.id);
  };

  // Reset demo data helper
  const handleResetDemoState = () => {
    if (activeSession?.antigravityBinding?.collectionActive) {
      void syncBridgeBinding({
        active: false,
        sessionId: activeSession.id,
        projectId: activeSession.projectId,
        taskId: activeSession.currentTaskId,
        conversationId: activeSession.antigravityBinding.conversationId,
        workspacePath: activeSession.antigravityBinding.workspacePath,
      });
    }
    const fresh = buildInitialPlatformState(Date.now());
    setPlatformState(fresh);
    setIsEditingContext(false);
    setInspectedSessionId(null);
    setPreviewDoc(null);
  };

  // Clean everything (browser state + bridge store) to start a fresh real session from 00:00:00
  const handleCleanAllForRealStart = async () => {
    try {
      const res = await window.fetch(`${BRIDGE_BASE_URL}/api/clear`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
      });
      if (res.ok) {
        setBridgeWindows([]);
        setBridgeStats((prev) => ({
          ...prev,
          ingestedEventsCount: 0,
          sessionEventsCount: 0,
          conversationEventsCount: 0,
          totalStoredEventsCount: 0,
        }));
      }
    } catch {
      // Bridge might be offline; local state still gets cleaned
    }

    const cleanState: PersistedPlatformState = {
      version: 1,
      selectedProjectId: 'proj-business-call',
      selectedTaskId: 'task-bc-1',
      activeSession: null,
      archivedSessions: [],
      tasks: INITIAL_TASKS,
      simulationCounter: 0,
    };
    setPlatformState(cleanState);
    setDraftProjectId('proj-business-call');
    setDraftTaskId('task-bc-1');
    setIsEditingContext(false);
    setInspectedSessionId(null);
    setPreviewDoc(null);
    setNoteInput('');
  };

  // Raw events for current session (or most recent archived session when idle)
  const rawSessionEvents = useMemo(() => {
    return activeSession
      ? activeSession.events
      : platformState.archivedSessions[0]?.events ?? [];
  }, [activeSession, platformState.archivedSessions]);

  // Provenance counts (never deleting any data)
  const provenanceCounts = useMemo(() => {
    let live = 0;
    let historical = 0;
    let undetermined = 0;
    let simulated = 0;
    let manual = 0;
    for (const ev of rawSessionEvents) {
      const kind = classifyEventOrigin(ev, bridgeWindows);
      if (kind === 'live_collection') live += 1;
      else if (kind === 'historical_import') historical += 1;
      else if (kind === 'undetermined_origin') undetermined += 1;
      else if (kind === 'simulated_demo') simulated += 1;
      else manual += 1;
    }
    return { live, historical, undetermined, simulated, manual };
  }, [rawSessionEvents, bridgeWindows]);

  // In live usage (collection active or real Antigravity events present), hide simulations by default unless explicitly consulted
  const isLiveUsageMode =
    isAgyCollectionActive ||
    provenanceCounts.live > 0 ||
    provenanceCounts.historical > 0 ||
    provenanceCounts.undetermined > 0;
  const areSimulationsCurrentlyHidden =
    provenanceFilter === 'ALL' && isLiveUsageMode && !showSimulationsInLive;

  // Chronological stream of events for "Il filo del lavoro" (newest at the top, stable by origin timestamp)
  const displayedEvents = useMemo(() => {
    const byType =
      timelineFilter === 'ALL'
        ? rawSessionEvents
        : rawSessionEvents.filter((ev) => ev.type === timelineFilter);

    const byProvenance = byType.filter((ev) => {
      const origin = classifyEventOrigin(ev, bridgeWindows);
      if (provenanceFilter === 'LIVE') {
        return origin === 'live_collection';
      }
      if (provenanceFilter === 'HISTORICAL') {
        return origin === 'historical_import';
      }
      if (provenanceFilter === 'UNDETERMINED') {
        return origin === 'undetermined_origin';
      }
      if (provenanceFilter === 'SIMULATED') {
        return origin === 'simulated_demo';
      }
      // provenanceFilter === 'ALL': hide simulated demo events by default in live usage unless toggled on
      if (isLiveUsageMode && !showSimulationsInLive && origin === 'simulated_demo') {
        return false;
      }
      return true;
    });

    return [...byProvenance].sort(compareEventsNewestFirst);
  }, [
    rawSessionEvents,
    bridgeWindows,
    timelineFilter,
    provenanceFilter,
    isLiveUsageMode,
    showSimulationsInLive,
  ]);

  // Preserve reading position when scrolled down and new events arrive at the top
  useLayoutEffect(() => {
    const el = streamScrollRef.current;
    const prev = prevScrollSnapshotRef.current;
    const currentTopId = displayedEvents[0]?.id ?? null;

    let newlyAddedCount = 0;
    if (prev.knownIds.size > 0) {
      for (const ev of displayedEvents) {
        if (!prev.knownIds.has(ev.id)) {
          newlyAddedCount += 1;
        }
      }
    }

    if (el && newlyAddedCount > 0 && isReadingHistoryRef.current && prev.scrollTop > 12) {
      const heightDelta = el.scrollHeight - prev.scrollHeight;
      if (heightDelta > 0) {
        el.scrollTop = prev.scrollTop + heightDelta;
      }
      setUnreadNewEventsCount((c) => c + newlyAddedCount);
    }

    const nextKnown = new Set<string>(prev.knownIds);
    for (const ev of displayedEvents) {
      nextKnown.add(ev.id);
    }
    prevScrollSnapshotRef.current = {
      scrollHeight: el ? el.scrollHeight : 0,
      scrollTop: el ? el.scrollTop : 0,
      topEventId: currentTopId,
      knownIds: nextKnown,
    };
  }, [displayedEvents]);

  const handleStreamScroll = (e: React.UIEvent<HTMLDivElement>) => {
    const el = e.currentTarget;
    const scrolledDown = el.scrollTop > 28;
    isReadingHistoryRef.current = scrolledDown;
    prevScrollSnapshotRef.current.scrollTop = el.scrollTop;
    prevScrollSnapshotRef.current.scrollHeight = el.scrollHeight;
    if (!scrolledDown && unreadNewEventsCount > 0) {
      setUnreadNewEventsCount(0);
    }
  };

  const handleJumpToTop = () => {
    const el = streamScrollRef.current;
    if (el) {
      el.scrollTo({ top: 0, behavior: 'smooth' });
      el.scrollTop = 0;
    }
    isReadingHistoryRef.current = false;
    setUnreadNewEventsCount(0);
  };

  const projectDocs = useMemo(
    () => DEMO_DOCUMENTS.filter((d) => d.projectId === currentProject.id),
    [currentProject.id],
  );

  const toggleExpandEvent = (id: string) => {
    setExpandedEventIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const toggleExpandDetails = (id: string) => {
    setExpandedDetailIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  // Helper to render project badges for a session (supporting multi-project sessions)
  const renderSessionProjectBadges = (sess: WorkSession) => {
    const pids = getSessionProjectIds(sess);
    return pids.map((pid) => {
      const p = DEMO_PROJECTS.find((item) => item.id === pid);
      if (!p) return null;
      const pAct = computeActiveMsForProject(
        sess.segments,
        pid,
        sess.declaredEndMs ?? nowMs,
        sess.projectId,
      );
      return (
        <span key={pid} className="tool-tag">
          {p.name}
          {pids.length > 1 && pAct > 0 ? ` (${formatDurationHuman(pAct)})` : ''}
        </span>
      );
    });
  };

  // --- Views Renderers ---

  /** Strumenti comuni in alto a destra: timer della sessione (fuori da "La mia giornata"), modalità demo, tema. */
  const isLiveData = isAgyCollectionActive || provenanceCounts.live > 0;
  useEscapeKey(Boolean(previewDoc), () => setPreviewDoc(null));
  useEscapeKey(Boolean(inspectedSession), () => setInspectedSessionId(null));

  const renderTopbarTools = () => (
    <div className="topbar-tools">
      {activeSession && activeNav !== 'my-day' && (
        <button
          type="button"
          className="session-pill"
          onClick={() => navigate('my-day')}
          title="Vai alla sessione in corso"
          data-testid="topbar-session-pill"
        >
          <span className={`state-dot ${activeSession.status === 'PAUSED' ? 'paused' : ''}`} />
          <span className="session-pill-clock">{formatDurationClock(activeMs)}</span>
          <span className="session-pill-project">{currentProject.name}</span>
        </button>
      )}
      <span
        className={`mode-badge ${isLiveData ? 'is-live' : 'is-demo'}`}
        title={
          isLiveData
            ? 'Dati reali: raccolta Antigravity attiva o eventi live presenti nella sessione'
            : 'Dati dimostrativi: nessuna raccolta live attiva'
        }
        data-testid="mode-badge"
      >
        <span className="mode-badge-dot" />
        {isLiveData ? 'LIVE' : 'DEMO'}
      </span>
      <button
        type="button"
        className="theme-toggle"
        onClick={() => setTheme((v) => (v === 'dark' ? 'light' : 'dark'))}
        aria-label={theme === 'dark' ? 'Passa al tema chiaro' : 'Passa al tema scuro'}
        title={theme === 'dark' ? 'Passa al tema chiaro' : 'Passa al tema scuro'}
        data-testid="btn-toggle-theme"
      >
        {theme === 'dark' ? <Sun size={18} /> : <Moon size={18} />}
      </button>
    </div>
  );

  const renderLaMiaGiornata = () => {
    return (
      <>
        {/* Top Greeting & Date */}
        <header className="topbar">
          <div className="greeting-block">
            <h1>Buongiorno, Raffaele</h1>
            <p className="greeting-date">{formatFullItalianDate(nowMs)}</p>
          </div>
          {renderTopbarTools()}
        </header>

        {/* Redesigned Light Session Strip */}
        <section
          aria-label="Stato della sessione"
          className={`session-strip ${activeSession ? 'is-live' : 'is-idle'}`}
        >
          <img
            src="/brand/hexad/hexad_symbol_color.svg"
            alt=""
            aria-hidden="true"
            className="hero-mark"
          />
          <div className="session-strip-main">
            <div className="session-live-left">
              {activeSession ? (
                <>
                  <span
                    className="session-state-indicator"
                    data-testid="session-status-badge"
                  >
                    <span
                      className={`state-dot ${
                        activeSession.status === 'PAUSED' ? 'paused' : ''
                      }`}
                    />
                    {activeSession.status === 'ACTIVE'
                      ? 'Sessione in corso'
                      : 'Sessione in pausa'}
                  </span>

                  <span
                    className="session-clock-primary"
                    data-testid="timer-active"
                  >
                    {formatDurationClock(activeMs)}
                  </span>

                  <span className="session-time-sub">
                    Dalle {formatTimeOfDay(activeSession.declaredStartMs)}
                    {' · '}
                    <span data-testid="timer-pause" title="Tempo in pausa">
                      {formatDurationClock(pauseMs)}
                    </span>{' '}
                    in pausa
                  </span>
                  <span className="session-clock-caption">Tempo attivo dichiarato</span>
                </>
              ) : (
                <>
                  <span
                    className="session-state-indicator"
                    data-testid="session-status-badge"
                  >
                    <span className="state-dot idle" />
                    Nessuna sessione attiva
                  </span>
                  <span className="session-time-sub">
                    Scegli progetto e attività per iniziare
                  </span>
                </>
              )}
            </div>

            <div className="session-actions-cluster">
              {!activeSession ? (
                <button
                  type="button"
                  className="btn-pill btn-primary"
                  onClick={handleStartSession}
                  data-testid="btn-start-session"
                >
                  <Play size={15} />
                  Inizia sessione
                </button>
              ) : (
                <>
                  <button
                    type="button"
                    className="btn-pill btn-secondary"
                    onClick={handleTogglePause}
                    data-testid="btn-toggle-pause"
                  >
                    {activeSession.status === 'ACTIVE' ? (
                      <>
                        <Pause size={15} />
                        Pausa
                      </>
                    ) : (
                      <>
                        <Play size={15} />
                        Riprendi
                      </>
                    )}
                  </button>
                  <button
                    type="button"
                    className="btn-pill btn-primary"
                    onClick={handleOpenCloseDraft}
                    data-testid="btn-end-session"
                  >
                    <Square size={14} />
                    Termina sessione
                  </button>
                </>
              )}
            </div>
          </div>

          {/* Compact Project & Activity Selection Bar (editable on click) */}
          <div className="session-context-bar">
            {!isEditingContext ? (
              <button
                type="button"
                className="context-trigger-btn"
                onClick={() => setIsEditingContext(true)}
                data-testid="btn-toggle-context-editor"
              >
                <span className="context-project-name">{currentProject.name}</span>
                <span className="context-sep">/</span>
                <span className="context-task-name">
                  Attività: {currentTask.title}
                </span>
                <span className="context-change-hint">Cambia</span>
                <ChevronDown size={14} color="var(--text-muted)" />
              </button>
            ) : (
              <div className="context-editor-inline">
                <div className="field-group">
                  <label className="field-label" htmlFor="select-project">
                    Progetto
                  </label>
                  <select
                    id="select-project"
                    className="select-pill"
                    value={activeSession ? activeSession.projectId : draftProjectId}
                    onChange={(e) => handleSwitchProjectInSession(e.target.value)}
                    data-testid="select-project"
                  >
                    {DEMO_PROJECTS.map((proj) => (
                      <option key={proj.id} value={proj.id}>
                        {proj.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="field-group">
                  <label className="field-label" htmlFor="select-task">
                    Attività
                  </label>
                  <select
                    id="select-task"
                    className="select-pill"
                    value={activeSession ? activeSession.currentTaskId : draftTaskId}
                    onChange={(e) => handleSwitchTask(e.target.value)}
                    data-testid="select-task"
                  >
                    {(activeSession
                      ? activeSessionTasks
                      : availableTasksForDraftProject
                    ).map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.title}
                      </option>
                    ))}
                  </select>
                </div>

                <button
                  type="button"
                  className="btn-pill btn-secondary"
                  style={{ alignSelf: 'end', padding: '9px 15px' }}
                  onClick={() => setIsEditingContext(false)}
                  data-testid="btn-close-context-editor"
                >
                  <Check size={14} />
                  Fatto
                </button>
              </div>
            )}
          </div>
        </section>

        {/* Step 4 & 5: Editable Closing Handover Draft (persisted before confirmation) */}
        {isClosingSession && activeSession && (
          <section
            className="handover-drawer"
            aria-label="Consegna di fine sessione"
            data-testid="handover-drawer"
          >
            <div className="handover-drawer-header">
              <div>
                <h2 style={{ margin: '0 0 4px', fontSize: '19px', fontWeight: 500 }}>
                  Consegna di fine sessione
                </h2>
                <p style={{ margin: 0, fontSize: '14px', color: 'var(--text-secondary)' }}>
                  Bozza ricavata dai dati registrati ({formatDurationHuman(activeMs)} attivi). Le
                  modifiche vengono salvate automaticamente in bozza prima della chiusura.
                </p>
              </div>
              <button
                type="button"
                className="btn-pill btn-ghost"
                onClick={handleDismissCloseDraft}
                data-testid="btn-cancel-close-draft"
              >
                <X size={15} />
                Annulla
              </button>
            </div>

            <div className="handover-grid">
              <div className="field-group">
                <label className="field-label" htmlFor="ho-activities">
                  Attività svolte
                </label>
                <textarea
                  id="ho-activities"
                  rows={4}
                  className="textarea-rounded"
                  placeholder="Indica le attività svolte durante la sessione..."
                  value={handoverDraft.activitiesCompleted}
                  onChange={(e) =>
                    handleUpdateDraftField('activitiesCompleted', e.target.value)
                  }
                />
              </div>

              <div className="field-group">
                <label className="field-label" htmlFor="ho-results">
                  Risultati
                </label>
                <textarea
                  id="ho-results"
                  rows={4}
                  className="textarea-rounded"
                  placeholder="Nessun risultato registrato automaticamente: aggiungi una sintesi dei risultati ottenuti..."
                  value={handoverDraft.resultsAchieved}
                  onChange={(e) =>
                    handleUpdateDraftField('resultsAchieved', e.target.value)
                  }
                />
              </div>

              <div className="field-group">
                <label className="field-label" htmlFor="ho-issues">
                  Problemi aperti
                </label>
                <textarea
                  id="ho-issues"
                  rows={3}
                  className="textarea-rounded"
                  placeholder="Annota eventuali problemi aperti, blocchi o verifiche in sospeso..."
                  value={handoverDraft.openIssues}
                  onChange={(e) =>
                    handleUpdateDraftField('openIssues', e.target.value)
                  }
                />
              </div>

              <div className="field-group">
                <label className="field-label" htmlFor="ho-next">
                  Prossimi passi
                </label>
                <textarea
                  id="ho-next"
                  rows={3}
                  className="textarea-rounded"
                  placeholder="Indica i prossimi passi operativi per te o per il team..."
                  value={handoverDraft.nextSteps}
                  onChange={(e) =>
                    handleUpdateDraftField('nextSteps', e.target.value)
                  }
                />
              </div>
            </div>

            <div
              style={{
                display: 'flex',
                justifyContent: 'flex-end',
                alignItems: 'center',
                gap: '10px',
              }}
            >
              <button
                type="button"
                className="btn-pill btn-secondary"
                onClick={handleDismissCloseDraft}
                data-testid="btn-continue-session-from-draft"
              >
                Continua sessione
              </button>
              <button
                type="button"
                className="btn-pill btn-primary"
                onClick={handleConfirmAndCloseSession}
                data-testid="btn-confirm-close-session"
              >
                <CheckCircle2 size={15} />
                Conferma e chiudi
              </button>
            </div>
          </section>
        )}

        {/* Main Workspace Two-Column Layout */}
        <div className="day-layout">
          {/* Left Column: Conversational Flow ("Il filo del lavoro") + Bottom Composer */}
          <section className="day-stream-column" aria-label="Il filo del lavoro">
            <div className="section-heading-row" style={{ marginBottom: '10px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
                <h2 className="section-heading">Il filo del lavoro</h2>
                <span className="stream-order-caption" data-testid="timeline-order-caption">
                  Più recenti in alto
                </span>
              </div>

              <div className="filter-tabs-minimal" role="group" aria-label="Filtra flusso per tipo">
                {(
                  [
                    { key: 'ALL', label: 'Tutti' },
                    { key: 'PROMPT', label: 'Prompt' },
                    { key: 'RESPONSE', label: 'Risposte' },
                    { key: 'NOTE', label: 'Note' },
                    { key: 'DOCUMENT', label: 'Documenti' },
                  ] as const
                ).map((f) => (
                  <button
                    key={f.key}
                    type="button"
                    className={`filter-tab ${timelineFilter === f.key ? 'active' : ''}`}
                    onClick={() => setTimelineFilter(f.key)}
                    data-testid={`filter-type-${f.key}`}
                  >
                    {f.label}
                  </button>
                ))}
              </div>
            </div>

            {/* Provenance Filter Row: Raccolta live, Importazioni storiche, Simulazioni */}
            <div
              className="provenance-filter-bar"
              role="group"
              aria-label="Filtra per provenienza"
              data-testid="provenance-filter-bar"
            >
              <div className="filter-tabs-minimal">
                <button
                  type="button"
                  className={`filter-tab ${provenanceFilter === 'ALL' ? 'active' : ''}`}
                  onClick={() => setProvenanceFilter('ALL')}
                  data-testid="filter-origin-ALL"
                >
                  Flusso operativo
                </button>
                <button
                  type="button"
                  className={`filter-tab ${provenanceFilter === 'LIVE' ? 'active' : ''}`}
                  onClick={() => setProvenanceFilter('LIVE')}
                  data-testid="filter-origin-LIVE"
                >
                  Raccolta live ({provenanceCounts.live})
                </button>
                <button
                  type="button"
                  className={`filter-tab ${provenanceFilter === 'HISTORICAL' ? 'active' : ''}`}
                  onClick={() => setProvenanceFilter('HISTORICAL')}
                  data-testid="filter-origin-HISTORICAL"
                >
                  Importazioni storiche ({provenanceCounts.historical})
                </button>
                {(provenanceCounts.undetermined > 0 || provenanceFilter === 'UNDETERMINED') && (
                  <button
                    type="button"
                    className={`filter-tab ${provenanceFilter === 'UNDETERMINED' ? 'active' : ''}`}
                    onClick={() => setProvenanceFilter('UNDETERMINED')}
                    data-testid="filter-origin-UNDETERMINED"
                  >
                    Provenienza non determinata ({provenanceCounts.undetermined})
                  </button>
                )}
                <button
                  type="button"
                  className={`filter-tab ${provenanceFilter === 'SIMULATED' ? 'active' : ''}`}
                  onClick={() => setProvenanceFilter('SIMULATED')}
                  data-testid="filter-origin-SIMULATED"
                >
                  Simulazioni ({provenanceCounts.simulated})
                </button>
              </div>

              {provenanceFilter === 'ALL' && isLiveUsageMode && provenanceCounts.simulated > 0 && (
                <button
                  type="button"
                  className="stream-expand-btn"
                  style={{ fontSize: '12.5px' }}
                  onClick={() => setShowSimulationsInLive((v) => !v)}
                  data-testid="btn-toggle-simulations-in-live"
                >
                  {showSimulationsInLive
                    ? `Nascondi simulazioni (${provenanceCounts.simulated})`
                    : `Mostra simulazioni (${provenanceCounts.simulated} nascoste)`}
                </button>
              )}
            </div>

            {/* Conversational Composer above the stream ("Aggiungi una nota") */}
            <form className="stream-composer" onSubmit={handleAddNote}>
              <input
                id="note-input"
                type="text"
                aria-label="Aggiungi una nota"
                className="stream-composer-input"
                placeholder={
                  activeSession
                    ? 'Aggiungi una nota...'
                    : 'Avvia una sessione per aggiungere una nota...'
                }
                value={noteInput}
                onChange={(e) => setNoteInput(e.target.value)}
                disabled={!activeSession}
                data-testid="input-session-note"
              />
              <button
                type="submit"
                className="btn-pill btn-primary"
                style={{ padding: '7px 16px', fontSize: '13.5px' }}
                disabled={!activeSession || !noteInput.trim()}
                data-testid="btn-add-note"
              >
                <Send size={14} />
                Aggiungi una nota
              </button>
            </form>

            {/* Floating "N nuovi eventi" pill when reading history */}
            {unreadNewEventsCount > 0 && (
              <div className="new-events-banner-row">
                <button
                  type="button"
                  className="btn-pill btn-primary new-events-pill"
                  onClick={handleJumpToTop}
                  data-testid="btn-new-events-jump-top"
                >
                  <ArrowUp size={14} />
                  {unreadNewEventsCount === 1
                    ? '1 nuovo evento · Torna in cima'
                    : `${unreadNewEventsCount} nuovi eventi · Torna in cima`}
                </button>
              </div>
            )}

            {/* Dedicated Scrollable Stream Area on Desktop (natural scroll on Mobile) */}
            <div
              ref={streamScrollRef}
              onScroll={handleStreamScroll}
              className="work-stream work-stream-scrollable"
              data-testid="timeline-stream"
            >
              {displayedEvents.length === 0 && (
                <div className="stream-empty-state" data-testid="timeline-empty-state">
                  Nessun evento corrisponde ai filtri selezionati.
                  {areSimulationsCurrentlyHidden && provenanceCounts.simulated > 0 && (
                    <button
                      type="button"
                      className="stream-expand-btn"
                      style={{ marginLeft: '8px' }}
                      onClick={() => setShowSimulationsInLive(true)}
                    >
                      Consulta {provenanceCounts.simulated} simulazioni
                    </button>
                  )}
                </div>
              )}

              {displayedEvents.map((ev) => {
                const linkedDoc = ev.documentId
                  ? DEMO_DOCUMENTS.find((d) => d.id === ev.documentId)
                  : undefined;
                const inst = ev.instrumentId ? AI_INSTRUMENTS[ev.instrumentId] : undefined;
                const isSystem = ev.type === 'SESSION_STATE';
                const originKind = classifyEventOrigin(ev, bridgeWindows);
                const isRealAgy =
                  originKind === 'live_collection' ||
                  originKind === 'historical_import' ||
                  originKind === 'undetermined_origin';
                const isLong = ev.content.length > EXCERPT_CHAR_LIMIT;
                const isExpanded = Boolean(expandedEventIds[ev.id]);
                const isDetailsOpen = Boolean(expandedDetailIds[ev.id]);
                const bodyText =
                  isLong && !isExpanded
                    ? `${ev.content.slice(0, EXCERPT_CHAR_LIMIT).trimEnd()}…`
                    : ev.content;

                let actorLabel = 'Marco';
                if (ev.type === 'PROMPT' && inst) {
                  actorLabel = `Marco → ${inst.name}`;
                } else if (ev.type === 'RESPONSE' && inst) {
                  actorLabel = ev.toolName
                    ? `${inst.name} · ${ev.toolName}`
                    : inst.name;
                } else if (ev.type === 'DOCUMENT') {
                  actorLabel = 'Documento';
                } else if (isSystem) {
                  actorLabel = 'Sessione';
                }

                const actionLabel = getCompactActionLabel(ev);
                const displayTimeMs = getEventOriginSortMs(ev);
                const fileList = Array.isArray(ev.affectedFiles) ? ev.affectedFiles : [];

                return (
                  <article
                    key={ev.id}
                    className={`stream-item ${isSystem ? 'is-system' : ''} ${
                      isRealAgy ? 'is-real-agy' : ''
                    }`}
                    data-testid={`timeline-item-${ev.type}`}
                    data-event-id={ev.id}
                    data-event-origin={originKind}
                    data-event-source={
                      ev.source || (ev.isSimulated ? 'simulated_demo' : 'operator_manual')
                    }
                  >
                    <span className="stream-time" data-testid="event-origin-time">
                      {formatTimeOfDay(displayTimeMs)}
                    </span>

                    <span
                      className={`stream-icon ${isRealAgy ? 'is-real' : ''}`}
                      aria-hidden="true"
                    >
                      {ev.type === 'NOTE' ? (
                        <PenLine size={17} />
                      ) : ev.type === 'DOCUMENT' ? (
                        <FileText size={17} />
                      ) : isSystem ? (
                        <History size={17} />
                      ) : ev.toolName ? (
                        <Terminal size={17} />
                      ) : (
                        <MessageSquare size={17} />
                      )}
                    </span>

                    <div className="stream-content-col">
                      <div className="stream-header-line">
                        <span
                          className={`stream-actor ${
                            ev.type === 'RESPONSE' ? 'actor-ai' : ''
                          }`}
                        >
                          {actorLabel}
                        </span>

                        <span className="stream-action-label" data-testid="event-action-label">
                          · {actionLabel}
                        </span>

                        {/* Provenance badge: Live, Importazione storica, Simulazione */}
                        {originKind === 'live_collection' && (
                          <span
                            className="stream-real-tag"
                            data-testid="tag-real-antigravity"
                          >
                            Raccolta live
                          </span>
                        )}
                        {originKind === 'historical_import' && (
                          <span
                            className="stream-historical-tag"
                            data-testid="tag-historical-import"
                          >
                            Importazione storica
                          </span>
                        )}
                        {originKind === 'undetermined_origin' && (
                          <span
                            className="stream-undetermined-tag"
                            data-testid="tag-undetermined-origin"
                          >
                            Provenienza non determinata
                          </span>
                        )}
                        {originKind === 'simulated_demo' && (
                          <span
                            className="stream-subtle-tag"
                            data-testid="tag-simulated-demo"
                          >
                            Simulazione
                          </span>
                        )}

                        {/* Compact file basenames inline */}
                        {fileList.length > 0 && (
                          <span
                            className="stream-files-inline"
                            data-testid="event-affected-files"
                          >
                            {fileList.map((fp) => {
                              const parts = fp.split(/[\\/]/);
                              const base = parts[parts.length - 1] || fp;
                              return (
                                <span
                                  key={fp}
                                  className="stream-file-chip"
                                  title={fp}
                                  data-testid="chip-affected-file"
                                >
                                  <FileText size={11} />
                                  <span>{base}</span>
                                </span>
                              );
                            })}
                          </span>
                        )}

                        {/* Outcome status pill */}
                        {ev.toolOutcome && (
                          <span
                            className={`stream-outcome-tag ${
                              ev.toolOutcome === 'ERROR' || ev.toolOutcome === 'CANCELED'
                                ? 'is-error'
                                : ev.toolOutcome !== 'DONE'
                                ? 'is-warning'
                                : ''
                            }`}
                            data-testid="tag-tool-outcome"
                            data-outcome={ev.toolOutcome}
                            title={ev.toolOutcome}
                          >
                            {TOOL_OUTCOME_LABELS[ev.toolOutcome] ?? ev.toolOutcome}
                          </span>
                        )}
                      </div>

                      <p className="stream-body">{bodyText}</p>

                      <div className="stream-actions-bar">
                        {isLong && (
                          <button
                            type="button"
                            className="stream-expand-btn"
                            onClick={() => toggleExpandEvent(ev.id)}
                            data-testid={`btn-expand-text-${ev.id}`}
                          >
                            {isExpanded ? 'Riduci testo' : 'Testo integrale'}
                          </button>
                        )}

                        <button
                          type="button"
                          className="stream-expand-btn stream-details-btn"
                          onClick={() => toggleExpandDetails(ev.id)}
                          data-testid={`btn-toggle-details-${ev.id}`}
                        >
                          {isDetailsOpen ? 'Chiudi dettagli' : 'Dettagli'}
                        </button>

                        {linkedDoc && (
                          <button
                            type="button"
                            className="stream-attachment-chip"
                            onClick={() => setPreviewDoc(linkedDoc)}
                          >
                            <FileText size={13} />
                            <span>{linkedDoc.title}</span>
                          </button>
                        )}
                      </div>

                      {/* Collapsible Technical Details ("Dettagli"): full paths, ID, correlation, timing diagnostics */}
                      {isDetailsOpen && (
                        <div
                          className="stream-details-drawer"
                          data-testid={`event-details-${ev.id}`}
                        >
                          <div>
                            <strong>ID evento:</strong> <code>{ev.id}</code>
                          </div>
                          <div>
                            <strong>Provenienza:</strong>{' '}
                            {originKind === 'live_collection'
                              ? 'Raccolta live prospettica (transcript.jsonl)'
                              : originKind === 'historical_import'
                              ? 'Importazione storica su finestra chiusa (transcript.jsonl)'
                              : originKind === 'undetermined_origin'
                              ? 'Provenienza non determinata'
                              : originKind === 'simulated_demo'
                              ? 'Simulazione dimostrativa locale'
                              : 'Operatore / Sessione'}
                            {ev.acquisitionMode ? ` [${ev.acquisitionMode}]` : ''}
                            {typeof ev.stepIndex === 'number' ? ` · step #${ev.stepIndex}` : ''}
                          </div>
                          {ev.correlationStatus && (
                            <div>
                              <strong>Correlazione:</strong> <code>{ev.correlationStatus}</code>
                              {ev.asyncTaskId ? ` (task: ${ev.asyncTaskId})` : ''}
                            </div>
                          )}
                          {fileList.length > 0 && (
                            <div>
                              <strong>Percorsi completi:</strong>{' '}
                              {fileList.map((fp) => (
                                <code key={fp} style={{ display: 'block', marginTop: '2px' }}>
                                  {fp}
                                </code>
                              ))}
                            </div>
                          )}
                          <div data-testid="meta-event-timestamps">
                            <strong>Diagnostica temporale:</strong> Inizio origine:{' '}
                            {formatTimeOfDay(displayTimeMs, true)}
                            {typeof ev.sourceAvailableTimestampMs === 'number' && (
                              <>
                                {' · '}Disponibilità fonte:{' '}
                                {formatTimeOfDay(ev.sourceAvailableTimestampMs, true)}
                              </>
                            )}
                            {typeof ev.receivedTimestampMs === 'number' && (
                              <>
                                {' · '}1ª ricezione ponte:{' '}
                                {formatTimeOfDay(ev.receivedTimestampMs, true)}
                              </>
                            )}
                            {typeof ev.outcomeReceivedTimestampMs === 'number' && (
                              <>
                                {' · '}Esito ricevuto:{' '}
                                {formatTimeOfDay(ev.outcomeReceivedTimestampMs, true)}
                              </>
                            )}
                            {typeof ev.ingestionLagMs === 'number' && (
                              <> · Ritardo fonte→ponte: {ev.ingestionLagMs} ms</>
                            )}
                          </div>
                        </div>
                      )}
                    </div>
                  </article>
                );
              })}
            </div>

          </section>

          {/* Right Column: Compact AI Tools, Real Antigravity Bridge & Essential Document List */}
          <aside className="day-aside" aria-label="Collegamenti e documenti">
            {/* Collegamento Antigravity: riepilogo compatto, i dettagli sono nella pagina Collegamenti */}
            <button
              type="button"
              className="conn-link-card"
              onClick={() => navigate('connections')}
              data-testid="btn-open-connections"
            >
              <span className={`conn-link-icon ${isAgyCollectionActive ? 'is-live' : ''}`}>
                <Link2 size={18} />
              </span>
              <span className="conn-link-text">
                <span className="conn-link-title">
                  {!bridgeConnected
                    ? 'Ponte locale non raggiungibile'
                    : !bridgeTranscriptExists
                    ? 'Antigravity · fonte assente'
                    : isAgyCollectionActive
                    ? 'Antigravity · raccolta attiva'
                    : 'Antigravity · pronto, non attivo'}
                </span>
                <span className="conn-link-sub">
                  Eventi live in sessione:{' '}
                  <strong data-testid="agy-session-events-count">{provenanceCounts.live}</strong>
                  {provenanceCounts.historical > 0 && (
                    <span data-testid="agy-session-historical-summary">
                      {' '}
                      · Storici:{' '}
                      <strong data-testid="agy-session-historical-count">
                        {provenanceCounts.historical}
                      </strong>
                    </span>
                  )}
                </span>
              </span>
              <ArrowRight size={16} className="conn-link-arrow" />
            </button>

            {/* Essential Documents List */}
            <section className="aside-group">
              <h3 className="aside-group-title">Documenti</h3>
              <div className="compact-list">
                {projectDocs.map((doc) => (
                  <button
                    key={doc.id}
                    type="button"
                    className="compact-row"
                    onClick={() => setPreviewDoc(doc)}
                    data-testid={`btn-doc-preview-${doc.id}`}
                  >
                    <span
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: '8px',
                        minWidth: 0,
                      }}
                    >
                      <FileText
                        size={14}
                        color="var(--text-muted)"
                        style={{ flexShrink: 0 }}
                      />
                      <span
                        style={{
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          whiteSpace: 'nowrap',
                        }}
                      >
                        {doc.title}
                      </span>
                    </span>
                    <span className="compact-status">Apri</span>
                  </button>
                ))}
              </div>
            </section>

            {/* Essential Link to Closed Handovers */}
            {platformState.archivedSessions.length > 0 && (
              <section className="aside-group">
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                  }}
                >
                  <h3 className="aside-group-title">Consegne recenti</h3>
                  <button
                    type="button"
                    className="stream-expand-btn"
                    style={{ textDecoration: 'none', fontSize: '13px' }}
                    onClick={() => navigate('sessions')}
                  >
                    Tutte
                  </button>
                </div>
                <div className="compact-list">
                  {platformState.archivedSessions.slice(0, 2).map((sess) => (
                    <button
                      key={sess.id}
                      type="button"
                      className="compact-row"
                      onClick={() => setInspectedSessionId(sess.id)}
                      data-testid={`btn-reopen-session-${sess.id}`}
                    >
                      <span
                        style={{
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          whiteSpace: 'nowrap',
                        }}
                      >
                        {sess.title}
                      </span>
                      <span className="compact-status">Visualizza</span>
                    </button>
                  ))}
                </div>
              </section>
            )}
          </aside>
        </div>
      </>
    );
  };

  const renderProgetti = () => {
    const selectedProj =
      DEMO_PROJECTS.find((p) => p.id === selectedProjectViewId) ?? DEMO_PROJECTS[0];
    const tasks = allTasks.filter((t) => t.projectId === selectedProj.id);
    const docs = DEMO_DOCUMENTS.filter((d) => d.projectId === selectedProj.id);
    const allSessions: WorkSession[] = [
      ...(activeSession ? [activeSession] : []),
      ...platformState.archivedSessions,
    ];
    const sessions = allSessions.filter((s) =>
      sessionTouchesProject(s, selectedProj.id),
    );

    return (
      <>
        <header className="topbar">
          <div className="greeting-block">
            <h1>Progetti</h1>
            <p className="greeting-date">
              Attività, documenti di riferimento e sessioni collegate
            </p>
          </div>
          {renderTopbarTools()}
        </header>

        <LocalProjectsPanel
          bridgeUrl={BRIDGE_BASE_URL}
          onSelectWorkspace={(workspacePath) => {
            setAgyWorkspaceInput(workspacePath);
            navigate('connections');
          }}
        />

        <div className="project-tabs-row">
          {DEMO_PROJECTS.map((proj) => {
            const isSelected = proj.id === selectedProj.id;
            return (
              <button
                key={proj.id}
                type="button"
                className={`project-select-card ${isSelected ? 'selected' : ''}`}
                onClick={() => setSelectedProjectViewId(proj.id)}
                data-testid={`project-card-${proj.id}`}
              >
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    marginBottom: '6px',
                  }}
                >
                  <span style={{ fontSize: '18px', fontWeight: 500, color: 'var(--warm-white)' }}>
                    {proj.name}
                  </span>
                  <span style={{ fontSize: '13px', color: 'var(--text-muted)' }}>
                    {proj.lead}
                  </span>
                </div>
                <p style={{ margin: 0, fontSize: '14px', color: 'var(--text-secondary)' }}>
                  {proj.description}
                </p>
              </button>
            );
          })}
        </div>

        <div className="day-layout">
          <section aria-label={`Attività di ${selectedProj.name}`}>
            <div className="section-heading-row">
              <h2 className="section-heading">Attività · {selectedProj.name}</h2>
            </div>
            <div className="light-list cards">
              {tasks.map((t) => (
                <div key={t.id} className="light-list-row">
                  <div className="light-list-main">
                    <h3 className="light-list-title">{t.title}</h3>
                    <p className="light-list-sub">{t.description}</p>
                  </div>
                  <span
                    className={`status-badge ${
                      t.status === 'IN_CORSO' ? 'active' : t.status === 'DA_AVVIARE' ? 'dashed' : ''
                    }`}
                  >
                    {t.status === 'IN_CORSO'
                      ? 'In corso'
                      : t.status === 'COMPLETATA'
                      ? 'Completata'
                      : 'Da avviare'}
                  </span>
                </div>
              ))}
            </div>

            <div className="section-heading-row" style={{ marginTop: '36px' }}>
              <h2 className="section-heading">Sessioni collegate ({sessions.length})</h2>
            </div>
            <div className="light-list cards" data-testid="project-linked-sessions">
              {sessions.map((s) => {
                const isLive = s.status !== 'ARCHIVED';
                const projAct = computeActiveMsForProject(
                  s.segments,
                  selectedProj.id,
                  s.declaredEndMs ?? nowMs,
                  s.projectId,
                );
                return (
                  <div key={s.id} className="light-list-row">
                    <div className="light-list-main">
                      <h3 className="light-list-title">{s.title}</h3>
                      <div className="light-list-meta">
                        <span>{formatSessionRangeLabel(s)}</span>
                        <span>·</span>
                        <span>
                          Tempo su {selectedProj.name}: {formatDurationHuman(projAct)}
                        </span>
                      </div>
                    </div>
                    {isLive ? (
                      <button
                        type="button"
                        className="btn-pill btn-primary"
                        onClick={() => navigate('my-day')}
                        data-testid={`btn-project-goto-${s.id}`}
                      >
                        Vai alla sessione
                        <ArrowRight size={14} />
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="btn-pill btn-secondary"
                        onClick={() => setInspectedSessionId(s.id)}
                        data-testid={`btn-project-view-${s.id}`}
                      >
                        Visualizza
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          </section>

          <aside className="day-aside">
            <section className="aside-group">
              <h3 className="aside-group-title">Documenti ({docs.length})</h3>
              <div className="compact-list">
                {docs.map((doc) => (
                  <button
                    key={doc.id}
                    type="button"
                    className="compact-row"
                    onClick={() => setPreviewDoc(doc)}
                  >
                    <span style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <FileText size={14} color="var(--text-muted)" />
                      <span>{doc.title}</span>
                    </span>
                    <span className="compact-status">Apri</span>
                  </button>
                ))}
              </div>
            </section>
          </aside>
        </div>
      </>
    );
  };

  const renderSessioni = () => {
    const allSessions: WorkSession[] = [
      ...(activeSession ? [activeSession] : []),
      ...platformState.archivedSessions,
    ];
    const filtered =
      sessionProjectFilter === 'ALL'
        ? allSessions
        : allSessions.filter((s) => sessionTouchesProject(s, sessionProjectFilter));

    return (
      <>
        <header className="topbar">
          <div className="greeting-block">
            <h1>Sessioni</h1>
            <p className="greeting-date">
              Sessione attiva e storico delle sessioni archiviate
            </p>
          </div>
          {renderTopbarTools()}
        </header>

        <div className="page-filter-row">
        <div className="filter-tabs-minimal" role="group" aria-label="Filtra per progetto">
          <button
            type="button"
            className={`filter-tab ${sessionProjectFilter === 'ALL' ? 'active' : ''}`}
            onClick={() => setSessionProjectFilter('ALL')}
            data-testid="filter-sessions-ALL"
          >
            Tutti
          </button>
          {DEMO_PROJECTS.map((p) => (
            <button
              key={p.id}
              type="button"
              className={`filter-tab ${sessionProjectFilter === p.id ? 'active' : ''}`}
              onClick={() => setSessionProjectFilter(p.id)}
              data-testid={`filter-sessions-${p.id}`}
            >
              {p.name}
            </button>
          ))}
        </div>
        </div>

        <div className="light-list cards" data-testid="sessions-list">
          {filtered.map((sess) => {
            const isLive = sess.status !== 'ARCHIVED';
            const act = computeActiveMs(sess.segments, sess.declaredEndMs ?? nowMs);
            const pau = computePauseMs(sess.segments, sess.declaredEndMs ?? nowMs);

            return (
              <article key={sess.id} className="light-list-row">
                <div className="light-list-main">
                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: '10px',
                      marginBottom: '4px',
                      flexWrap: 'wrap',
                    }}
                  >
                    <span className={`status-badge ${isLive ? 'active' : ''}`}>
                      {sess.status === 'ARCHIVED'
                        ? 'Archiviata'
                        : sess.status === 'PAUSED'
                        ? 'Sessione in pausa'
                        : 'Sessione in corso'}
                    </span>
                    {renderSessionProjectBadges(sess)}
                    <span style={{ fontSize: '13.5px', color: 'var(--text-secondary)' }}>
                      {formatSessionRangeLabel(sess)}
                    </span>
                  </div>

                  <h2 className="light-list-title" style={{ fontSize: '17px' }}>
                    {sess.title}
                  </h2>

                  {sess.finalHandover && sess.finalHandover.resultsAchieved && (
                    <p className="light-list-sub" style={{ whiteSpace: 'pre-line' }}>
                      {sess.finalHandover.resultsAchieved}
                    </p>
                  )}
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: '18px', flexWrap: 'wrap' }}>
                  <div style={{ textAlign: 'right' }}>
                    <div style={{ fontSize: '15px', fontWeight: 500 }}>
                      {formatDurationHuman(act)} attivi
                    </div>
                    <div style={{ fontSize: '13.5px', color: 'var(--text-secondary)' }}>
                      {formatDurationHuman(pau)} in pausa
                    </div>
                  </div>
                  {isLive ? (
                    <button
                      type="button"
                      className="btn-pill btn-primary"
                      onClick={() => navigate('my-day')}
                      data-testid={`btn-session-goto-${sess.id}`}
                    >
                      Vai alla sessione
                      <ArrowRight size={14} />
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="btn-pill btn-secondary"
                      onClick={() => setInspectedSessionId(sess.id)}
                      data-testid={`btn-history-reopen-${sess.id}`}
                    >
                      Visualizza
                    </button>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      </>
    );
  };

  const renderTeam = () => {
    // Dynamically align current user ("tm-1", Raffaele Di Tullo) with live session & archived sessions
    const latestUserArchived =
      platformState.archivedSessions.find(
        (s) => s.ownerName === 'Raffaele Di Tullo' || s.ownerName === 'Marco Valeri',
      ) ?? platformState.archivedSessions[0];

    return (
      <>
        <header className="topbar">
          <div className="greeting-block">
            <h1>Team</h1>
            <p className="greeting-date">
              Stato delle sessioni in corso e ultime consegne condivise
            </p>
          </div>
          {renderTopbarTools()}
        </header>

        <div className="team-grid" data-testid="team-list">
          {DEMO_TEAM_MEMBERS.map((member) => {
            const isMe = Boolean(member.isCurrentUser);

            // Live values for current user from the single source of truth
            const effectiveState: 'ACTIVE' | 'PAUSED' | 'OFFLINE' = isMe
              ? activeSession
                ? activeSession.status === 'PAUSED'
                  ? 'PAUSED'
                  : 'ACTIVE'
                : 'OFFLINE'
              : member.sessionState;

            const effectiveProjectName = isMe
              ? currentProject.name
              : DEMO_PROJECTS.find((p) => p.id === member.projectId)?.name ?? '';

            const effectiveTaskTitle = isMe ? currentTask.title : member.taskTitle;

            const effectiveTimeLabel = isMe
              ? activeSession
                ? `Dalle ${formatTimeOfDay(activeSession.declaredStartMs)} · ${formatDurationHuman(
                    activeMs,
                  )} attivi (${formatDurationHuman(pauseMs)} in pausa)`
                : 'Nessuna sessione attiva in questo momento'
              : `${member.declaredSinceLabel} · ${member.activeDurationLabel} attivi (${member.pauseDurationLabel} in pausa)`;

            const effectiveHandover =
              isMe && latestUserArchived?.finalHandover
                ? {
                    sessionTitle: latestUserArchived.title,
                    closedAtLabel: formatSessionRangeLabel(latestUserArchived),
                    resultsAchieved:
                      latestUserArchived.finalHandover.resultsAchieved ||
                      latestUserArchived.finalHandover.activitiesCompleted,
                    nextSteps: latestUserArchived.finalHandover.nextSteps,
                  }
                : member.lastHandoverSummary;

            const initials = member.name
              .split(' ')
              .slice(0, 2)
              .map((p) => p[0])
              .join('');

            return (
              <article
                key={member.id}
                className="team-card"
                data-testid={`team-member-${member.id}`}
              >
                <div style={{ display: 'flex', gap: '16px', flex: 1, minWidth: '260px' }}>
                  <div className={`user-avatar ring-${effectiveState.toLowerCase()}`}>
                    {initials}
                  </div>
                  <div className="light-list-main">
                    <div
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: '10px',
                        flexWrap: 'wrap',
                      }}
                    >
                      <h2 className="light-list-title">{member.name}</h2>
                      <span style={{ fontSize: '14px', color: 'var(--text-muted)' }}>
                        · {member.role}
                      </span>
                    </div>

                    <div
                      style={{
                        fontSize: '15px',
                        color: 'var(--warm-white)',
                        marginTop: '4px',
                      }}
                      data-testid={isMe ? 'team-me-activity' : undefined}
                    >
                      <strong>{effectiveProjectName}</strong> — {effectiveTaskTitle}
                    </div>

                    <div
                      style={{ fontSize: '13.5px', color: 'var(--text-secondary)' }}
                      data-testid={isMe ? 'team-me-time' : undefined}
                    >
                      {effectiveTimeLabel}
                    </div>

                    <details className="team-handover" open={isMe}>
                      <summary>
                        <span className="team-handover-label">
                          Ultima consegna ({effectiveHandover.closedAtLabel}):
                        </span>{' '}
                        {effectiveHandover.sessionTitle}
                      </summary>
                      {effectiveHandover.resultsAchieved && (
                        <div className="team-handover-body">
                          {effectiveHandover.resultsAchieved}
                        </div>
                      )}
                    </details>
                  </div>
                </div>

                <span
                  className={`status-badge ${
                    effectiveState === 'ACTIVE' ? 'active' : ''
                  }`}
                  data-testid={isMe ? 'team-me-status' : undefined}
                >
                  {effectiveState === 'ACTIVE' && 'Sessione in corso'}
                  {effectiveState === 'PAUSED' && 'Sessione in pausa'}
                  {effectiveState === 'OFFLINE' && 'Fuori sessione'}
                </span>
              </article>
            );
          })}
        </div>
      </>
    );
  };

  const renderReport = () => {
    const allSessions: WorkSession[] = [
      ...(activeSession ? [activeSession] : []),
      ...platformState.archivedSessions,
    ];

    // Scala comune delle barre: il progetto con più tempo dichiarato occupa tutta la larghezza
    const reportMaxMs = Math.max(
      1,
      ...DEMO_PROJECTS.map((proj) =>
        allSessions.reduce(
          (acc, s) =>
            acc +
            computeActiveMsForProject(s.segments, proj.id, s.declaredEndMs ?? nowMs, s.projectId) +
            computePauseMsForProject(s.segments, proj.id, s.declaredEndMs ?? nowMs, s.projectId),
          0,
        ),
      ),
    );

    return (
      <>
        <header className="topbar">
          <div className="greeting-block">
            <h1>Report</h1>
            <p className="greeting-date">
              Periodo: Oggi e ieri · Tempi attribuiti per intervallo e consegne registrate
            </p>
          </div>
          {renderTopbarTools()}
        </header>

        {/* Per-Project Time Attribution (summed strictly per segment.projectId) */}
        <div className="report-projects-grid">
          {DEMO_PROJECTS.map((proj) => {
            const pSessions = allSessions.filter((s) =>
              sessionTouchesProject(s, proj.id),
            );
            const totalActive = allSessions.reduce(
              (acc, s) =>
                acc +
                computeActiveMsForProject(
                  s.segments,
                  proj.id,
                  s.declaredEndMs ?? nowMs,
                  s.projectId,
                ),
              0,
            );
            const totalPause = allSessions.reduce(
              (acc, s) =>
                acc +
                computePauseMsForProject(
                  s.segments,
                  proj.id,
                  s.declaredEndMs ?? nowMs,
                  s.projectId,
                ),
              0,
            );
            const confirmedCount = pSessions.filter((s) => Boolean(s.finalHandover)).length;

            return (
              <section
                key={proj.id}
                className="report-project-card"
                data-testid={`report-card-${proj.id}`}
              >
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'baseline',
                    gap: '12px',
                  }}
                >
                  <h2 style={{ margin: 0, fontSize: '19px', fontWeight: 500 }}>
                    {proj.name}
                  </h2>
                  <span style={{ fontSize: '13.5px', color: 'var(--text-secondary)' }}>
                    {pSessions.length} sessioni
                  </span>
                </div>

                <div className="report-metrics-row">
                  <div className="report-metric-item">
                    <span className="report-metric-label">Tempo attivo</span>
                    <span
                      className="report-metric-val"
                      data-testid={`report-active-${proj.id}`}
                    >
                      {formatDurationHuman(totalActive)}
                    </span>
                  </div>
                  <div className="report-metric-item">
                    <span className="report-metric-label">Pause</span>
                    <span
                      className="report-metric-val"
                      style={{ color: 'var(--text-secondary)' }}
                      data-testid={`report-pause-${proj.id}`}
                    >
                      {formatDurationHuman(totalPause)}
                    </span>
                  </div>
                  <div className="report-metric-item">
                    <span className="report-metric-label">Consegne</span>
                    <span className="report-metric-val">{confirmedCount}</span>
                  </div>
                </div>

                <div
                  className="report-bar"
                  role="img"
                  aria-label={`${proj.name}: ${formatDurationHuman(totalActive)} attivi, ${formatDurationHuman(totalPause)} in pausa`}
                >
                  <span
                    className="report-bar-active"
                    style={{ width: `${(totalActive / reportMaxMs) * 100}%` }}
                  />
                  <span
                    className="report-bar-pause"
                    style={{ width: `${(totalPause / reportMaxMs) * 100}%` }}
                  />
                </div>
                <div className="report-bar-legend">
                  <span>
                    <i className="legend-swatch active" />
                    Attivo
                  </span>
                  <span>
                    <i className="legend-swatch pause" />
                    Pausa
                  </span>
                </div>
              </section>
            );
          })}
        </div>

        {/* Essential Sessions & Handovers List */}
        <section aria-label="Sessioni e consegne consultabili">
          <div className="section-heading-row">
            <h2 className="section-heading">Sessioni e consegne</h2>
          </div>

          <div className="light-list in-card" data-testid="report-sessions-list">
            {allSessions.map((sess) => {
              const isLive = sess.status !== 'ARCHIVED';
              const act = computeActiveMs(sess.segments, sess.declaredEndMs ?? nowMs);
              const pau = computePauseMs(sess.segments, sess.declaredEndMs ?? nowMs);

              return (
                <article key={sess.id} className="light-list-row">
                  <div className="light-list-main">
                    <div
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: '10px',
                        marginBottom: '4px',
                        flexWrap: 'wrap',
                      }}
                    >
                      {renderSessionProjectBadges(sess)}
                      <span style={{ fontSize: '13.5px', color: 'var(--text-secondary)' }}>
                        {formatSessionRangeLabel(sess)}
                      </span>
                      <span>·</span>
                      <span style={{ fontSize: '13.5px', color: 'var(--text-secondary)' }}>
                        {formatDurationHuman(act)} attivi · {formatDurationHuman(pau)} in pausa
                      </span>
                    </div>

                    <h3 className="light-list-title">{sess.title}</h3>

                    {sess.finalHandover && (
                      <div
                        style={{
                          marginTop: '6px',
                          fontSize: '14px',
                          color: 'var(--text-secondary)',
                          whiteSpace: 'pre-line',
                        }}
                      >
                        {sess.finalHandover.activitiesCompleted}
                      </div>
                    )}
                  </div>

                  {isLive ? (
                    <button
                      type="button"
                      className="btn-pill btn-primary"
                      onClick={() => navigate('my-day')}
                    >
                      Vai alla sessione
                      <ArrowRight size={14} />
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="btn-pill btn-secondary"
                      onClick={() => setInspectedSessionId(sess.id)}
                      data-testid={`btn-report-view-${sess.id}`}
                    >
                      Visualizza
                    </button>
                  )}
                </article>
              );
            })}
          </div>
        </section>
      </>
    );
  };

  const renderCollegamenti = () => {
    return (
      <>
        <header className="topbar">
          <div className="greeting-block">
            <h1>Collegamenti</h1>
            <p className="greeting-date">Strumenti AI e raccolta dati della sessione</p>
          </div>
          {renderTopbarTools()}
        </header>

        {/* Compact AI Tools */}
        <section className="tools-section">
          <h2 className="section-heading">Strumenti AI</h2>
          <div className="tools-grid" role="radiogroup" aria-label="Strumento AI">
            {(Object.keys(AI_INSTRUMENTS) as AIInstrumentId[]).map((instKey) => {
              const tool = AI_INSTRUMENTS[instKey];
              const isSel = selectedInstrument === tool.id;
              const statusLabel =
                tool.id === 'antigravity'
                  ? !bridgeConnected
                    ? 'Demo (ponte spento)'
                    : !bridgeTranscriptExists
                    ? 'Fonte assente'
                    : isAgyCollectionActive
                    ? 'Raccolta attiva'
                    : 'Fonte disponibile'
                  : 'Demo';
              return (
                <button
                  key={tool.id}
                  type="button"
                  className={`tool-card ${isSel ? 'selected' : ''}`}
                  role="radio"
                  aria-checked={isSel}
                  onClick={() => setSelectedInstrument(tool.id)}
                >
                  <span className="tool-card-head">
                    <span className="tool-card-name">{tool.name}</span>
                    <span className="status-badge dashed">{statusLabel}</span>
                  </span>
                  <span className="tool-card-role">{tool.roleLabel}</span>
                </button>
              );
            })}
          </div>

          <button
            type="button"
            className="btn-pill btn-secondary"
            style={{ alignSelf: 'flex-start' }}
            disabled={!activeSession}
            onClick={handleSimulateAiActivity}
            data-testid="btn-simulate-ai"
          >
            <Sparkles size={13} color="var(--imperial-red)" />
            Simula attività AI ({AI_INSTRUMENTS[selectedInstrument].name})
          </button>
        </section>

        {/* Gestione dati locali: azioni distruttive spostate fuori dalla testata */}
        <section className="data-mgmt-card" aria-labelledby="data-mgmt-title">
          <div className="data-mgmt-head">
            <span className="data-mgmt-icon">
              <Database size={18} />
            </span>
            <div>
              <h2 id="data-mgmt-title">Gestione dati locali</h2>
              <p>Azioni che modificano lo stato salvato in questo browser e nell'archivio del ponte. Chiedono sempre conferma.</p>
            </div>
          </div>
          <div className="data-mgmt-actions">
            <button
              type="button"
              className="btn-pill btn-secondary"
              onClick={() => setPendingDataAction('reset')}
              data-testid="btn-reset-demo"
            >
              <RotateCcw size={15} />
              Ripristina dati dimostrativi
            </button>
            <button
              type="button"
              className="btn-pill btn-danger-outline"
              onClick={() => setPendingDataAction('clean')}
              data-testid="btn-clean-all"
            >
              <Trash2 size={15} />
              Pulisci tutto per un test reale
            </button>
          </div>
        </section>

        {/* Real Antigravity Bridge Connection & Session Binding */}
        <section
          className="agy-bridge-card"
          aria-label="Collegamento Antigravity"
          data-testid="agy-bridge-panel"
        >
          <div className="agy-bridge-header">
            <div>
              <span className="eyebrow">Collegamento reale</span>
              <h2 className="agy-bridge-title">Collegamento Antigravity</h2>
            </div>
            <span
              className={`agy-conn-badge ${bridgeConnected ? 'connected' : 'disconnected'}`}
              data-testid="agy-bridge-connection-badge"
            >
              <span className="agy-conn-dot" />
              {bridgeConnected ? 'Ponte connesso' : 'Ponte disconnesso'}
            </span>
          </div>

          {/* Three distinct verifiable indicators: Ponte raggiungibile, Fonte disponibile, Raccolta attiva */}
          <div className="agy-tri-state-list" role="status" aria-label="Stato dettagliato collegamento">
            <div className="agy-tri-state-row" data-testid="status-bridge-reachable">
              <span>1. Ponte locale:</span>
              <strong>
                {bridgeConnected ? 'Ponte raggiungibile' : 'Ponte non raggiungibile'}
              </strong>
            </div>
            <div className="agy-tri-state-row" data-testid="status-source-available">
              <span>2. Fonte (transcript.jsonl):</span>
              <strong
                style={{
                  color:
                    bridgeConnected && !bridgeTranscriptExists
                      ? 'var(--imperial-red)'
                      : 'var(--warm-white)',
                }}
              >
                {!bridgeConnected
                  ? 'Non verificabile (ponte spento)'
                  : bridgeTranscriptExists
                  ? 'Fonte disponibile'
                  : 'Fonte assente (transcript non trovato)'}
              </strong>
            </div>
            <div className="agy-tri-state-row" data-testid="status-collection-active">
              <span>3. Stato raccolta:</span>
              <strong
                style={{
                  color:
                    bridgeConnected && !bridgeStoreReadable
                      ? 'var(--imperial-red)'
                      : 'var(--warm-white)',
                }}
              >
                {bridgeConnected && !bridgeStoreReadable
                  ? 'Archivio non leggibile (scritture bloccate)'
                  : isAgyCollectionActive
                  ? `Raccolta attiva (da step #${
                      activeSession?.antigravityBinding?.minStepIndex ?? 'corrente'
                    })`
                  : bridgeConnected && !bridgeTranscriptExists
                  ? 'Raccolta bloccata (fonte assente)'
                  : 'Raccolta inattiva'}
              </strong>
            </div>
          </div>

          {bridgeConnected && !bridgeStoreReadable && (
            <div
              className="agy-missing-banner"
              role="alert"
              data-testid="agy-store-unreadable-warning"
            >
              {bridgeLastError ||
                'Archivio non leggibile: il file di archivio esiste ma è corrotto. Le scritture sono bloccate per preservare il file.'}
            </div>
          )}

          {bridgeConnected && bridgeStoreReadable && !bridgeTranscriptExists && (
            <div
              className="agy-missing-banner"
              role="alert"
              data-testid="agy-source-missing-warning"
            >
              {bridgeLastError ||
                `Transcript assente per la conversazione selezionata: la raccolta non è funzionante.`}
            </div>
          )}

          {/* Readable Summary + Action Button */}
          <div className="agy-bridge-actions">
            <div className="agy-readable-summary">
              <span>
                Eventi live in sessione:{' '}
                <strong data-testid="agy-session-events-count">
                  {provenanceCounts.live}
                </strong>
                {provenanceCounts.historical > 0 && (
                  <span
                    style={{ marginLeft: '8px', color: 'var(--muted-text)' }}
                    data-testid="agy-session-historical-summary"
                  >
                    · Storici:{' '}
                    <strong data-testid="agy-session-historical-count">
                      {provenanceCounts.historical}
                    </strong>
                  </span>
                )}
              </span>
              <button
                type="button"
                className="stream-expand-btn"
                style={{ fontSize: '12.5px' }}
                onClick={() => setIsEditingAgyBinding((v) => !v)}
                data-testid="btn-toggle-agy-config"
              >
                {isEditingAgyBinding
                  ? 'Chiudi configurazione e diagnostica'
                  : 'Configurazione e diagnostica'}
              </button>
            </div>

            <button
              type="button"
              className={`btn-pill ${
                isAgyCollectionActive ? 'btn-secondary' : 'btn-primary'
              }`}
                            disabled={
                !activeSession ||
                !bridgeConnected ||
                !bridgeStoreReadable ||
                (!isAgyCollectionActive && !bridgeTranscriptExists)
              }
              onClick={handleToggleAntigravityCollection}
              data-testid="btn-toggle-agy-collection"
            >
              {isAgyCollectionActive ? (
                <>
                  <Square size={13} />
                  Interrompi raccolta
                </>
              ) : (
                <>
                  <Play size={13} />
                  Attiva raccolta nella sessione
                </>
              )}
            </button>
          </div>

          {/* Expandable Configuration & Diagnostics Drawer */}
          {isEditingAgyBinding && (
            <div className="agy-config-fields" data-testid="agy-diagnostics-drawer">
              <div className="field-group">
                <label className="field-label" htmlFor="agy-conv-id">
                  ID Conversazione di prova
                </label>
                <input
                  id="agy-conv-id"
                  type="text"
                  className="input-pill"
                  value={agyConversationInput}
                  onChange={(e) => setAgyConversationInput(e.target.value)}
                  data-testid="input-agy-conversation"
                />
              </div>
              <div className="field-group">
                <label className="field-label" htmlFor="agy-ws-path">
                  Workspace associato
                </label>
                <input
                  id="agy-ws-path"
                  type="text"
                  className="input-pill"
                  value={agyWorkspaceInput}
                  onChange={(e) => setAgyWorkspaceInput(e.target.value)}
                  data-testid="input-agy-workspace"
                />
              </div>

              <div className="agy-stats-line" data-testid="agy-bridge-stats">
                <span>
                  Ultimo step visto: <strong>{bridgeStats.lastSeenStepIndex}</strong>
                </span>
                <span>·</span>
                <span title="Step precedenti o fuori dalla finestra di raccolta attiva non attribuiti alla sessione">
                  Fuori sessione ignorati:{' '}
                  <strong data-testid="agy-ignored-events-count">
                    {bridgeStats.ignoredOutOfWindowCount}
                  </strong>
                </span>
                <span>·</span>
                <span title="Totale eventi conservati nell'archivio del ponte su tutte le conversazioni">
                  Archivio ponte:{' '}
                  <strong data-testid="agy-total-stored-count">
                    {bridgeStats.totalStoredEventsCount}
                  </strong>
                </span>
              </div>
            </div>
          )}
        </section>
      </>
    );
  };

  const navGroups: {
    label: string;
    items: { id: NavSectionId; label: string; icon: React.ReactNode; isLive?: boolean }[];
  }[] = [
    {
      label: 'Lavoro',
      items: [
        { id: 'overview', label: 'Panoramica', icon: <LayoutDashboard size={18} /> },
        {
          id: 'my-day',
          label: 'La mia giornata',
          icon: <Calendar size={18} />,
          isLive: Boolean(activeSession),
        },
        { id: 'projects', label: 'Progetti', icon: <FolderKanban size={18} /> },
        { id: 'sessions', label: 'Sessioni', icon: <History size={18} /> },
      ],
    },
    {
      label: 'Insieme',
      items: [
        { id: 'team', label: 'Team', icon: <Users size={18} /> },
        { id: 'reports', label: 'Report', icon: <BarChart3 size={18} /> },
      ],
    },
    {
      label: 'Sistema',
      items: [
        { id: 'governance', label: 'Regole & HEXAD', icon: <ShieldCheck size={18} /> },
        { id: 'connections', label: 'Collegamenti', icon: <Link2 size={18} /> },
        { id: 'guides', label: 'Guide', icon: <BookOpen size={18} /> },
      ],
    },
  ];

  return (
    <div
      className={`app-shell ${sidebarCollapsed ? 'is-collapsed' : ''} ${drawerOpen ? 'drawer-open' : ''}`}
      data-theme={theme}
    >
      <LaunchIntro bridgeUrl={BRIDGE_BASE_URL} />

      {/* Barra superiore mobile/tablet (< 900px): hamburger + marchio + modalità dati */}
      <div className="mobile-appbar">
        <button
          type="button"
          className="icon-btn appbar-menu"
          onClick={() => setDrawerOpen(true)}
          aria-label="Apri il menu"
          aria-expanded={drawerOpen}
          aria-controls="hexad-sidebar"
          data-testid="btn-open-drawer"
        >
          <Menu size={20} />
        </button>
        <img
          src={
            theme === 'dark'
              ? '/brand/hexad/hexad_horizontal_dark_bg.svg'
              : '/brand/hexad/hexad_horizontal_light_bg.svg'
          }
          alt="HEXAD"
          className="appbar-logo"
        />
        <span className={`mode-badge ${isLiveData ? 'is-live' : 'is-demo'}`}>
          <span className="mode-badge-dot" />
          {isLiveData ? 'LIVE' : 'DEMO'}
        </span>
      </div>

      <div
        className="drawer-overlay"
        onClick={() => setDrawerOpen(false)}
        aria-hidden="true"
        data-testid="drawer-overlay"
      />

      {/* Menu principale: colonna collassabile su desktop, drawer a scomparsa sotto i 900px */}
      <aside id="hexad-sidebar" className="sidebar" aria-label="Menu principale HEXAD">
        <div className="sidebar-top">
          <div className="brand-header">
            <img
              src={
                theme === 'dark'
                  ? '/brand/hexad/hexad_horizontal_dark_bg.svg'
                  : '/brand/hexad/hexad_horizontal_light_bg.svg'
              }
              alt="HEXAD"
              className="brand-logo brand-logo-full"
            />
            <img src="/brand/hexad/hexad_icon_small.svg" alt="HEXAD" className="brand-logo-mark" />
            <button
              type="button"
              className="icon-btn sidebar-collapse-btn"
              onClick={() => setSidebarCollapsed((v) => !v)}
              aria-label={sidebarCollapsed ? 'Espandi la barra laterale' : 'Comprimi la barra laterale'}
              title={sidebarCollapsed ? 'Espandi la barra laterale' : 'Comprimi la barra laterale'}
              data-testid="btn-collapse-sidebar"
            >
              {sidebarCollapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}
            </button>
            <button
              type="button"
              className="icon-btn drawer-close-btn"
              onClick={() => setDrawerOpen(false)}
              aria-label="Chiudi il menu"
              data-testid="btn-close-drawer"
            >
              <X size={18} />
            </button>
          </div>

          <nav className="nav-list" aria-label="Sezioni">
            {navGroups.map((group) => (
              <div key={group.label} className="nav-group">
                <span className="nav-group-label">{group.label}</span>
                {group.items.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className={`nav-item ${activeNav === item.id ? 'active' : ''}`}
                    onClick={() => navigate(item.id)}
                    aria-current={activeNav === item.id ? 'page' : undefined}
                    data-testid={`nav-${item.id}`}
                    title={sidebarCollapsed ? item.label : undefined}
                  >
                    <span className="nav-item-left">
                      {item.icon}
                      <span className="nav-item-label">{item.label}</span>
                    </span>
                    {item.isLive && <span className="nav-dot-live" title="Sessione attiva" />}
                  </button>
                ))}
              </div>
            ))}
          </nav>
        </div>

        <div className="sidebar-footer">
          <div className="user-profile-mini">
            <div
              className={`user-avatar ${
                activeSession
                  ? activeSession.status === 'PAUSED'
                    ? 'ring-paused'
                    : 'ring-active'
                  : 'ring-offline'
              }`}
            >
              RD
            </div>
            <div className="user-profile-text">
              <div className="user-profile-name">Raffaele Di Tullo</div>
              <div className="user-profile-role">Responsabile Proposta</div>
            </div>
          </div>
        </div>
      </aside>

      {/* Main Content View */}
      <main className="main-area">
        <div className="screen" key={activeNav}>
          {activeNav === 'overview' && (
            <OverviewHome
              bridgeConnected={bridgeConnected}
              bridgeTranscriptExists={bridgeTranscriptExists}
              collectionActive={isAgyCollectionActive}
              isLive={isLiveData}
              topbarTools={renderTopbarTools()}
              onNavigate={navigate}
              onOpenGuide={openGuide}
            />
          )}
          {activeNav === 'my-day' && renderLaMiaGiornata()}
          {activeNav === 'projects' && renderProgetti()}
          {activeNav === 'sessions' && renderSessioni()}
          {activeNav === 'team' && renderTeam()}
          {activeNav === 'reports' && renderReport()}
          {activeNav === 'governance' && (
            <GovernancePanel
              bridgeUrl={BRIDGE_BASE_URL}
              workspacePath={agyWorkspaceInput.trim() || DEFAULT_AGY_WORKSPACE}
              topbarTools={renderTopbarTools()}
              onOpenGuide={() => openGuide('rules')}
            />
          )}
          {activeNav === 'connections' && renderCollegamenti()}
          {activeNav === 'guides' && (
            <GuidesView
              guide={guideId}
              onGuideChange={setGuideId}
              onNavigate={navigate}
              topbarTools={renderTopbarTools()}
            />
          )}
        </div>
      </main>

      <ConfirmDialog
        open={pendingDataAction === 'reset'}
        title="Ripristinare i dati dimostrativi?"
        body={
          <p>
            Sessioni, eventi e attività salvati in questo browser tornano allo stato dimostrativo iniziale. Se la
            raccolta Antigravity è attiva, viene interrotta. L'operazione non si può annullare.
          </p>
        }
        confirmLabel="Ripristina"
        onCancel={() => setPendingDataAction(null)}
        onConfirm={() => {
          setPendingDataAction(null);
          handleResetDemoState();
        }}
      />
      <ConfirmDialog
        open={pendingDataAction === 'clean'}
        tone="danger"
        title="Pulire tutto per un test reale?"
        body={
          <p>
            Vengono cancellati le sessioni e gli eventi di questo browser <strong>e</strong> l'archivio eventi del
            ponte locale, così il prossimo test parte da 00:00:00. L'operazione non si può annullare.
          </p>
        }
        confirmLabel="Pulisci tutto"
        onCancel={() => setPendingDataAction(null)}
        onConfirm={() => {
          setPendingDataAction(null);
          void handleCleanAllForRealStart();
        }}
      />

      {/* Modal 1: Local Document Preview (technical filename & code kept in details) */}
      {previewDoc && (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-labelledby="doc-modal-title"
          data-testid="modal-doc-preview"
          onClick={() => setPreviewDoc(null)}
        >
          <div className="modal-panel" onClick={(e) => e.stopPropagation()}>
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'flex-start',
                gap: '16px',
                marginBottom: '16px',
              }}
            >
              <div>
                <div style={{ display: 'flex', gap: '8px', marginBottom: '6px', flexWrap: 'wrap' }}>
                  <span className="tool-tag">{previewDoc.filename}</span>
                  <span className="sim-tag">{previewDoc.updatedAtIso}</span>
                </div>
                <h2 id="doc-modal-title" style={{ margin: 0, fontSize: '21px', fontWeight: 500 }}>
                  {previewDoc.title}
                </h2>
                <p style={{ margin: '4px 0 0', fontSize: '14px', color: 'var(--text-secondary)' }}>
                  Autore: {previewDoc.author}
                </p>
              </div>
              <button
                type="button"
                className="btn-pill btn-secondary"
                onClick={() => setPreviewDoc(null)}
                data-testid="btn-close-doc-modal"
              >
                <X size={15} />
                Chiudi
              </button>
            </div>

            <div
              style={{
                background: 'var(--surface-2)',
                border: '1px solid var(--border-subtle)',
                borderRadius: 'var(--radius-md)',
                padding: '16px 18px',
                marginBottom: '16px',
              }}
            >
              <div
                style={{
                  fontSize: '13px',
                  color: 'var(--text-muted)',
                  marginBottom: '6px',
                }}
              >
                Sintesi del documento
              </div>
              <p style={{ margin: 0, fontSize: '15px' }}>{previewDoc.summary}</p>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              {previewDoc.sections.map((sec, idx) => (
                <div
                  key={idx}
                  style={{
                    background: 'var(--surface-2)',
                    borderLeft: '2px solid var(--imperial-red)',
                    borderRadius: 'var(--radius-sm)',
                    padding: '14px 16px',
                  }}
                >
                  <h3 style={{ margin: '0 0 6px', fontSize: '15.5px', fontWeight: 500 }}>
                    {sec.heading}
                  </h3>
                  <p
                    style={{
                      margin: 0,
                      fontSize: '14.5px',
                      color: 'var(--text-secondary)',
                      whiteSpace: 'pre-line',
                    }}
                  >
                    {sec.body}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Modal 2: Step 6 Read-Only Session & Handover Inspector */}
      {inspectedSession && (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-labelledby="session-modal-title"
          data-testid="modal-session-readonly"
          onClick={() => setInspectedSessionId(null)}
        >
          <div className="modal-panel" onClick={(e) => e.stopPropagation()}>
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'flex-start',
                gap: '16px',
                marginBottom: '16px',
              }}
            >
              <div>
                <div style={{ display: 'flex', gap: '8px', marginBottom: '6px', flexWrap: 'wrap' }}>
                  <span className="status-badge">Consultazione in sola lettura</span>
                  {renderSessionProjectBadges(inspectedSession)}
                  <span className="sim-tag">{formatSessionRangeLabel(inspectedSession)}</span>
                </div>
                <h2 id="session-modal-title" style={{ margin: 0, fontSize: '21px', fontWeight: 500 }}>
                  {inspectedSession.title}
                </h2>
                <p style={{ margin: '4px 0 0', fontSize: '14px', color: 'var(--text-secondary)' }}>
                  Tempo attivo:{' '}
                  <strong>
                    {formatDurationHuman(
                      computeActiveMs(
                        inspectedSession.segments,
                        inspectedSession.declaredEndMs ?? nowMs,
                      ),
                    )}
                  </strong>{' '}
                  · Pausa:{' '}
                  <strong>
                    {formatDurationHuman(
                      computePauseMs(
                        inspectedSession.segments,
                        inspectedSession.declaredEndMs ?? nowMs,
                      ),
                    )}
                  </strong>
                </p>
              </div>
              <button
                type="button"
                className="btn-pill btn-secondary"
                onClick={() => setInspectedSessionId(null)}
                data-testid="btn-close-session-modal"
              >
                <X size={15} />
                Chiudi
              </button>
            </div>

            {inspectedSession.finalHandover && (
              <div
                style={{
                  background: 'var(--surface-2)',
                  border: '1px solid var(--border-accent)',
                  borderRadius: 'var(--radius-md)',
                  padding: '16px 18px',
                  marginBottom: '18px',
                }}
              >
                <h3 style={{ margin: '0 0 12px', fontSize: '16px', fontWeight: 500 }}>
                  Consegna di fine sessione
                </h3>
                <div className="handover-grid" style={{ marginBottom: 0 }}>
                  <div>
                    <div className="field-label">Attività svolte</div>
                    <p style={{ margin: '4px 0 0', fontSize: '14.5px', whiteSpace: 'pre-line' }}>
                      {inspectedSession.finalHandover.activitiesCompleted ||
                        'Nessuna attività specificata.'}
                    </p>
                  </div>
                  <div>
                    <div className="field-label">Risultati</div>
                    <p style={{ margin: '4px 0 0', fontSize: '14.5px', whiteSpace: 'pre-line' }}>
                      {inspectedSession.finalHandover.resultsAchieved ||
                        'Nessun risultato specificato.'}
                    </p>
                  </div>
                  <div>
                    <div className="field-label">Problemi aperti</div>
                    <p style={{ margin: '4px 0 0', fontSize: '14.5px', whiteSpace: 'pre-line' }}>
                      {inspectedSession.finalHandover.openIssues ||
                        'Nessun problema aperto segnalato.'}
                    </p>
                  </div>
                  <div>
                    <div className="field-label">Prossimi passi</div>
                    <p style={{ margin: '4px 0 0', fontSize: '14.5px', whiteSpace: 'pre-line' }}>
                      {inspectedSession.finalHandover.nextSteps ||
                        'Nessun prossimo passo specificato.'}
                    </p>
                  </div>
                </div>
              </div>
            )}

            <h3 style={{ margin: '0 0 10px', fontSize: '15.5px', fontWeight: 500 }}>
              Il filo del lavoro ({inspectedSession.events.length} eventi)
            </h3>
            <div className="work-stream">
              {inspectedSession.events.map((ev) => {
                const inst = ev.instrumentId ? AI_INSTRUMENTS[ev.instrumentId] : undefined;
                const isRealAgy =
                  !ev.isSimulated && ev.source === 'antigravity_transcript';
                return (
                  <div key={ev.id} className="stream-item">
                    <span className="stream-time">{formatTimeOfDay(ev.timestampMs)}</span>
                    <div className="stream-content-col">
                      <div className="stream-header-line">
                        <span className="stream-actor">
                          {inst
                            ? ev.toolName
                              ? `${inst.name} · ${ev.toolName}`
                              : inst.name
                            : ev.title}
                        </span>
                        {ev.isSimulated && <span className="stream-subtle-tag">· Simulato</span>}
                        {isRealAgy && (
                          <span className="stream-real-tag">
                            Rilevato da Antigravity
                            {typeof ev.stepIndex === 'number'
                              ? ` · step #${ev.stepIndex}`
                              : ''}
                          </span>
                        )}
                      </div>
                      <p className="stream-body">{ev.content}</p>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
