import {
  AIInstrumentId,
  DemoDocument,
  PersistedPlatformState,
  Project,
  ProjectTask,
  SessionHandover,
  TeamMemberStatus,
  TimelineEvent,
  WorkSession,
} from './types';
import {
  computeActiveMsForProject,
  computeActiveMsForTask,
  formatDurationHuman,
  getSessionProjectIds,
} from './timeUtils';

export const AI_INSTRUMENTS: Record<
  AIInstrumentId,
  {
    id: AIInstrumentId;
    name: string;
    providerLabel: string;
    roleLabel: string;
    statusBadge: string;
    disclaimer: string;
  }
> = {
  chatgpt: {
    id: 'chatgpt',
    name: 'ChatGPT',
    providerLabel: 'OpenAI · Demo',
    roleLabel: 'Sintesi esecutiva e scalette',
    statusBadge: 'Demo',
    disclaimer: 'Connettore dimostrativo locale.',
  },
  claude: {
    id: 'claude',
    name: 'Claude',
    providerLabel: 'Anthropic · Demo',
    roleLabel: 'Analisi clausole e revisione testi',
    statusBadge: 'Demo',
    disclaimer: 'Connettore dimostrativo locale.',
  },
  antigravity: {
    id: 'antigravity',
    name: 'Antigravity',
    providerLabel: 'Workspace · Demo',
    roleLabel: 'Verifica tecnica e allineamento documenti',
    statusBadge: 'Demo',
    disclaimer: 'Connettore dimostrativo locale.',
  },
};

export const DEMO_PROJECTS: Project[] = [
  {
    id: 'proj-business-call',
    code: 'PRJ-BC-01',
    name: 'Business Call',
    clientOrScope: 'Presentazione e contratto pilota',
    description:
      'Preparazione della chiamata con il cliente: perimetro tecnico, livelli di servizio, risposte sulla sicurezza dei dati e proposta finale.',
    lead: 'Raffaele Di Tullo',
    updatedLabel: 'Oggi',
  },
  {
    id: 'proj-governance-ai',
    code: 'PRJ-GOV-02',
    name: 'Governance e Contratti AI',
    clientOrScope: 'Supervisione sessioni e regole operative',
    description:
      'Flussi di supervisione sulle operazioni assistite da AI, gestione degli esiti incerti, separazione dei permessi e modello di consegna.',
    lead: 'Elena Ferri',
    updatedLabel: 'Ieri',
  },
];

export const INITIAL_TASKS: ProjectTask[] = [
  {
    id: 'task-bc-1',
    projectId: 'proj-business-call',
    code: 'BC-101',
    title: 'Proposta tecnica e livelli di servizio',
    description:
      'Definire tempi di risposta, confini di responsabilità e modalità di supporto per la fase pilota di 6 settimane.',
    status: 'IN_CORSO',
  },
  {
    id: 'task-bc-2',
    projectId: 'proj-business-call',
    code: 'BC-102',
    title: 'Risposte su sicurezza e isolamento dati',
    description:
      'Predisporre risposte chiare per il referente IT su confinamento dei dati, registri di sessione e tutela delle informazioni.',
    status: 'IN_CORSO',
  },
  {
    id: 'task-bc-3',
    projectId: 'proj-business-call',
    code: 'BC-103',
    title: 'Scaletta della presentazione',
    description:
      'Suddividere i 30 minuti dell’incontro tra introduzione, dimostrazione operativa e prossimi passi.',
    status: 'DA_AVVIARE',
  },
  {
    id: 'task-gov-1',
    projectId: 'proj-governance-ai',
    code: 'GOV-201',
    title: 'Gestione scritture con esito incerto',
    description:
      'Regole di verifica in lettura prima di ogni ripetizione quando la connessione cade dopo l’invio.',
    status: 'IN_CORSO',
  },
  {
    id: 'task-gov-2',
    projectId: 'proj-governance-ai',
    code: 'GOV-202',
    title: 'Rimozione comandi shell dal mediatore',
    description:
      'Sostituire il passaggio di stringhe shell con descrittori di azione tipizzati tra processo agente e mediatore.',
    status: 'IN_CORSO',
  },
  {
    id: 'task-gov-3',
    projectId: 'proj-governance-ai',
    code: 'GOV-203',
    title: 'Modello di consegna di fine sessione',
    description:
      'Strutturare i quattro campi della consegna finale (attività svolte, risultati, problemi aperti, prossimi passi).',
    status: 'COMPLETATA',
  },
];

