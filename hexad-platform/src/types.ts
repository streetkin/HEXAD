export type NavSectionId =
  | 'overview'
  | 'my-day'
  | 'projects'
  | 'sessions'
  | 'team'
  | 'reports'
  | 'governance'
  | 'connections'
  | 'guides';

export type AIInstrumentId = 'chatgpt' | 'claude' | 'antigravity';

export type TimelineEventType =
  | 'PROMPT'
  | 'RESPONSE'
  | 'NOTE'
  | 'DOCUMENT'
  | 'SESSION_STATE';

export interface DemoDocument {
  id: string;
  title: string;
  filename: string;
  projectId: string;
  taskId: string;
  updatedAtIso: string;
  author: string;
  summary: string;
  sections: Array<{
    heading: string;
    body: string;
  }>;
}

export type TimelineEventSource =
  | 'antigravity_transcript'
  | 'simulated_demo'
  | 'operator_manual'
  | 'system_session';

export type AcquisitionMode =
  | 'prospective_live'
  | 'historical_import'
  | 'undetermined';

export interface CollectionWindow {
  sessionId: string;
  projectId: string;
  taskId: string;
  conversationId: string;
  workspacePath: string;
  minStepIndex: number;
  maxStepIndex: number | null;
  mode?: AcquisitionMode;
  openedAtMs?: number;
  closedAtMs?: number | null;
}

export type EventOriginKind =
  | 'live_collection'
  | 'historical_import'
  | 'undetermined_origin'
  | 'simulated_demo'
  | 'manual_or_system';

export interface TimelineEvent {
  id: string;
  timestampMs: number;
  originTimestampMs?: number;
  sourceAvailableTimestampMs?: number;
  receivedTimestampMs?: number;
  outcomeReceivedTimestampMs?: number;
  ingestionLagMs?: number;
  type: TimelineEventType;
  source?: TimelineEventSource;
  acquisitionMode?: AcquisitionMode;
  sessionId?: string;
  projectId: string;
  taskId: string;
  conversationId?: string;
  stepIndex?: number;
  activityKind?: 'TURN_START' | 'TOOL_CALL' | 'TURN_RESPONSE' | 'ASYNC_TASK_COMPLETION';
  toolName?: string;
  toolOutcome?: string;
  correlationStatus?: string;
  asyncTaskId?: string;
  affectedFiles?: string[];
  title: string;
  content: string;
  instrumentId?: AIInstrumentId;
  documentId?: string;
  isSimulated: boolean;
  hexadGovernanceNote?: string;
}

export interface AntigravitySessionBinding {
  conversationId: string;
  workspacePath: string;
  collectionActive: boolean;
  boundAtMs?: number;
  minStepIndex?: number | null;
  maxStepIndex?: number | null;
  mode?: 'prospective_live' | 'historical_import';
}

export interface SessionSegment {
  id: string;
  kind: 'ACTIVE' | 'PAUSE';
  projectId: string;
  taskId: string;
  startMs: number;
  endMs: number | null;
}

export interface SessionHandover {
  activitiesCompleted: string;
  resultsAchieved: string;
  openIssues: string;
  nextSteps: string;
  confirmedAtMs?: number;
}

export interface WorkSession {
  id: string;
  title: string;
  projectId: string;
  currentTaskId: string;
  ownerName: string;
  status: 'ACTIVE' | 'PAUSED' | 'CLOSING_DRAFT' | 'ARCHIVED';
  declaredStartMs: number;
  declaredEndMs: number | null;
  segments: SessionSegment[];
  events: TimelineEvent[];
  draftHandover: SessionHandover;
  hasDraftEdits?: boolean;
  isClosingDraft?: boolean;
  antigravityBinding?: AntigravitySessionBinding;
  finalHandover: SessionHandover | null;
}

export interface ProjectTask {
  id: string;
  projectId: string;
  code: string;
  title: string;
  description: string;
  status: 'IN_CORSO' | 'DA_AVVIARE' | 'COMPLETATA';
}

export interface Project {
  id: string;
  code: string;
  name: string;
  clientOrScope: string;
  description: string;
  lead: string;
  updatedLabel: string;
}

export interface TeamMemberStatus {
  id: string;
  name: string;
  role: string;
  isCurrentUser?: boolean;
  sessionState: 'ACTIVE' | 'PAUSED' | 'OFFLINE';
  projectId: string;
  taskTitle: string;
  declaredSinceLabel: string;
  activeDurationLabel: string;
  pauseDurationLabel: string;
  recentInstrument: AIInstrumentId | null;
  lastHandoverSummary: {
    sessionTitle: string;
    closedAtLabel: string;
    activitiesCompleted: string;
    resultsAchieved: string;
    openIssues: string;
    nextSteps: string;
  };
}

export interface PersistedPlatformState {
  version: number;
  selectedProjectId: string;
  selectedTaskId: string;
  activeSession: WorkSession | null;
  archivedSessions: WorkSession[];
  tasks: ProjectTask[];
  simulationCounter: number;
}
