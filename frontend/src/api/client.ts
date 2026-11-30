import type { Action, Decision, IntakeItem, LlmCall, Run } from './types'

const env = (import.meta as any).env || {}
const BASE = env.VITE_API_BASE ?? (env.PROD ? '' : 'http://localhost:8000')

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  let r: Response
  try {
    r = await fetch(`${BASE}${path}`, { ...init, headers: { ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }), ...(init?.headers || {}) } })
  } catch (e: any) {
    const target = BASE || window.location.origin
    throw new Error(`Cannot reach API at ${target}. Check that the backend service is running. (${e?.message || e})`)
  }
  if (!r.ok) {
    const text = await r.text().catch(() => '')
    throw new Error(text || `${r.status} ${r.statusText}`)
  }
  return r.json() as Promise<T>
}

export const api = {
  ingestDocument: (file: File) => { const fd = new FormData(); fd.append('file', file); return req<any>('/api/ingest/document', { method:'POST', body: fd }) },
  ingestVoice: (text: string) => { const fd = new FormData(); fd.append('text', text); return req<any>('/api/ingest/voice', { method:'POST', body: fd }) },
  ingestExcel: (file: File) => { const fd = new FormData(); fd.append('file', file); return req<any>('/api/ingest/excel', { method:'POST', body: fd }) },
  intakeReview: () => req<IntakeItem[]>('/api/intake/review'),
  intakeConfirm: (id: string) => req<any>(`/api/intake/${id}/confirm`, { method:'POST', body: JSON.stringify({}) }),
  createRun: (payload: any) => req<Run>('/api/runs', { method:'POST', body: JSON.stringify(payload) }),
  cashflow: () => req<any>('/api/insights/cashflow'),
  inventory: () => req<any>('/api/insights/inventory'),
  compliance: () => req<any>('/api/insights/compliance'),
  actions: (status='pending') => req<Action[]>(`/api/actions?status=${encodeURIComponent(status)}`),
  decide: (id: string, decision: Decision, edited_text?: string, reason?: string) => req<any>(`/api/actions/${id}/decision`, { method:'POST', body: JSON.stringify({ decision, edited_text, reason }) }),
  llmCall: (id: string) => req<LlmCall>(`/api/audit/llm-calls/${id}`),
  outcome: (body: any) => req<any>('/api/feedback/outcome', { method:'POST', body: JSON.stringify(body) }),
  metrics: () => req<any>('/api/metrics'),
  weekly: () => req<any>('/api/reports/weekly'),
  chat: (message: string, session_id?: string, lang?: 'en' | 'hi') => req<any>('/api/chat', { method:'POST', body: JSON.stringify({ message, session_id, lang }) }),
  streamUrl: (id: string) => `${BASE}/api/runs/${id}/stream`,
}