export const DEMO_DOCUMENTS: DemoDocument[] = [
  {
    id: 'doc-bc-brief',
    title: 'Brief esecutivo pilota',
    filename: 'Brief_Esecutivo_Business_Call_v2.md',
    projectId: 'proj-business-call',
    taskId: 'task-bc-1',
    updatedAtIso: '09 nov 2026 · 08:40',
    author: 'Raffaele Di Tullo',
    summary:
      'Sintesi per l’incontro con direzione tecnica e acquisti: obiettivi della sperimentazione di 6 settimane, perimetro e criteri di accettazione.',
    sections: [
      {
        heading: '1. Obiettivo dell’incontro',
        body: 'Confermare l’avvio della sperimentazione su 2 gruppi di lavoro (15 utenti), definendo il perimetro delle attività tracciate e il calendario delle verifiche congiunte.',
      },
      {
        heading: '2. Perimetro del progetto pilota',
        body: 'La piattaforma registra le sessioni dichiarate dagli operatori, le note di lavoro, i riferimenti ai documenti e la consegna finale. Non effettua monitoraggio occulto né calcola punteggi automatici di produttività.',
      },
      {
        heading: '3. Livelli di servizio (SLA)',
        body: 'Disponibilità 99,5% in orario lavorativo (08:00–20:00 CET); presa in carico segnalazioni bloccanti entro 2 ore; esportazione completa dei registri di sessione.',
      },
    ],
  },
  {
    id: 'doc-bc-faq',
    title: 'Risposte sicurezza e dati',
    filename: 'Matrice_Domande_Obiezioni_Cliente.md',
    projectId: 'proj-business-call',
    taskId: 'task-bc-2',
    updatedAtIso: '09 nov 2026 · 08:52',
    author: 'Raffaele Di Tullo',
    summary:
      'Risposte alle domande del responsabile sicurezza e dell’ufficio legale su isolamento, conservazione dei registri e controllo delle scritture.',
    sections: [
      {
        heading: 'D1. Come vengono gestite le interazioni con più strumenti AI?',
        body: 'Ogni prompt, risposta o nota viene collegata alla sessione attiva con orario esplicito e indicazione dello strumento, evitando dispersione tra chat separate.',
      },
      {
        heading: 'D2. Cosa accade se una scrittura perde la conferma di rete?',
        body: 'Il protocollo distingue tra stato del trasporto e stato reale della risorsa: prima di qualsiasi nuovo invio viene eseguita una verifica in lettura e un controllo dei permessi attivi.',
      },
      {
        heading: 'D3. Come vengono tutelati gli operatori?',
        body: 'La piattaforma distingue la durata della sessione dichiarata, le pause e gli orari degli eventi, escludendo qualsiasi indice automatico di rendimento.',
      },
    ],
  },
  {
    id: 'doc-bc-agenda',
    title: 'Scaletta chiamata (30 min)',
    filename: 'Scaletta_Conduzione_Call_30min.md',
    projectId: 'proj-business-call',
    taskId: 'task-bc-3',
    updatedAtIso: '08 nov 2026 · 17:45',
    author: 'Giulia Conti',
    summary:
      'Articolazione dei 30 minuti: 5 min introduzione, 12 min dimostrazione del flusso di sessione, 8 min sicurezza e SLA, 5 min prossimi passi.',
    sections: [
      {
        heading: '00:00 – 05:00 · Inquadramento',
        body: 'Il problema operativo: frammentazione del lavoro tra chat AI personali, appunti sparsi e passaggi di consegna incompleti.',
      },
      {
        heading: '05:00 – 17:00 · Dimostrazione del flusso',
        body: 'Avvio sessione su progetto reale, cambio attività, gestione della pausa e chiusura con consegna verificata.',
      },
      {
        heading: '17:00 – 30:00 · Domande e avvio pilota',
        body: 'Risposte ai quesiti tecnici e conferma della data di avvio.',
      },
    ],
  },
  {
    id: 'doc-gov-reconcil',
    title: 'Specifica esiti incerti',
    filename: 'Specifica_Riconciliazione_Esiti_Incerti.md',
    projectId: 'proj-governance-ai',
    taskId: 'task-gov-1',
    updatedAtIso: '08 nov 2026 · 18:15',
    author: 'Elena Ferri',
    summary:
      'Regole operative validate sul banco di prova HTTP e sull’isolamento multiprocesso: gestione di timeout post-invio, finestra pendente e revoca.',
    sections: [
      {
        heading: '1. Separazione tra trasporto ed effetto persistente',
        body: 'Un timeout dopo l’invio della richiesta non dimostra il fallimento dell’operazione: lo stato richiede riconciliazione in lettura prima di ogni ripetizione.',
      },
      {
        heading: '2. Blocco dei tentativi ciechi su servizi non idempotenti',
        body: 'Se la verifica in lettura non è disponibile o restituisce assenza dentro la finestra pendente, il sistema blocca la ripetizione automatica e segnala l’esito irrisolto.',
      },
    ],
  },
  {
    id: 'doc-gov-mediator',
    title: 'Analisi mediatore strutturato',
    filename: 'Analisi_Mediatore_Strutturato_IPC.md',
    projectId: 'proj-governance-ai',
    taskId: 'task-gov-2',
    updatedAtIso: '08 nov 2026 · 18:30',
    author: 'Luca De Santis',
    summary:
      'Piano di revisione per il mediatore: sostituzione delle stringhe shell con invocazioni parametrizzate e descrittori tipizzati.',
    sections: [
      {
        heading: '1. Rischio rilevato',
        body: 'La costruzione di stringhe shell da campi testuali liberi espone al rischio di iniezione di metacaratteri e a falsi positivi sui filtri lessicali.',
      },
      {
        heading: '2. Soluzione adottata',
        body: 'Passaggio esclusivo di payload JSON tipizzati e invocazione diretta dei sottoprocessi con lista di argomenti (shell=False).',
      },
    ],
  },
];

