
import { useEffect, useState } from 'react'
import './App.css'
import { api, downloadDocument, login, register, uploadDocument, type DashboardStats, type DocumentRecord } from './api'
const navigation = [
  { icon: '▦', label: 'Dashboard' },
  { icon: '▤', label: 'Documents' },
  { icon: '◈', label: 'Source Verification' },
  { icon: '▥', label: 'Analysis' },
  { icon: '▧', label: 'Reports' },
  { icon: '✦', label: 'AI Assistant' },
  { icon: '⚙', label: 'Settings' },
]

type Page =
  | 'Dashboard'
  | 'Documents'
  | 'Source Verification'
  | 'Analysis'
  | 'Reports'
  | 'AI Assistant'
  | 'Settings'

function App() {
  const [activePage, setActivePage] = useState<Page>('Dashboard')
  const [authenticated, setAuthenticated] = useState(false)
  const [authChecked, setAuthChecked] = useState(false)
  const [stats, setStats] = useState<DashboardStats | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    api('/api/users/me').then(() => setAuthenticated(true)).catch(() => setAuthenticated(false)).finally(() => setAuthChecked(true))
  }, [])
  useEffect(() => {
    if (authenticated) api<DashboardStats>('/api/dashboard/stats').then(setStats).catch((e: Error) => setError(e.message))
  }, [authenticated])
  if (!authChecked) return <main className="auth-screen">Loading CivicFin session…</main>
  if (!authenticated) return <AuthScreen onAuth={() => setAuthenticated(true)} />
 return (
  <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">C</div>
          <div>
            <h2>CivicFin</h2>
            <span>FINANCIAL TRANSPARENCY</span>
          </div>
        </div>

        <div className="workspace-label">WORKSPACE</div>

        <nav className="navigation">
  {navigation.map((item) => (
    <button
      key={item.label}
      type="button"
      onClick={() => setActivePage(item.label as Page)}
      className={`nav-item ${
        activePage === item.label ? 'active' : ''
      }`}
    >
      <span className="nav-icon">{item.icon}</span>
      {item.label}

    </button>
  ))}
</nav>

        <div className="sidebar-bottom">
          <div className="help-card">
            <div className="help-icon">?</div>
            <h4>Need assistance?</h4>
            <p>Learn how CivicFin makes public finances transparent.</p>
            <a href="#">Visit Help Centre →</a>
          </div>

          <div className="profile">
            <div className="avatar">CF</div>
            <div className="profile-info">
              <strong>Signed in</strong>
              <span>CivicFin user</span>
            </div>
            <button className="profile-menu" onClick={async () => { try { await api('/api/auth/logout', { method: 'POST' }) } finally { setAuthenticated(false) } }}>Log out</button>
          </div>
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div className="breadcrumb">
            Workspace <span>/</span> <strong>Overview</strong>
          </div>
          <div className="topbar-right">
            <div className="search-box">
              <span>⌕</span>
              <input placeholder="Search documents, reports..." />
              <kbd>⌘ K</kbd>
            </div>
            <button className="icon-button" aria-label="Notifications">♧</button>
            <div className="top-avatar">CF</div>
          </div>
        </header>
        {error && <div role="alert" className="demo-notice">{error}</div>}
        {activePage === 'Documents' ? (
  <LiveDocumentsPage />
) : activePage === 'Source Verification' ? (
  <SourceVerificationPage />
) : activePage === 'Analysis' ? (
  <AnalysisPage />
) : activePage === 'Reports' ? (
  <ReportsPage />
) : activePage === 'AI Assistant' ? (
  <LiveAssistantPage />
) : activePage === 'Settings' ? (
  <SettingsPage />
) : (
  <LiveDashboard stats={stats} onUpload={async (file) => { try { await uploadDocument(file); setStats(await api<DashboardStats>('/api/dashboard/stats')); setError('') } catch (e) { setError((e as Error).message) } }} />
)}
      </main>
    </div>
  )
}

