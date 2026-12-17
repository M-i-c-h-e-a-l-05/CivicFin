
import { useEffect, useState } from 'react'
import './App.css'
import { api, getToken, login, register, setToken, uploadDocument, type DashboardStats, type DocumentRecord } from './api'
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
  const [authenticated, setAuthenticated] = useState(Boolean(getToken()))
  const [stats, setStats] = useState<DashboardStats | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    if (!authenticated) return
    api<DashboardStats>('/api/dashboard/stats').then(setStats).catch((e: Error) => setError(e.message))
  }, [authenticated])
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
            <button className="profile-menu" onClick={() => { setToken(null); setAuthenticated(false) }}>Log out</button>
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
  useEffect(()=>{api<DocumentRecord[]>('/api/documents').then(setDocuments).catch(e=>setError(e.message))},[])
  return <section className="dashboard"><h1>Documents</h1><p>Uploaded documents remain quarantined until independently verified.</p>{error&&<p role="alert">{error}</p>}{documents.map(d=><div className="panel" key={d.id}><strong>{d.filename}</strong><span> · {d.status} · {new Date(d.created_at).toLocaleDateString()}</span></div>)}</section>
}

function LiveAssistantPage() {
  const [question,setQuestion]=useState(''); const [answer,setAnswer]=useState(''); const [error,setError]=useState(''); const [busy,setBusy]=useState(false)
  const ask=async(event:React.FormEvent)=>{event.preventDefault();setBusy(true);setError('');try{const result=await api<{answer:string;evidence?:string[];citations:Array<{document:string;pages:number[]}>}>('/api/assistant/ask',{method:'POST',body:JSON.stringify({question})});setAnswer(`${result.answer}${result.evidence?.length?`\n\n${result.evidence.map((text,i)=>`${text}\n[${result.citations[i]?.document}, pages ${(result.citations[i]?.pages??[]).join(', ')}]`).join('\n\n')}`:''}`)}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <section className="dashboard"><h1>AI Assistant</h1><p>Answers use verified passages available to your account.</p><form onSubmit={ask}><textarea required minLength={3} maxLength={1000} value={question} onChange={e=>setQuestion(e.target.value)} placeholder="Ask about a scheme or financial document"/><button className="upload-button" disabled={busy}>{busy?'Searching…':'Ask CivicFin'}</button></form>{error&&<p role="alert">{error}</p>}{answer&&<pre className="panel" style={{whiteSpace:'pre-wrap'}}>{answer}</pre>}</section>
}


function SourceVerificationPage() {
  const [sources, setSources] = useState<Array<{source_id:string;publisher:string;domains:string[];description:string}>>([])
  const [error,setError]=useState('')
  useEffect(()=>{api<typeof sources>('/api/sources').then(setSources).catch(e=>setError(e.message))},[])
  return <section className="dashboard"><h1>Approved sources</h1><p>Configured official publishers available to secure retrieval.</p>{error&&<p role="alert">{error}</p>}{sources.map(s=><article className="panel" key={s.source_id}><h3>{s.publisher}</h3><p>{s.description}</p><p>{s.domains.join(', ')}</p></article>)}{sources.length===0&&!error&&<p>No sources have been configured by an administrator.</p>}</section>
}

function AnalysisPage() {
  const [query,setQuery]=useState(''); const [results,setResults]=useState<Array<{filename:string;text:string;start_page:number;end_page:number}>>([]); const [error,setError]=useState('')
  const search=async(e:React.FormEvent)=>{e.preventDefault();setError('');try{setResults(await api(`/api/search?q=${encodeURIComponent(query)}`))}catch(err){setError((err as Error).message)}}
  return <section className="dashboard"><h1>Evidence search</h1><p>Search passages from verified documents you are authorized to access.</p><form onSubmit={search}><input value={query} onChange={e=>setQuery(e.target.value)} required maxLength={300} /><button className="upload-button">Search</button></form>{error&&<p role="alert">{error}</p>}{results.map((r,i)=><article className="panel" key={`${r.filename}-${i}`}><h3>{r.filename} · pages {r.start_page}–{r.end_page}</h3><p>{r.text}</p></article>)}{!results.length&&<p>No matching verified evidence.</p>}</section>
}

function ReportsPage() {
  return <section className="dashboard"><h1>Reports</h1><p>Report creation is not available yet. Reports will appear here once generated from verified evidence.</p></section>
}

function SettingsPage() {
  return <section className="dashboard"><h1>Settings</h1><p>Account session controls are available through Log out. Persistent profile and preference management is not implemented yet.</p></section>
}

export default App