export const DEMO_TEAM_MEMBERS: TeamMemberStatus[] = [
  {
    id: 'tm-1',
    name: 'Raffaele Di Tullo (Tu)',
    role: 'Responsabile Proposta',
    isCurrentUser: true,
    sessionState: 'ACTIVE',
    projectId: 'proj-business-call',
    taskTitle: 'Proposta tecnica e livelli di servizio',
    declaredSinceLabel: 'Dalle 08:15',
    activeDurationLabel: '46 min',
    pauseDurationLabel: '5 min',
    recentInstrument: 'claude',
    lastHandoverSummary: {
      sessionTitle: 'Stesura brief e scaletta chiamata',
      closedAtLabel: 'Ieri · 10:58',
      activitiesCompleted:
        '• Business Call — Proposta tecnica e livelli di servizio.\n• Business Call — Scaletta della presentazione.',
      resultsAchieved:
        '• Consolidati Brief esecutivo pilota e Scaletta chiamata (30 min).',
      openIssues: '• Completare le risposte tecniche per il referente sicurezza.',
      nextSteps: '• Rifinire livelli di servizio e risposte sicurezza prima della chiamata.',
    },
  },
  {
    id: 'tm-2',
    name: 'Elena Ferri',
    role: 'Governance Operativa',
    sessionState: 'ACTIVE',
    projectId: 'proj-governance-ai',
    taskTitle: 'Rimozione comandi shell dal mediatore',
    declaredSinceLabel: 'Dalle 08:30',
    activeDurationLabel: '35 min',
    pauseDurationLabel: '0 min',
    recentInstrument: 'antigravity',
    lastHandoverSummary: {
      sessionTitle: 'Verifica isolamento e analisi mediatore',
      closedAtLabel: 'Ieri · 13:28',
      activitiesCompleted:
        '• Governance e Contratti AI — Gestione scritture con esito incerto.\n• Governance e Contratti AI — Rimozione comandi shell dal mediatore.',
      resultsAchieved:
        '• Verificati i 5 casi di isolamento e annotato il requisito sui descrittori strutturati.',
      openIssues:
        '• Sostituire le invocazioni shell nel mediatore prima di qualsiasi integrazione live.',
      nextSteps:
        '• Definire lo schema JSON per i descrittori di azione tra agente e mediatore.',
    },
  },
  {
    id: 'tm-3',
    name: 'Giulia Conti',
    role: 'Operazioni Cliente',
    sessionState: 'PAUSED',
    projectId: 'proj-business-call',
    taskTitle: 'Scaletta della presentazione',
    declaredSinceLabel: 'Dalle 08:00',
    activeDurationLabel: '40 min',
    pauseDurationLabel: '18 min',
    recentInstrument: 'chatgpt',
    lastHandoverSummary: {
      sessionTitle: 'Preparazione scaletta e materiali pre-chiamata',
      closedAtLabel: 'Ieri · 17:50',
      activitiesCompleted:
        '• Business Call — Scaletta della presentazione (40 min).',
      resultsAchieved:
        '• Documento Scaletta chiamata (30 min) condiviso con il team.',
      openIssues:
        '• In attesa di conferma sulla partecipazione del responsabile acquisti.',
      nextSteps:
        '• Inviare l’ordine del giorno sintetico due ore prima della chiamata.',
    },
  },
  {
    id: 'tm-4',
    name: 'Luca De Santis',
    role: 'Revisione Sicurezza',
    sessionState: 'OFFLINE',
    projectId: 'proj-governance-ai',
    taskTitle: 'Gestione scritture con esito incerto',
    declaredSinceLabel: 'Ieri · 15:00 – 17:30',
    activeDurationLabel: '2h 15m',
    pauseDurationLabel: '15 min',
    recentInstrument: null,
    lastHandoverSummary: {
      sessionTitle: 'Verifica tracce HTTP e revoca permessi',
      closedAtLabel: 'Ieri · 17:30',
      activitiesCompleted:
        '• Governance e Contratti AI — Gestione scritture con esito incerto (2h 15m).',
      resultsAchieved:
        '• Validata la distinzione tra stato del trasporto ed esito effettivo dello store.',
      openIssues:
        '• Definire la vista di supervisione per le operazioni in stato irrisolto.',
      nextSteps:
        '• Integrare i casi di esito irrisolto nelle linee guida operative.',
    },
  },
];

