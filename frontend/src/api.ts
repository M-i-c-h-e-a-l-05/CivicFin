const API_BASE = import.meta.env.VITE_API_BASE_URL ?? ''
const TOKEN_KEY = 'civicfin_access_token'

export function getToken(): string | null { return localStorage.getItem(TOKEN_KEY) }
export function setToken(token: string | null): void {
  if (token) localStorage.setItem(TOKEN_KEY, token)
  else localStorage.removeItem(TOKEN_KEY)
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (init.body && !(init.body instanceof FormData) && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers })
  if (!response.ok) {
    const body = await response.json().catch(() => null) as { detail?: string } | null
    throw new Error(body?.detail ?? `Request failed (${response.status})`)
  }
  return response.json() as Promise<T>
}

export interface DocumentRecord {
  id: string
  filename: string
  sha256: string
  size: number
  status: string
  created_at: string
}

export interface DashboardStats {
  documents: number
  by_status: Record<string, number>
  queries: number
  active_sources: number
  recent_documents: DocumentRecord[]
}

export async function login(email: string, password: string): Promise<void> {
  const result = await api<{ access_token: string }>('/api/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) })
  setToken(result.access_token)
}

export async function register(email: string, password: string): Promise<void> {
  await api('/api/auth/register', { method: 'POST', body: JSON.stringify({ email, password }) })
  await login(email, password)
}

export async function uploadDocument(file: File): Promise<DocumentRecord> {
  return api('/api/documents/upload', { method: 'POST', headers: { 'Content-Type': 'application/pdf', 'X-Filename': file.name }, body: file })
}
