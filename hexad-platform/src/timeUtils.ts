import { SessionSegment, WorkSession } from './types';

/**
 * Calcola il tempo attivo dichiarato (in millisecondi) sommando esclusivamente
 * gli intervalli `ACTIVE` non sovrapposti registrati da timestamp reali.
 */
export function computeActiveMs(segments: SessionSegment[], nowMs: number): number {
  let total = 0;
  for (const seg of segments) {
    if (seg.kind !== 'ACTIVE') continue;
    const end = seg.endMs !== null ? seg.endMs : nowMs;
    if (end > seg.startMs) {
      total += end - seg.startMs;
    }
  }
  return total;
}

/**
 * Calcola il tempo di pausa accumulato (in millisecondi) sommando gli intervalli `PAUSE`.
 */
export function computePauseMs(segments: SessionSegment[], nowMs: number): number {
  let total = 0;
  for (const seg of segments) {
    if (seg.kind !== 'PAUSE') continue;
    const end = seg.endMs !== null ? seg.endMs : nowMs;
    if (end > seg.startMs) {
      total += end - seg.startMs;
    }
  }
  return total;
}

/**
 * Calcola il tempo attivo dichiarato (in millisecondi) attribuito a uno specifico progetto,
 * sommando solo i segmenti `ACTIVE` con `seg.projectId === projectId`.
 */
export function computeActiveMsForProject(
  segments: SessionSegment[],
  projectId: string,
  nowMs: number,
  fallbackSessionProjectId?: string,
): number {
  let total = 0;
  for (const seg of segments) {
    if (seg.kind !== 'ACTIVE') continue;
    const segProj = seg.projectId || fallbackSessionProjectId;
    if (segProj !== projectId) continue;
    const end = seg.endMs !== null ? seg.endMs : nowMs;
    if (end > seg.startMs) {
      total += end - seg.startMs;
    }
  }
  return total;
}

/**
 * Calcola il tempo di pausa (in millisecondi) attribuito a uno specifico progetto,
 * sommando solo i segmenti `PAUSE` con `seg.projectId === projectId`.
 */
export function computePauseMsForProject(
  segments: SessionSegment[],
  projectId: string,
  nowMs: number,
  fallbackSessionProjectId?: string,
): number {
  let total = 0;
  for (const seg of segments) {
    if (seg.kind !== 'PAUSE') continue;
    const segProj = seg.projectId || fallbackSessionProjectId;
    if (segProj !== projectId) continue;
    const end = seg.endMs !== null ? seg.endMs : nowMs;
    if (end > seg.startMs) {
      total += end - seg.startMs;
    }
  }
  return total;
}

/**
 * Calcola il tempo attivo dichiarato (in millisecondi) per una specifica attività (`taskId`).
 */
export function computeActiveMsForTask(
  segments: SessionSegment[],
  taskId: string,
  nowMs: number,
): number {
  let total = 0;
  for (const seg of segments) {
    if (seg.kind !== 'ACTIVE' || seg.taskId !== taskId) continue;
    const end = seg.endMs !== null ? seg.endMs : nowMs;
    if (end > seg.startMs) {
      total += end - seg.startMs;
    }
  }
  return total;
}

/**
 * Restituisce l'elenco ordinato dei `projectId` attraversati dalla sessione
 * (dai segmenti temporali, dagli eventi e dal progetto corrente).
 */
export function getSessionProjectIds(session: WorkSession): string[] {
  const seen = new Set<string>();
  for (const seg of session.segments) {
    if (seg.projectId) seen.add(seg.projectId);
  }
  for (const ev of session.events) {
    if (ev.projectId) seen.add(ev.projectId);
  }
  if (session.projectId) {
    seen.add(session.projectId);
  }
  return Array.from(seen);
}

/**
 * Verifica se una sessione ha riguardato (anche parzialmente) un determinato progetto.
 */
export function sessionTouchesProject(session: WorkSession, projectId: string): boolean {
  return getSessionProjectIds(session).includes(projectId);
}

/**
 * Chiude eventuali segmenti aperti all'istante `nowMs`, evitando intervalli duplicati o sovrapposti.
 */
export function closeOpenSegments(
  segments: SessionSegment[],
  nowMs: number,
): SessionSegment[] {
  return segments.map((seg) => {
    if (seg.endMs === null) {
      return {
        ...seg,
        endMs: Math.max(seg.startMs, nowMs),
      };
    }
    return seg;
  });
}

/**
 * Formatta una durata in millisecondi come `HH:MM:SS` (per il timer di sessione).
 */
export function formatDurationClock(ms: number): string {
  const totalSec = Math.max(0, Math.floor(ms / 1000));
  const hours = Math.floor(totalSec / 3600);
  const minutes = Math.floor((totalSec % 3600) / 60);
  const seconds = totalSec % 60;
  return [
    String(hours).padStart(2, '0'),
    String(minutes).padStart(2, '0'),
    String(seconds).padStart(2, '0'),
  ].join(':');
}

/**
 * Formatta una durata in millisecondi in formato leggibile (`1h 45m`, `28 min`, `45s`).
 */
export function formatDurationHuman(ms: number): string {
  const totalSec = Math.max(0, Math.floor(ms / 1000));
  if (totalSec === 0) {
    return '0 min';
  }
  if (totalSec < 60) {
    return `${totalSec}s`;
  }
  const totalMin = Math.round(totalSec / 60);
  const hours = Math.floor(totalMin / 60);
  const remMin = totalMin % 60;
  if (hours === 0) {
    return `${totalMin} min`;
  }
  if (remMin === 0) {
    return `${hours}h`;
  }
  return `${hours}h ${remMin}m`;
}

/**
 * Formatta un timestamp in ora locale `HH:MM` (o `HH:MM:SS` se richiesto).
 */
export function formatTimeOfDay(ms: number, withSeconds = false): string {
  const d = new Date(ms);
  return d.toLocaleTimeString('it-IT', {
    hour: '2-digit',
    minute: '2-digit',
    ...(withSeconds ? { second: '2-digit' } : {}),
  });
}

/**
 * Formatta una data completa in italiano (es. `Lunedì 9 novembre 2026`).
 */
export function formatFullItalianDate(ms: number): string {
  const d = new Date(ms);
  const raw = d.toLocaleDateString('it-IT', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  });
  return raw.charAt(0).toUpperCase() + raw.slice(1);
}

/**
 * Formatta l'intervallo di una sessione:
 * - se attiva/in pausa (`declaredEndMs === null`), mostra "Dalle HH:MM" senza orario finale;
 * - se archiviata (`declaredEndMs !== null`), mostra "08 nov 2026 · 15:10 – 17:05".
 */
export function formatSessionRangeLabel(session: WorkSession): string {
  const startClock = formatTimeOfDay(session.declaredStartMs);
  if (session.declaredEndMs === null || session.status !== 'ARCHIVED') {
    return `Dalle ${startClock}`;
  }
  const startD = new Date(session.declaredStartMs);
  const datePart = startD.toLocaleDateString('it-IT', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  });
  const endClock = formatTimeOfDay(session.declaredEndMs);
  return `${datePart} · ${startClock} – ${endClock}`;
}