/**
 * Compone la bozza di consegna finale ricavando i contenuti ESCLUSIVAMENTE
 * dai segmenti temporali, dagli eventi registrati e dalle note dell'utente.
 * Non inserisce mai risultati, problemi o prossimi passi predefiniti/inventati.
 * Mantiene esplicitamente riconoscibili i contenuti simulati (`[Simulato · Demo]`).
 */
export function composeDeterministicHandover(
  session: WorkSession,
  projects: Project[],
  tasks: ProjectTask[],
  nowMs: number = Date.now(),
): SessionHandover {
  const effectiveNow = session.declaredEndMs ?? nowMs;
  const projectIds = getSessionProjectIds(session);

  const activitiesLines: string[] = [];

  for (const pid of projectIds) {
    const proj = projects.find((p) => p.id === pid);
    const projActMs = computeActiveMsForProject(
      session.segments,
      pid,
      effectiveNow,
      session.projectId,
    );
    const projName = proj ? proj.name : pid;

    // Tasks worked under this project
    const taskIdsForProj = Array.from(
      new Set([
        ...session.segments
          .filter((s) => (s.projectId || session.projectId) === pid)
          .map((s) => s.taskId),
        ...session.events.filter((e) => e.projectId === pid).map((e) => e.taskId),
      ]),
    );

    const taskLabels = taskIdsForProj
      .map((tid) => {
        const t = tasks.find((item) => item.id === tid);
        if (!t) return null;
        const tMs = computeActiveMsForTask(session.segments, tid, effectiveNow);
        return tMs >= 60_000
          ? `${t.title} (${formatDurationHuman(tMs)})`
          : t.title;
      })
      .filter((label): label is string => Boolean(label));

    const timeSuffix = projActMs >= 60_000 ? ` — ${formatDurationHuman(projActMs)}` : '';
    if (taskLabels.length > 0) {
      activitiesLines.push(`• ${projName}${timeSuffix}: ${taskLabels.join('; ')}.`);
    } else {
      activitiesLines.push(`• ${projName}${timeSuffix}.`);
    }
  }

  const promptEvents = session.events.filter((e) => e.type === 'PROMPT');
  const responseEvents = session.events.filter((e) => e.type === 'RESPONSE');
  const noteEvents = session.events.filter((e) => e.type === 'NOTE');

  if (promptEvents.length > 0 || responseEvents.length > 0) {
    const hasSimulated = [...promptEvents, ...responseEvents].some((e) => e.isSimulated);
    const hasRealAgy = [...promptEvents, ...responseEvents].some(
      (e) => !e.isSimulated && e.source === 'antigravity_transcript',
    );
    const usedTools = Array.from(
      new Set(
        session.events
          .map((e) => e.instrumentId)
          .filter((id): id is AIInstrumentId => Boolean(id))
          .map((id) => AI_INSTRUMENTS[id].name),
      ),
    );
    const markers = [
      hasRealAgy ? '[Rilevato da Antigravity]' : '',
      hasSimulated ? '[Simulato · Demo]' : '',
    ]
      .filter(Boolean)
      .join(' ');
    const markerSuffix = markers ? ` ${markers}` : '';
    activitiesLines.push(
      `• Interazioni AI registrate (${usedTools.join(', ') || 'AI'})${markerSuffix}: ${
        promptEvents.length
      } prompt, ${responseEvents.length} risposte/azioni.`,
    );
  }

  if (noteEvents.length > 0) {
    activitiesLines.push(`• Note operative registrate: ${noteEvents.length}.`);
  }

  // Results derived STRICTLY from recorded notes, documents, and AI responses (no canned fallback)
  const resultsLines: string[] = [];
  for (const ev of session.events) {
    if (ev.type === 'NOTE') {
      resultsLines.push(`• Nota operatore: "${ev.content}"`);
    } else if (ev.type === 'DOCUMENT') {
      const linkedDoc = ev.documentId
        ? DEMO_DOCUMENTS.find((d) => d.id === ev.documentId)
        : undefined;
      resultsLines.push(
        `• Documento collegato: ${linkedDoc ? linkedDoc.title : ev.title}.`,
      );
    } else if (ev.type === 'RESPONSE') {
      const instName = ev.instrumentId ? AI_INSTRUMENTS[ev.instrumentId].name : 'AI';
      const sourcePrefix = ev.isSimulated
        ? '[Simulato · Demo] '
        : ev.source === 'antigravity_transcript'
        ? '[Rilevato da Antigravity] '
        : '';
      const snippet =
        ev.content.length > 140 ? `${ev.content.slice(0, 140).trimEnd()}…` : ev.content;
      resultsLines.push(`• ${sourcePrefix}Risposta ${instName}: ${snippet}`);
    }
  }

  // Open issues & Next steps: never invent predefined statements; leave empty if not explicitly provided
  return {
    activitiesCompleted: activitiesLines.join('\n'),
    resultsAchieved: resultsLines.join('\n'),
    openIssues: '',
    nextSteps: '',
  };
}

