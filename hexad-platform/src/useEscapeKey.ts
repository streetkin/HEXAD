import { useEffect, useRef } from 'react';

/**
 * Chiusura con il tasto Esc per modali, drawer e overlay.
 * I livelli aperti formano una pila: Esc chiude solo quello più in alto
 * (es. una conferma aperta sopra un modale chiude prima la conferma).
 */
const stack: Array<{ current: () => void }> = [];
let listening = false;

function onKeyDown(e: KeyboardEvent) {
  if (e.key !== 'Escape' || stack.length === 0) return;
  e.preventDefault();
  stack[stack.length - 1].current();
}

export function useEscapeKey(active: boolean, onEscape: () => void) {
  const handlerRef = useRef(onEscape);
  handlerRef.current = onEscape;

  useEffect(() => {
    if (!active) return;
    const entry = { current: () => handlerRef.current() };
    stack.push(entry);
    if (!listening) {
      window.addEventListener('keydown', onKeyDown);
      listening = true;
    }
    return () => {
      const idx = stack.indexOf(entry);
      if (idx >= 0) stack.splice(idx, 1);
      if (stack.length === 0 && listening) {
        window.removeEventListener('keydown', onKeyDown);
        listening = false;
      }
    };
  }, [active]);
}
