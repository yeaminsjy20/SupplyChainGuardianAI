import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  commitChallan,
  demoSwitch,
  getBom,
  getHealth,
  setAuthToken,
} from '../client';

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

afterEach(() => {
  setAuthToken(null);
  vi.unstubAllGlobals();
});

describe('API client status handling', () => {
  it('reports the API as reachable only when health succeeds', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse(200, {
          status: 'ok',
          service: 'SupplyChain Guardian AI',
          version: '2.0.0',
        }),
      ),
    );
    const result = await getHealth();
    expect(result.ok).toBe(true);
    if (result.ok) expect(result.body.version).toBe('2.0.0');
  });

  it('keeps HTTP 422 instead of turning a math failure into null', async () => {
    setAuthToken('demo-token');
    const fetchMock = vi.fn(async () =>
      jsonResponse(422, {
        detail: {
          verdict: 'MATH_MISMATCH',
          directive: 'HUMAN_FIX_REQUIRED',
          message: 'Math gate failed',
        },
      }),
    );
    vi.stubGlobal('fetch', fetchMock);

    const result = await commitChallan('ch-1', { qty: 1200, unit_price_usd: 3.2, total_usd: 4000 });
    expect(result.ok).toBe(false);
    if (!result.ok && !result.offline) {
      expect(result.status).toBe(422);
      expect(result.body?.detail).toMatchObject({ verdict: 'MATH_MISMATCH' });
    }

    const commitCall = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    const headers = new Headers(commitCall[1].headers);
    expect(headers.get('Authorization')).toBe('Bearer demo-token');
  });

  it('marks a network failure as offline', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new TypeError('Failed to fetch');
      }),
    );
    const result = await getHealth();
    expect(result).toEqual({ ok: false, offline: true, status: 0, body: null });
  });

  it('stores the demo token and encodes the BOM path', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith('/auth/demo-switch')) {
        return jsonResponse(200, {
          access_token: 'token-1',
          token_type: 'bearer',
          role: 'Merchandiser',
          factory_id: 'fac-gazipur-knit-001',
          buyer_scope_id: null,
        });
      }
      return jsonResponse(200, { po_number: 'PO #409', items: [] });
    });
    vi.stubGlobal('fetch', fetchMock);

    const login = await demoSwitch('Merchandiser');
    expect(login.ok).toBe(true);

    const bom = await getBom('PO #409');
    expect(bom.ok).toBe(true);
    const bomCall = fetchMock.mock.calls[1] as unknown as [string, RequestInit];
    expect(String(bomCall[0])).toContain('/bom/PO%20%23409');
    const headers = new Headers(bomCall[1].headers);
    expect(headers.get('Authorization')).toBe('Bearer token-1');
  });
});
