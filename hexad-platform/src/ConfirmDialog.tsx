import { useEffect, useRef } from 'react';
import { AlertTriangle, X } from 'lucide-react';
import { useEscapeKey } from './useEscapeKey';

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  body: React.ReactNode;
  confirmLabel: string;
  tone?: 'danger' | 'default';
  onConfirm: () => void;
  onCancel: () => void;
}

/** Conferma esplicita prima di azioni che scrivono su disco o cancellano dati. Esc o clic fuori annullano. */
export function ConfirmDialog({
  open,
  title,
  body,
  confirmLabel,
  tone = 'default',
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  useEscapeKey(open, onCancel);
  const cancelRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    if (open) cancelRef.current?.focus();
  }, [open]);

  if (!open) return null;

  return (
    <div className="modal-backdrop confirm-backdrop" onClick={onCancel}>
      <div
        className="modal-panel confirm-panel"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="confirm-title"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="confirm-head">
          <span className={`confirm-icon ${tone === 'danger' ? 'is-danger' : ''}`}>
            <AlertTriangle size={18} />
          </span>
          <h2 id="confirm-title">{title}</h2>
          <button type="button" className="icon-btn" onClick={onCancel} aria-label="Annulla">
            <X size={16} />
          </button>
        </div>
        <div className="confirm-body">{body}</div>
        <div className="confirm-actions">
          <button ref={cancelRef} type="button" className="btn-pill btn-secondary" onClick={onCancel}>
            Annulla
          </button>
          <button
            type="button"
            className={`btn-pill ${tone === 'danger' ? 'btn-danger' : 'btn-primary'}`}
            onClick={onConfirm}
          >
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