/**
 * Pool di scenari realistici per il comando esplicito "Simula attività AI".
 */
export const SIMULATED_AI_SCENARIOS: Array<{
  projectId: string;
  instrumentId: AIInstrumentId;
  promptTitle: string;
  promptContent: string;
  responseTitle: string;
  responseContent: string;
  relatedDocId?: string;
}> = [
  {
    projectId: 'proj-business-call',
    instrumentId: 'claude',
    promptTitle: 'Prompt a Claude',
    promptContent:
      'Verifica la coerenza tra il paragrafo 3 del Brief esecutivo pilota (SLA 99,5% e presa in carico in 2 ore) e le clausole di responsabilità.',
    responseTitle: 'Risposta di Claude',
    responseContent:
      'La clausola SLA del 99,5% in fascia 08:00–20:00 CET è coerente con il perimetro pilota. Conviene specificare che le finestre di manutenzione programmata sono escluse dal calcolo e comunicate con 48 ore di preavviso.',
    relatedDocId: 'doc-bc-brief',
  },
  {
    projectId: 'proj-business-call',
    instrumentId: 'chatgpt',
    promptTitle: 'Prompt a ChatGPT',
    promptContent:
      'Prepara una risposta sintetica in 3 punti per il responsabile sicurezza che chiede come evitiamo la perdita di contesto quando si cambia attività.',
    responseTitle: 'Risposta di ChatGPT',
    responseContent:
      '1) Ogni cambio attività viene registrato nella sessione con orario esatto. 2) Prompt, risposte e note restano collegati al progetto e all’attività attiva. 3) A fine sessione l’operatore conferma una consegna verificabile dal team.',
    relatedDocId: 'doc-bc-faq',
  },
  {
    projectId: 'proj-business-call',
    instrumentId: 'antigravity',
    promptTitle: 'Richiesta ad Antigravity',
    promptContent:
      'Controlla che tutti i documenti citati nella scaletta della chiamata siano presenti e pronti per la consultazione.',
    responseTitle: 'Riscontro di Antigravity',
    responseContent:
      'Verificati i 3 documenti collegati a Business Call: Brief esecutivo pilota, Risposte sicurezza e dati e Scaletta chiamata (30 min). Tutti i riferimenti sono allineati.',
    relatedDocId: 'doc-bc-agenda',
  },
  {
    projectId: 'proj-governance-ai',
    instrumentId: 'antigravity',
    promptTitle: 'Richiesta ad Antigravity',
    promptContent:
      'Individua il punto di passaggio nel mediatore per sostituire la stringa shell con una lista di argomenti tipizzata.',
    responseTitle: 'Riscontro di Antigravity',
    responseContent:
      'Passando un descrittore strutturato con lista di argomenti a subprocess.run(..., shell=False), i campi testuali liberi non vengono mai interpretati dalla shell di sistema.',
    relatedDocId: 'doc-gov-mediator',
  },
  {
    projectId: 'proj-governance-ai',
    instrumentId: 'claude',
    promptTitle: 'Prompt a Claude',
    promptContent:
      'Formula un messaggio chiaro per l’operatore quando una scrittura cade in stato incerto e la verifica in lettura non risponde.',
    responseTitle: 'Risposta di Claude',
    responseContent:
      'Testo consigliato: "Esito dell’operazione non confermato: la connessione si è interrotta dopo l’invio e il servizio di verifica non è raggiungibile. La ripetizione automatica è stata bloccata in attesa di verifica."',
    relatedDocId: 'doc-gov-reconcil',
  },
];

/**
 * Costruisce lo stato iniziale realistico della piattaforma al primo avvio.
 */
