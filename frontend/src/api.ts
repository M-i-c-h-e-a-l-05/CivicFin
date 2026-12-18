const API_BASE = import.meta.env.VITE_API_BASE_URL ?? ''
export function csrfToken(): string | null {
  const match = document.cookie.match(/(?:^|; )civicfin_csrf=([^;]*)/)
  return match ? decodeURIComponent(match[1]) : null
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  const csrf = csrfToken()
  if (csrf && !['GET', 'HEAD', 'OPTIONS'].includes((init.method ?? 'GET').toUpperCase())) headers.set('X-CSRF-Token', csrf)
  if (init.body && !(init.body instanceof FormData) && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers, credentials: 'include' })
  if (!response.ok) {
    const body = await response.json().catch(() => null) as { detail?: string } | null
    throw new Error(body?.detail ?? `Request failed (${response.status})`)
  }
  if (response.status === 204) return undefined as T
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
  await api('/api/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) })
}

export async function register(email: string, password: string): Promise<void> {
  await api('/api/auth/register', { method: 'POST', body: JSON.stringify({ email, password }) })
  await login(email, password)
}

export async function uploadDocument(file: File): Promise<DocumentRecord> {
  return api('/api/documents/upload', { method: 'POST', headers: { 'Content-Type': 'application/pdf', 'X-Filename': file.name }, body: file })
}

export async function downloadDocument(id: string, filename: string): Promise<void> {
  const response = await fetch(`${API_BASE}/api/documents/${encodeURIComponent(id)}/download`, { credentials: 'include' })
  if (!response.ok) throw new Error(`Download failed (${response.status})`)
  const url = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}
