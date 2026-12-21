import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import SwaggerUI, { type SwaggerUIRequest } from 'swagger-ui-react';
import 'swagger-ui-react/swagger-ui.css';
import {
  BookOpen,
  CheckCircle2,
  Download,
  ExternalLink,
  KeyRound,
  RefreshCw,
  ShieldCheck,
  WifiOff,
} from 'lucide-react';
import type { UserRole } from '../i18n';
import { demoSwitch, getApiBase, getAuthToken, setAuthToken } from '../api/client';
import { useApp } from '../context/AppContext';

type SpecSource = 'live' | 'bundled' | 'error';

const ROLES: UserRole[] = ['Merchandiser', 'Factory MD', 'Buying House'];

export const ApiDocsPage: React.FC = () => {
  const { state } = useApp();
  const appRole = state.role;
  const [spec, setSpec] = useState<Record<string, unknown> | null>(null);
  const [specSource, setSpecSource] = useState<SpecSource>('live');
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [authRole, setAuthRole] = useState<UserRole | null>(null);
  const [authTokenLocal, setAuthTokenLocal] = useState<string | null>(() => getAuthToken());
  const [authLoading, setAuthLoading] = useState<UserRole | null>(null);
  const [authNotice, setAuthNotice] = useState<string | null>(null);

  const tokenRef = useRef<string | null>(authTokenLocal);
  tokenRef.current = authTokenLocal;

  const backendOrigin = useMemo(() => getApiBase().replace(/\/api\/v1$/, ''), []);
  const liveSpecUrl = `${backendOrigin}/openapi.json`;
  const backendDocsUrl = `${backendOrigin}/docs`;

  const loadSpec = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const liveRes = await fetch(liveSpecUrl, { signal: AbortSignal.timeout(3500) });
      if (liveRes.ok) {
        const data = (await liveRes.json()) as Record<string, unknown>;
        setSpec(data);
        setSpecSource('live');
        setLoading(false);
        return;
      }
    } catch {
      // Fall back to bundled static spec served from public/openapi.json
    }

    try {
      const bundledRes = await fetch('./openapi.json');
      if (!bundledRes.ok) {
        throw new Error(`HTTP ${bundledRes.status}`);
      }
      const data = (await bundledRes.json()) as Record<string, unknown>;
      setSpec(data);
      setSpecSource('bundled');
    } catch (err) {
      setSpecSource('error');
      setErrorMsg(err instanceof Error ? err.message : 'Unable to load OpenAPI specification.');
    } finally {
      setLoading(false);
    }
  }, [liveSpecUrl]);

  useEffect(() => {
    void loadSpec();
  }, [loadSpec]);

  const handleAuthorizeRole = async (targetRole: UserRole) => {
    setAuthLoading(targetRole);
    setAuthNotice(null);
    const res = await demoSwitch(targetRole);
    setAuthLoading(null);
    if (res.ok) {
      setAuthToken(res.body.access_token);
      setAuthTokenLocal(res.body.access_token);
      setAuthRole(targetRole);
      setAuthNotice(
        `Authorized as ${targetRole}${res.body.buyer_scope_id ? ` (${res.body.buyer_scope_id})` : ''}. Try-it-out requests will include this Bearer token.`
      );
    } else if (res.offline) {
      setAuthNotice(
        'Backend is offline — start FastAPI on port 8000 to mint a live JWT token and execute Try-it-out calls.'
      );
    } else {
      setAuthNotice(`Authorization failed (HTTP ${res.status}).`);
    }
  };

  const handleClearAuth = () => {
    setAuthTokenLocal(null);
    setAuthRole(null);
    setAuthNotice('Cleared Swagger UI Bearer token.');
  };

  const requestInterceptor = useCallback((req: SwaggerUIRequest): SwaggerUIRequest => {
    const headers: Record<string, string> = { ...(req.headers ?? {}) };
    const token = tokenRef.current ?? getAuthToken();
    if (token && !headers.Authorization && !headers.authorization) {
      headers.Authorization = `Bearer ${token}`;
    }
    return { ...req, headers };
  }, []);

  const downloadFile = (url: string, filename: string) => {
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
  };

  const endpointCount = useMemo(() => {
    if (!spec || typeof spec.paths !== 'object' || !spec.paths) return 0;
    let total = 0;
    for (const methods of Object.values(spec.paths as Record<string, Record<string, unknown>>)) {
      for (const m of Object.keys(methods)) {
        if (['get', 'post', 'put', 'patch', 'delete', 'options', 'head'].includes(m.toLowerCase())) {
          total += 1;
        }
      }
    }
    return total;
  }, [spec]);

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <BookOpen className="h-5 w-5 text-indigo-600" />
              <h2 className="text-lg font-semibold text-slate-900">
                REST API Documentation — Swagger UI
              </h2>
              {specSource === 'live' && (
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-700 ring-1 ring-inset ring-emerald-600/20">
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  Live FastAPI Spec ({endpointCount} ops)
                </span>
              )}
              {specSource === 'bundled' && (
                <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-medium text-amber-800 ring-1 ring-inset ring-amber-600/20">
                  <WifiOff className="h-3.5 w-3.5" />
                  Bundled Offline Spec ({endpointCount} ops)
                </span>
              )}
            </div>
            <p className="text-sm text-slate-600">
              Interactive OpenAPI 3.1 explorer for SupplyChain Guardian AI&apos;s FastAPI backend.
              Download the JSON or YAML spec for direct SwaggerHub import.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void loadSpec()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Reload
            </button>
            <button
              type="button"
              onClick={() =>
                downloadFile(
                  specSource === 'live' ? liveSpecUrl : './openapi.json',
                  'openapi.json'
                )
              }
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <Download className="h-3.5 w-3.5" />
              openapi.json
            </button>
            <button
              type="button"
              onClick={() => downloadFile('./openapi.yaml', 'openapi.yaml')}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <Download className="h-3.5 w-3.5" />
              openapi.yaml
            </button>
            <a
              href={backendDocsUrl}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700"
            >
              <ExternalLink className="h-3.5 w-3.5" />
              Backend /docs
            </a>
          </div>
        </div>

        <div className="mt-4 flex flex-col gap-3 border-t border-slate-100 pt-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700">
              <KeyRound className="h-3.5 w-3.5 text-slate-500" />
              1-Click Authorize as Role:
            </span>
            {ROLES.map((r) => {
              const isActive = authRole === r && Boolean(authTokenLocal);
              return (
                <button
                  key={r}
                  type="button"
                  disabled={authLoading !== null}
                  onClick={() => void handleAuthorizeRole(r)}
                  className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium transition ${
                    isActive
                      ? 'bg-emerald-600 text-white'
                      : r === appRole
                        ? 'border border-indigo-300 bg-indigo-50 text-indigo-700 hover:bg-indigo-100'
                        : 'border border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                  }`}
                >
                  {isActive && <ShieldCheck className="h-3.5 w-3.5" />}
                  {authLoading === r ? 'Authorizing...' : r}
                </button>
              );
            })}
            {authTokenLocal && (
              <button
                type="button"
                onClick={handleClearAuth}
                className="rounded-lg px-2 py-1 text-xs font-medium text-slate-500 hover:bg-slate-100 hover:text-slate-700"
              >
                Clear token
              </button>
            )}
          </div>
          {authTokenLocal && (
            <span className="inline-flex items-center gap-1 text-xs text-emerald-700">
              <ShieldCheck className="h-3.5 w-3.5" />
              Bearer JWT attached to Try-it-out requests
            </span>
          )}
        </div>

        {authNotice && (
          <div className="mt-3 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-700 ring-1 ring-inset ring-slate-200">
            {authNotice}
          </div>
        )}
      </div>

      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
        {loading && (
          <div className="p-8 text-center text-sm text-slate-500">
            Loading OpenAPI specification...
          </div>
        )}
        {!loading && errorMsg && (
          <div className="p-8 text-center text-sm text-rose-600">
            Failed to load OpenAPI spec: {errorMsg}
          </div>
        )}
        {!loading && spec && (
          <div className="swagger-ui-container">
            <SwaggerUI
              spec={spec}
              docExpansion="list"
              defaultModelsExpandDepth={1}
              filter={true}
              persistAuthorization={true}
              requestInterceptor={requestInterceptor}
            />
          </div>
        )}
      </div>
    </div>
  );
};

export default ApiDocsPage;