export function buildInitialPlatformState(nowMs: number = Date.now()): PersistedPlatformState {
  // Sessione attiva corrente iniziata 51 minuti fa (46 min attivi + 5 min pausa)
  const activeStartMs = nowMs - 51 * 60 * 1000;
  const pauseStartMs = nowMs - 26 * 60 * 1000;
  const pauseEndMs = nowMs - 21 * 60 * 1000;

  const currentEvents: TimelineEvent[] = [
    {
      id: 'evt-init-1',
      timestampMs: activeStartMs,
      type: 'SESSION_STATE',
      projectId: 'proj-business-call',
      taskId: 'task-bc-1',
      title: 'Sessione avviata',
      content: 'Avviata sessione su Business Call — Proposta tecnica e livelli di servizio.',
      isSimulated: false,
    },
    {
      id: 'evt-init-2',
      timestampMs: activeStartMs + 6 * 60 * 1000,
      type: 'DOCUMENT',
      projectId: 'proj-business-call',
      taskId: 'task-bc-1',
      title: 'Brief esecutivo pilota',
      content:
        'Collegato il documento per la revisione dei livelli di servizio e del perimetro pilota di 6 settimane.',
      documentId: 'doc-bc-brief',
      isSimulated: false,
    },
    {
      id: 'evt-init-3',
      timestampMs: activeStartMs + 14 * 60 * 1000,
      type: 'PROMPT',
      projectId: 'proj-business-call',
      taskId: 'task-bc-1',
      title: 'Prompt a Claude',
      content:
        'Sintetizza i 3 impegni principali lato fornitore nel progetto pilota di 6 settimane in modo chiaro per il direttore acquisti, evitando tecnicismi superflui.',
      instrumentId: 'claude',
      isSimulated: true,
    },
    {
      id: 'evt-init-4',
      timestampMs: activeStartMs + 15 * 60 * 1000,
      type: 'RESPONSE',
      projectId: 'proj-business-call',
      taskId: 'task-bc-1',
      title: 'Risposta di Claude',
      content:
        '1. Configurazione dedicata per 2 gruppi operativi senza impatto sui sistemi esistenti. 2. Tracciabilità trasparente delle sessioni dichiarate e delle consegne di fine turno, senza metriche invasive. 3. Revisione congiunta dei risultati al termine della terza e della sesta settimana.',
      instrumentId: 'claude',
      isSimulated: true,
    },
    {
      id: 'evt-init-5',
      timestampMs: activeStartMs + 34 * 60 * 1000,
      type: 'NOTE',
      projectId: 'proj-business-call',
      taskId: 'task-bc-1',
      title: 'Nota',
      content:
        'Nei primi 10 minuti della chiamata conviene mostrare subito il flusso di chiusura sessione con la consegna modificabile: è il punto più utile per il responsabile operazioni.',
      isSimulated: false,
    },
    {
      id: 'evt-init-6',
      timestampMs: activeStartMs + 42 * 60 * 1000,
      type: 'DOCUMENT',
      projectId: 'proj-business-call',
      taskId: 'task-bc-2',
      title: 'Risposte sicurezza e dati',
      content:
        'Allegato il documento con le risposte su isolamento dei processi e gestione degli esiti incerti.',
      documentId: 'doc-bc-faq',
      isSimulated: false,
    },
  ];

  const initialActiveSession: WorkSession = {
    id: 'sess-live-bc-01',
    title: 'Preparazione proposta e Q&A cliente',
    projectId: 'proj-business-call',
    currentTaskId: 'task-bc-1',
    ownerName: 'Raffaele Di Tullo',
    status: 'ACTIVE',
    declaredStartMs: activeStartMs,
    declaredEndMs: null,
    segments: [
      {
        id: 'seg-init-1',
        kind: 'ACTIVE',
        projectId: 'proj-business-call',
        taskId: 'task-bc-1',
        startMs: activeStartMs,
        endMs: pauseStartMs,
      },
      {
        id: 'seg-init-2',
        kind: 'PAUSE',
        projectId: 'proj-business-call',
        taskId: 'task-bc-1',
        startMs: pauseStartMs,
        endMs: pauseEndMs,
      },
      {
        id: 'seg-init-3',
        kind: 'ACTIVE',
        projectId: 'proj-business-call',
        taskId: 'task-bc-1',
        startMs: pauseEndMs,
        endMs: null,
      },
    ],
    events: currentEvents,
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

  // Storico di 2 sessioni archiviate e ispezionabili in lettura
  const ydayBase = nowMs - 20 * 3600 * 1000;
  const archivedSessions: WorkSession[] = [
    {
      id: 'sess-arch-gov-02',
      title: 'Verifica isolamento e analisi mediatore',
      projectId: 'proj-governance-ai',
      currentTaskId: 'task-gov-2',
      ownerName: 'Elena Ferri',
      status: 'ARCHIVED',
      declaredStartMs: ydayBase - 110 * 60 * 1000,
      declaredEndMs: ydayBase,
      segments: [
        {
          id: 'seg-a1-1',
          kind: 'ACTIVE',
          projectId: 'proj-governance-ai',
          taskId: 'task-gov-1',
          startMs: ydayBase - 110 * 60 * 1000,
          endMs: ydayBase - 60 * 60 * 1000,
        },
        {
          id: 'seg-a1-2',
          kind: 'PAUSE',
          projectId: 'proj-governance-ai',
          taskId: 'task-gov-1',
          startMs: ydayBase - 60 * 60 * 1000,
          endMs: ydayBase - 45 * 60 * 1000,
        },
        {
          id: 'seg-a1-3',
          kind: 'ACTIVE',
          projectId: 'proj-governance-ai',
          taskId: 'task-gov-2',
          startMs: ydayBase - 45 * 60 * 1000,
          endMs: ydayBase,
        },
      ],
      events: [
        {
          id: 'evt-a1-1',
          timestampMs: ydayBase - 105 * 60 * 1000,
          type: 'DOCUMENT',
          projectId: 'proj-governance-ai',
          taskId: 'task-gov-1',
          title: 'Specifica esiti incerti',
          content:
            'Verificata la matrice dei 5 casi di isolamento obbligatorio del percorso su Windows.',
          documentId: 'doc-gov-reconcil',
          isSimulated: false,
        },
        {
          id: 'evt-a1-2',
          timestampMs: ydayBase - 35 * 60 * 1000,
          type: 'PROMPT',
          projectId: 'proj-governance-ai',
          taskId: 'task-gov-2',
          title: 'Richiesta ad Antigravity',
          content:
            'Evidenzia i rischi derivanti dall’interpolazione di stringhe shell nel mediatore.',
          instrumentId: 'antigravity',
          isSimulated: true,
        },
        {
          id: 'evt-a1-3',
          timestampMs: ydayBase - 33 * 60 * 1000,
          type: 'RESPONSE',
          projectId: 'proj-governance-ai',
          taskId: 'task-gov-2',
          title: 'Riscontro di Antigravity',
          content:
            'L’interpolazione di campi liberi in stringhe eseguite con shell=True espone a iniezione di comandi e a falsi positivi sui filtri lessicali. Raccomandato il passaggio a descrittori strutturati.',
          instrumentId: 'antigravity',
          isSimulated: true,
        },
        {
          id: 'evt-a1-4',
          timestampMs: ydayBase - 10 * 60 * 1000,
          type: 'NOTE',
          projectId: 'proj-governance-ai',
          taskId: 'task-gov-2',
          title: 'Nota',
          content:
            'Consolidata la nota di stato e verificata l’assenza di processi residui in esecuzione.',
          isSimulated: false,
        },
      ],
      draftHandover: {
        activitiesCompleted:
          '• Governance e Contratti AI — 1h 35m: Gestione scritture con esito incerto (50 min); Rimozione comandi shell dal mediatore (45 min).\n• Interazioni AI registrate (Antigravity) [Simulato · Demo]: 1 prompt, 1 risposte.',
        resultsAchieved:
          '• Documento collegato: Specifica esiti incerti.\n• [Simulato · Demo] Risposta Antigravity: L’interpolazione di campi liberi in stringhe eseguite con shell=True espone a iniezione di comandi e a falsi positivi sui filtri lessicali...\n• Nota operatore: "Consolidata la nota di stato e verificata l’assenza di processi residui in esecuzione."',
        openIssues:
          '• Sostituire l’interpolazione shell nel mediatore con invocazioni strutturate argv/IPC.',
        nextSteps:
          '• Avviare la revisione del prototipo navigabile della piattaforma di gestione sessioni.',
      },
      finalHandover: {
        activitiesCompleted:
          '• Governance e Contratti AI — 1h 35m: Gestione scritture con esito incerto (50 min); Rimozione comandi shell dal mediatore (45 min).\n• Interazioni AI registrate (Antigravity) [Simulato · Demo]: 1 prompt, 1 risposte.',
        resultsAchieved:
          '• Documento collegato: Specifica esiti incerti.\n• [Simulato · Demo] Risposta Antigravity: L’interpolazione di campi liberi in stringhe eseguite con shell=True espone a iniezione di comandi e a falsi positivi sui filtri lessicali...\n• Nota operatore: "Consolidata la nota di stato e verificata l’assenza di processi residui in esecuzione."',
        openIssues:
          '• Sostituire l’interpolazione shell nel mediatore con invocazioni strutturate argv/IPC.',
        nextSteps:
          '• Avviare la revisione del prototipo navigabile della piattaforma di gestione sessioni.',
        confirmedAtMs: ydayBase,
      },
    },
    {
      id: 'sess-arch-bc-01',
      title: 'Stesura brief e scaletta chiamata',
      projectId: 'proj-business-call',
      currentTaskId: 'task-bc-3',
      ownerName: 'Raffaele Di Tullo',
      status: 'ARCHIVED',
      declaredStartMs: ydayBase - 260 * 60 * 1000,
      declaredEndMs: ydayBase - 150 * 60 * 1000,
      segments: [
        {
          id: 'seg-a2-1',
          kind: 'ACTIVE',
          projectId: 'proj-business-call',
          taskId: 'task-bc-1',
          startMs: ydayBase - 260 * 60 * 1000,
          endMs: ydayBase - 205 * 60 * 1000,
        },
        {
          id: 'seg-a2-2',
          kind: 'PAUSE',
          projectId: 'proj-business-call',
          taskId: 'task-bc-1',
          startMs: ydayBase - 205 * 60 * 1000,
          endMs: ydayBase - 195 * 60 * 1000,
        },
        {
          id: 'seg-a2-3',
          kind: 'ACTIVE',
          projectId: 'proj-business-call',
          taskId: 'task-bc-3',
          startMs: ydayBase - 195 * 60 * 1000,
          endMs: ydayBase - 150 * 60 * 1000,
        },
      ],
      events: [
        {
          id: 'evt-a2-1',
          timestampMs: ydayBase - 250 * 60 * 1000,
          type: 'PROMPT',
          projectId: 'proj-business-call',
          taskId: 'task-bc-1',
          title: 'Prompt a ChatGPT',
          content:
            'Struttura un indice in 3 sezioni per il Brief esecutivo pilota focalizzato su obiettivi, trasparenza sui tempi dichiarati e livelli di servizio.',
          instrumentId: 'chatgpt',
          isSimulated: true,
        },
        {
          id: 'evt-a2-2',
          timestampMs: ydayBase - 248 * 60 * 1000,
          type: 'RESPONSE',
          projectId: 'proj-business-call',
          taskId: 'task-bc-1',
          title: 'Risposta di ChatGPT',
          content:
            'Definita struttura in 3 capitoli: 1) Obiettivo della sperimentazione su 2 team; 2) Trasparenza sui tempi dichiarati e tutela degli operatori; 3) Livelli di servizio ed esportazione delle consegne.',
          instrumentId: 'chatgpt',
          isSimulated: true,
        },
        {
          id: 'evt-a2-3',
          timestampMs: ydayBase - 170 * 60 * 1000,
          type: 'DOCUMENT',
          projectId: 'proj-business-call',
          taskId: 'task-bc-3',
          title: 'Scaletta chiamata (30 min)',
          content:
            'Consolidata la suddivisione dei 30 minuti con Giulia Conti per la presentazione al cliente.',
          documentId: 'doc-bc-agenda',
          isSimulated: false,
        },
      ],
      draftHandover: {
        activitiesCompleted:
          '• Business Call — 1h 40m: Proposta tecnica e livelli di servizio (55 min); Scaletta della presentazione (45 min).\n• Interazioni AI registrate (ChatGPT) [Simulato · Demo]: 1 prompt, 1 risposte.',
        resultsAchieved:
          '• [Simulato · Demo] Risposta ChatGPT: Definita struttura in 3 capitoli: 1) Obiettivo della sperimentazione su 2 team; 2) Trasparenza sui tempi dichiarati e tutela degli operatori...\n• Documento collegato: Scaletta chiamata (30 min).',
        openIssues:
          '• Completare le risposte tecniche per il referente sicurezza.',
        nextSteps:
          '• Rifinire livelli di servizio e risposte sicurezza nella sessione mattutina.',
      },
      finalHandover: {
        activitiesCompleted:
          '• Business Call — 1h 40m: Proposta tecnica e livelli di servizio (55 min); Scaletta della presentazione (45 min).\n• Interazioni AI registrate (ChatGPT) [Simulato · Demo]: 1 prompt, 1 risposte.',
        resultsAchieved:
          '• [Simulato · Demo] Risposta ChatGPT: Definita struttura in 3 capitoli: 1) Obiettivo della sperimentazione su 2 team; 2) Trasparenza sui tempi dichiarati e tutela degli operatori...\n• Documento collegato: Scaletta chiamata (30 min).',
        openIssues:
          '• Completare le risposte tecniche per il referente sicurezza.',
        nextSteps:
          '• Rifinire livelli di servizio e risposte sicurezza nella sessione mattutina.',
        confirmedAtMs: ydayBase - 150 * 60 * 1000,
      },
    },
  ];

  return {
    version: 1,
    selectedProjectId: 'proj-business-call',
    selectedTaskId: 'task-bc-1',
    activeSession: initialActiveSession,
    archivedSessions,
    tasks: INITIAL_TASKS,
    simulationCounter: 0,
  };
}