function AuthScreen({ onAuth }: { onAuth: () => void }) {
  const [isRegister, setIsRegister] = useState(false)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    try { if (isRegister) await register(email, password); else await login(email, password); onAuth() }
    catch (e) { setError((e as Error).message) }
  }
  return <main className="auth-screen"><form className="panel auth-panel" onSubmit={submit}><div className="brand-mark">C</div><h1>CivicFin</h1><p>Source-verified financial information</p><label>Email<input required type="email" value={email} onChange={e => setEmail(e.target.value)} /></label><label>Password<input required minLength={12} type="password" value={password} onChange={e => setPassword(e.target.value)} /></label>{error && <p role="alert">{error}</p>}<button className="upload-button">{isRegister ? 'Create account' : 'Log in'}</button><button type="button" className="view-all" onClick={() => setIsRegister(!isRegister)}>{isRegister ? 'Already registered? Log in' : 'Create an account'}</button></form></main>
}

function LiveDashboard({ stats, onUpload }: { stats: DashboardStats | null; onUpload: (file: File) => void }) {
  return <div className="dashboard"><section className="welcome-section"><div><div className="eyebrow">CIVIC FINANCIAL INTELLIGENCE</div><h1>Financial Overview</h1><p>Trust before intelligence. Your documents and activity at a glance.</p></div><label className="upload-button">＋ Upload PDF<input hidden type="file" accept="application/pdf,.pdf" onChange={e => { const file=e.target.files?.[0]; if(file) onUpload(file) }} /></label></section><section className="metrics-grid">{[['Documents',stats?.documents ?? '—'],['Verified',stats?.by_status.verified ?? 0],['Quarantined',stats?.by_status.quarantined ?? 0],['Approved sources',stats?.active_sources ?? 0]].map(([label,value])=><div className="metric-card" key={label}><span>{label}</span><h2>{value}</h2></div>)}</section><section className="panel documents-panel"><div className="panel-heading"><h3>Recent documents</h3></div>{stats?.recent_documents.map(doc=><p key={doc.id}>{doc.filename} · {doc.status}</p>)}{stats?.recent_documents.length===0&&<p>No documents yet. Upload a PDF to begin.</p>}{!stats&&<p>Loading account data…</p>}</section></div>
}

function LiveDocumentsPage() {
  const [documents,setDocuments] = useState<DocumentRecord[]>([]); const [error,setError] = useState('')
  const refresh=()=>api<DocumentRecord[]>('/api/documents').then(setDocuments).catch(e=>setError(e.message))
  useEffect(()=>{void refresh()},[])
  const remove=async(id:string)=>{try{await api(`/api/documents/${encodeURIComponent(id)}`,{method:'DELETE'});await refresh()}catch(e){setError((e as Error).message)}}
  return <section className="dashboard"><h1>Documents</h1><p>Uploaded documents remain quarantined until independently verified.</p>{error&&<p role="alert">{error}</p>}{documents.map(d=><div className="panel" key={d.id}><strong>{d.filename}</strong><span> · {d.status} · {new Date(d.created_at).toLocaleDateString()}</span><button type="button" onClick={()=>downloadDocument(d.id,d.filename).catch(e=>setError(e.message))}>Download</button><button type="button" onClick={()=>remove(d.id)}>Delete</button></div>)}</section>
}

