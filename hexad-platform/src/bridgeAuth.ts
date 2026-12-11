// Autenticazione verso il ponte locale HEXAD (127.0.0.1:5174).
// Il ponte genera un token di sessione all'avvio e lo consegna solo a pagine con Origin
// locale (localhost / 127.0.0.1). Questo interceptor lo ottiene una volta e lo allega come
// header `X-Hexad-Token` a ogni richiesta verso il ponte, senza toccare le altre fetch.

const BRIDGE_ORIGINS = ['http://127.0.0.1:5174', 'http://localhost:5174'];
const TOKEN_PATH = '/api/session-token';

let tokenPromise: Promise<string> | null = null;

function isBridgeUrl(url: string): boolean {
  return BRIDGE_ORIGINS.some((o) => url.startsWith(o + '/'));
}

function bridgeOriginOf(url: string): string {
  return BRIDGE_ORIGINS.find((o) => url.startsWith(o + '/')) ?? BRIDGE_ORIGINS[0];
}

export function installBridgeAuth(): void {
  const nativeFetch = window.fetch.bind(window);

  const fetchToken = (origin: string): Promise<string> => {
    if (!tokenPromise) {
      tokenPromise = nativeFetch(`${origin}${TOKEN_PATH}`)
        .then(async (res) => {
          if (!res.ok) throw new Error(`token HTTP ${res.status}`);
          const body = (await res.json()) as { token?: string };
          if (!body.token) throw new Error('token mancante');
          return body.token;
        })
        .catch((err) => {
          tokenPromise = null; // il ponte potrebbe non essere ancora avviato: riprova alla prossima chiamata
          throw err;
        });
    }
    return tokenPromise;
  };

  window.fetch = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
    if (!isBridgeUrl(url) || url.includes(TOKEN_PATH)) {
      return nativeFetch(input, init);
    }
    const token = await fetchToken(bridgeOriginOf(url));
    const headers = new Headers(init?.headers ?? (input instanceof Request ? input.headers : undefined));
    headers.set('X-Hexad-Token', token);
    const res = await nativeFetch(input, { ...init, headers });
    if (res.status === 401) {
      // Il ponte è stato riavviato con un nuovo token: rinnova una volta e ripeti
      tokenPromise = null;
      headers.set('X-Hexad-Token', await fetchToken(bridgeOriginOf(url)));
      return nativeFetch(input, { ...init, headers });
    }
    return res;
  };
}