function LiveAssistantPage() {
  type Citation = { chunk_id: string; document_id: string; filename: string; publisher?: string | null; pages: number[]; source_url?: string | null; verification_status: string }
  type HistoryEntry = { query_id: number; question: string; queried_at: string; answer_id: number | null; answer: string | null; sufficient_evidence: number | null; conflict_detected: number | null; generation_mode: string | null; citations: Citation[] }
  type Answer = { answer: string; sufficient_evidence: boolean; conflict_detected: boolean; generation_mode?: string; citations: Array<{chunk_id:string;document:string;publisher?:string;pages:number[];source_url?:string}>; conflicts?: Array<{metric:string;statements:Array<{document:string;pages:number[];passage:string}>}> }
  const [question,setQuestion]=useState(''); const [answer,setAnswer]=useState<Answer|null>(null); const [history,setHistory]=useState<HistoryEntry[]>([]); const [error,setError]=useState(''); const [busy,setBusy]=useState(false)
  const refreshHistory=async()=>setHistory(await api<HistoryEntry[]>('/api/assistant/history'))
  useEffect(()=>{let active=true;api<HistoryEntry[]>('/api/assistant/history').then(items=>{if(active)setHistory(items)}).catch(e=>{if(active)setError(e.message)});return()=>{active=false}},[])
  const ask=async(event:React.FormEvent)=>{event.preventDefault();setBusy(true);setError('');try{setAnswer(await api<Answer>('/api/assistant/ask',{method:'POST',body:JSON.stringify({question})}));await refreshHistory()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <section className="dashboard"><h1>AI Assistant</h1><p>Answers and cited passages use verified evidence available to your account. CivicFin abstains when evidence is insufficient.</p><form onSubmit={ask}><textarea required minLength={3} maxLength={1000} value={question} onChange={e=>setQuestion(e.target.value)} placeholder="Ask about a scheme or financial document"/><button className="upload-button" disabled={busy}>{busy?'Searching…':'Ask CivicFin'}</button></form>{error&&<p role="alert">{error}</p>}{answer&&<article className="panel"><h2>Answer</h2><p style={{whiteSpace:'pre-wrap'}}>{answer.answer}</p><p>{answer.sufficient_evidence?'Evidence supports this answer.':'Evidence is insufficient for a supported conclusion.'}{answer.conflict_detected?' Conflicting passages were detected.':''}</p>{answer.citations.map((citation,i)=><p key={`${citation.chunk_id}-${i}`}>[{citation.document}, pages {citation.pages.join(', ')}]{citation.publisher?` · ${citation.publisher}`:''}{citation.source_url?<> · <a href={citation.source_url} target="_blank" rel="noreferrer">Source</a></>:''}</p>)}{answer.conflicts?.map((conflict,i)=><p key={`${conflict.metric}-${i}`} role="alert">Potential conflict ({conflict.metric}): {conflict.statements.map(s=>`${s.document}, pages ${s.pages.join(', ')} — ${s.passage}`).join(' / ')}</p>)}</article>}<section><h2>Recent questions</h2>{history.map(item=><article className="panel" key={item.query_id}><button type="button" className="view-all" onClick={()=>setQuestion(item.question)}>{item.question}</button><small>{new Date(item.queried_at).toLocaleString()} · {item.sufficient_evidence?'sufficient evidence':'insufficient evidence'}</small>{item.answer&&<p style={{whiteSpace:'pre-wrap'}}>{item.answer}</p>}{item.conflict_detected===1&&<p role="alert">Conflicting evidence was detected.</p>}{item.citations.map((citation,i)=><p key={`${citation.chunk_id}-${i}`}>{citation.filename}, pages {citation.pages.join(', ')}{citation.publisher?` · ${citation.publisher}`:''}{citation.source_url?<> · <a href={citation.source_url} target="_blank" rel="noreferrer">Source</a></>:''}</p>)}</article>)}{history.length===0&&<p>No questions yet.</p>}</section></section>
}


function SourceVerificationPage() {
  const [sources, setSources] = useState<Array<{source_id:string;publisher:string;domains:string[];description:string}>>([])
  const [pending, setPending] = useState<Array<{id:string;filename:string;sha256:string;owner_id:number}>>([])
  const [decisions,setDecisions]=useState<Record<string,{reason:string;source_url:string}>>({})
  const [error,setError]=useState('')
  const refresh=()=>{api<typeof sources>('/api/sources').then(setSources).catch(e=>setError(e.message));api<typeof pending>('/api/admin/verification/pending').then(setPending).catch(()=>setPending([]))}
  useEffect(()=>{void refresh()},[])
  const decide=async(id:string,decision:'approve'|'reject')=>{const item=decisions[id]??{reason:'',source_url:''};try{await api(`/api/admin/documents/${encodeURIComponent(id)}/${decision}`,{method:'POST',body:JSON.stringify(decision==='approve'?item:{reason:item.reason})});setError('');refresh()}catch(e){setError((e as Error).message)}}
  return <section className="dashboard"><h1>Source verification</h1><p>Approval requires an independent official-source download with an exact file hash match.</p>{error&&<p role="alert">{error}</p>}<h2>Approved sources</h2>{sources.map(s=><article className="panel" key={s.source_id}><h3>{s.publisher}</h3><p>{s.description}</p><p>{s.domains.join(', ')}</p></article>)}{sources.length===0&&<p>No sources have been configured by an administrator.</p>}<h2>Pending review</h2>{pending.map(d=><article className="panel" key={d.id}><h3>{d.filename}</h3><p>SHA-256: {d.sha256}</p><input aria-label="Official source URL" placeholder="https://approved.gov.in/document.pdf" value={decisions[d.id]?.source_url??''} onChange={e=>setDecisions({...decisions,[d.id]:{...(decisions[d.id]??{reason:'',source_url:''}),source_url:e.target.value}})} /><input aria-label="Review reason" placeholder="Verification basis" value={decisions[d.id]?.reason??''} onChange={e=>setDecisions({...decisions,[d.id]:{...(decisions[d.id]??{reason:'',source_url:''}),reason:e.target.value}})} /><button type="button" onClick={()=>decide(d.id,'approve')}>Verify and approve</button><button type="button" onClick={()=>decide(d.id,'reject')}>Reject</button></article>)}{pending.length===0&&<p>No pending documents, or reviewer access is unavailable.</p>}</section>
}

function AnalysisPage() {
  const [query,setQuery]=useState(''); const [results,setResults]=useState<Array<{filename:string;text:string;start_page:number;end_page:number}>>([]); const [error,setError]=useState('')
  const search=async(e:React.FormEvent)=>{e.preventDefault();setError('');try{setResults(await api(`/api/search?q=${encodeURIComponent(query)}&mode=semantic`))}catch(err){setError((err as Error).message)}}
  return <section className="dashboard"><h1>Evidence search</h1><p>Search passages from verified documents you are authorized to access.</p><form onSubmit={search}><input value={query} onChange={e=>setQuery(e.target.value)} required maxLength={300} /><button className="upload-button">Search</button></form>{error&&<p role="alert">{error}</p>}{results.map((r,i)=><article className="panel" key={`${r.filename}-${i}`}><h3>{r.filename} · pages {r.start_page}–{r.end_page}</h3><p>{r.text}</p></article>)}{!results.length&&<p>No matching verified evidence.</p>}</section>
}

function ReportsPage() {
  type HistoryItem = { answer_id: number | null; question: string; answer: string | null; sufficient_evidence: number | null; citations: Array<{ chunk_id: string }> }
  type Report = { id: number; title: string; question: string; answer: string; conflict_detected: boolean; created_at: string; citations: Array<{ document_id: string; filename: string; pages: number[]; publisher?: string | null; source_url?: string | null }> }
  const [history, setHistory] = useState<HistoryItem[]>([])
  const [reports, setReports] = useState<Report[]>([])
  const [selected, setSelected] = useState('')
  const [title, setTitle] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const refresh = async () => {
    try { const [past, saved] = await Promise.all([api<HistoryItem[]>('/api/assistant/history'), api<Report[]>('/api/reports')]); setHistory(past); setReports(saved); setError('') }
    catch (e) { setError((e as Error).message) }
  }
  useEffect(() => {
    let active = true
    Promise.all([api<HistoryItem[]>('/api/assistant/history'), api<Report[]>('/api/reports')]).then(([past, saved]) => {
      if (active) { setHistory(past); setReports(saved) }
    }).catch((e: Error) => { if (active) setError(e.message) })
    return () => { active = false }
  }, [])
  const create = async (event: React.FormEvent) => {
    event.preventDefault(); setBusy(true); setError('')
    try { await api('/api/reports', { method: 'POST', body: JSON.stringify({ answer_id: Number(selected), title }) }); setTitle(''); await refresh() }
    catch (e) { setError((e as Error).message) }
    finally { setBusy(false) }
  }
  const exportReport = (report: Report) => {
    const content = [report.title, `Generated: ${new Date(report.created_at).toISOString()}`, '', `Question: ${report.question}`, '', report.answer, '', 'Evidence citations:', ...report.citations.map(citation => `- ${citation.filename}, pages ${citation.pages.join(', ')}${citation.publisher ? `; ${citation.publisher}` : ''}${citation.source_url ? `; ${citation.source_url}` : ''}`), '', `Conflicting evidence detected: ${report.conflict_detected ? 'yes' : 'no'}`].join('\n')
    const url = URL.createObjectURL(new Blob([content], { type: 'text/plain;charset=utf-8' }))
    const link = document.createElement('a')
    link.href = url
    link.download = `${report.title.replace(/[^A-Za-z0-9_-]+/g, '-').slice(0, 80) || 'civicfin-report'}.txt`
    link.click()
    URL.revokeObjectURL(url)
  }
  const eligible = history.filter(item => item.answer_id && item.sufficient_evidence && item.citations.length)
  return <section className="dashboard"><h1>Reports</h1><p>Create a saved report from an answer with sufficient evidence and current verified citations.</p>{error && <p role="alert">{error}</p>}<form className="panel" onSubmit={create}><label>Grounded assistant answer<select required value={selected} onChange={e => setSelected(e.target.value)}><option value="">Choose an eligible answer</option>{eligible.map(item => <option key={item.answer_id} value={item.answer_id ?? ''}>{item.question.slice(0, 100)}</option>)}</select></label><label>Report title<input required maxLength={120} value={title} onChange={e => setTitle(e.target.value)} /></label><button className="upload-button" disabled={busy || !eligible.length}>{busy ? 'Saving…' : 'Generate report'}</button>{!eligible.length && <p>No sufficiently supported answers with citations are available yet.</p>}</form>{reports.map(report => <article className="panel" key={report.id}><h2>{report.title}</h2><small>{new Date(report.created_at).toLocaleString()}</small><button type="button" onClick={() => exportReport(report)}>Download text report</button><h3>{report.question}</h3><p style={{whiteSpace:'pre-wrap'}}>{report.answer}</p>{report.conflict_detected && <p role="alert">Conflicting verified evidence was detected. Review both sources before relying on this report.</p>}<h3>Evidence</h3>{report.citations.map((citation, i) => <p key={`${citation.document_id}-${i}`}>{citation.filename}, pages {citation.pages.join(', ')}{citation.publisher ? ` · ${citation.publisher}` : ''}{citation.source_url ? <> · <a href={citation.source_url} target="_blank" rel="noreferrer">Source</a></> : ''}</p>)}</article>)}{reports.length === 0 && <p>No saved reports.</p>}</section>
}

function SettingsPage() {
  const [profile, setProfile] = useState<{email:string;role:string;created_at:string} | null>(null)
  const [preferences, setPreferences] = useState({ notifications: false, compact_view: false })
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)
  useEffect(() => { Promise.all([api<typeof profile>('/api/users/me'), api<typeof preferences>('/api/settings')]).then(([me, settings]) => { setProfile(me); if (settings) setPreferences(settings) }).catch(e => setError(e.message)) }, [])
  const update = async (key: keyof typeof preferences, value: boolean) => { const next = { ...preferences, [key]: value }; setPreferences(next); setSaved(false); try { setPreferences(await api('/api/settings', { method:'PUT', body:JSON.stringify(next) })); setSaved(true); setError('') } catch (e) { setError((e as Error).message) } }
  return <section className="dashboard"><h1>Settings</h1><p>Your account details and preferences are loaded from CivicFin.</p>{error && <p role="alert">{error}</p>}{profile ? <article className="panel"><h2>Profile</h2><p>Email: {profile.email}</p><p>Role: {profile.role}</p><p>Created: {new Date(profile.created_at).toLocaleDateString()}</p></article> : <p>Loading profile…</p>}<article className="panel"><h2>Preferences</h2><label><input type="checkbox" checked={preferences.notifications} onChange={e => void update('notifications', e.target.checked)} /> Enable notifications</label><label><input type="checkbox" checked={preferences.compact_view} onChange={e => void update('compact_view', e.target.checked)} /> Compact view</label>{saved && <p role="status">Preferences saved.</p>}</article><p>To end this session, use Log out in the sidebar.</p></section>
}

export default App
