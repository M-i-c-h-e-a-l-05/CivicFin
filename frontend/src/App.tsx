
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
  useEffect(() => {
    const navigate = (event: Event) => setActivePage((event as CustomEvent<Page>).detail)
    window.addEventListener('civicfin:navigate', navigate)
    return () => window.removeEventListener('civicfin:navigate', navigate)
  }, [])
  if (!authChecked) return <main className="auth-screen">Loading CivicFin session…</main>
  if (!authenticated) return <AuthScreen onAuth={() => setAuthenticated(true)} />
 return (
  <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark"><span>C</span><i aria-hidden="true" /></div>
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
  return <main className="auth-screen"><section className="auth-story"><div className="brand"><div className="brand-mark"><span>C</span><i aria-hidden="true" /></div><div><h2>CivicFin</h2><span>PUBLIC FINANCE, MADE CLEAR</span></div></div><div className="auth-story-copy"><div className="eyebrow">TRUST BEFORE INTELLIGENCE</div><h1>Make every financial decision with evidence in reach.</h1><p>Understand official schemes through source-verified documents, clear explanations and page-level citations.</p><div className="auth-proof"><span>01</span><div><strong>Evidence first</strong><small>Trace answers back to official publications.</small></div></div><div className="auth-proof"><span>02</span><div><strong>Uncertainty, made visible</strong><small>See when sources conflict or leave a gap.</small></div></div></div><div className="auth-story-foot">Built for people navigating India's public financial services.</div></section><form className="panel auth-panel" onSubmit={submit}><div className="eyebrow">YOUR CIVICFIN WORKSPACE</div><h1>{isRegister ? 'Create your account' : 'Welcome back'}</h1><p>{isRegister ? 'Start building a clearer view of the documents that matter.' : 'Sign in to continue your evidence-backed research.'}</p><label>Email address<input required type="email" autoComplete="email" value={email} onChange={e => setEmail(e.target.value)} /></label><label>Password<input required minLength={12} type="password" autoComplete={isRegister ? 'new-password' : 'current-password'} value={password} onChange={e => setPassword(e.target.value)} /></label>{error && <p role="alert" className="form-error">{error}</p>}<button className="upload-button">{isRegister ? 'Create account' : 'Sign in securely'} <span aria-hidden="true">→</span></button><button type="button" className="view-all" onClick={() => setIsRegister(!isRegister)}>{isRegister ? 'Already have an account? Sign in' : 'New to CivicFin? Create an account'}</button><small className="auth-security">Protected with a secure, server-managed session.</small></form></main>
}

function LiveDashboard({ stats, onUpload }: { stats: DashboardStats | null; onUpload: (file: File) => void }) {
  const metrics = [
    { label: 'Your documents', value: stats?.documents ?? '—', note: 'Across your workspace', icon: '▤', tone: 'mint' },
    { label: 'Verified evidence', value: stats?.by_status.verified ?? '—', note: 'Eligible for trusted search', icon: '✓', tone: 'blue' },
    { label: 'In review', value: stats?.by_status.quarantined ?? '—', note: 'Held safely in quarantine', icon: '◷', tone: 'amber' },
    { label: 'Official sources', value: stats?.active_sources ?? '—', note: 'Approved publishers', icon: '◎', tone: 'violet' },
  ]
  return <div className="dashboard dashboard-home">
    <section className="hero-panel">
      <div className="hero-copy"><div className="eyebrow"><span className="live-dot" /> CIVIC FINANCIAL INTELLIGENCE</div><h1>Clarity for the<br/><em>decisions that matter.</em></h1><p>Search trusted public finance documents. Understand the evidence. Know what still needs checking.</p><div className="hero-actions"><label className="upload-button"><span>＋</span> Add a document<input hidden type="file" accept="application/pdf,.pdf" onChange={e => { const file=e.target.files?.[0]; if(file) onUpload(file) }} /></label><span className="hero-hint">PDF · securely quarantined first</span></div><div className="trust-line"><span className="shield-icon">✓</span> Verified sources <b>·</b> Page-level evidence <b>·</b> Clear uncertainty</div></div>
      <div className="hero-art" aria-label="Illustration of a verified public finance document" role="img"><div className="art-sun"/><div className="art-orbit orbit-one"/><div className="art-orbit orbit-two"/><svg className="field-art" viewBox="0 0 520 340" fill="none" aria-hidden="true"><path d="M0 239c86-31 176-34 270 3 97 39 163 35 250-10v108H0V239Z" fill="#BCDCC7"/><path d="M0 269c97-36 188-34 282 8 82 36 154 30 238-13" stroke="#709C7D" strokeWidth="2"/><path d="M0 294c105-38 193-34 286 8 75 33 147 27 234-14" stroke="#709C7D" strokeWidth="2"/><path d="M0 321c105-37 196-34 290 8 73 32 146 24 230-15" stroke="#709C7D" strokeWidth="2"/><path d="M72 230c18-35 37-53 58-58-1 24-15 43-44 58m76-6c14-31 30-49 51-55 2 23-11 43-37 58m81 10c16-30 34-45 55-48 0 23-13 41-40 54m66 18c14-26 29-38 48-41 1 19-11 35-35 47" stroke="#477E61" strokeWidth="3" strokeLinecap="round"/><path d="M130 175v73m76-61v75m82-40v52m78-34v48" stroke="#477E61" strokeWidth="2"/><path d="M113 193c-3-20 4-32 18-38 10 18 7 31-8 42m56 8c-3-20 3-32 17-38 11 17 8 31-7 42m69 10c-1-19 7-30 21-34 8 18 4 31-12 39m57 12c0-18 7-28 20-32 8 17 4 29-11 38" fill="#79A987"/></svg><div className="evidence-card"><div className="evidence-card-top"><span className="doc-seal">G</span><span className="verified-pill"><i/> OFFICIAL SOURCE</span></div><div className="document-kicker">GOVERNMENT OF INDIA · SCHEME BRIEF</div><h3>PM-KISAN<br/><span>Samman Nidhi</span></h3><div className="document-rule"/><div className="document-amount">₹6,000 <small>/ year</small></div><p>For eligible landholding farmer families</p><div className="installment-row"><span>01 <b>₹2,000</b></span><span>02 <b>₹2,000</b></span><span>03 <b>₹2,000</b></span></div><a href="https://fw.pmkisan.gov.in/Documents/Revised%20Operational%20Guidelines%20-%20PM-Kisan%20Scheme.pdf#page=2" target="_blank" rel="noreferrer">Open official guidelines <span>↗</span></a></div><div className="art-caption"><span className="caption-mark">↗</span><div><strong>Real scheme. Official source.</strong><small>PM-KISAN guidelines · revised June 2019 · p. 2</small></div></div></div>
    </section>
    <div className="section-heading"><div><span className="eyebrow">YOUR WORKSPACE</span><h2>Trust, at a glance</h2></div><span className="data-note">Live account data</span></div>
    <section className="metrics-grid">{metrics.map((metric,index)=><article className={`metric-card metric-${metric.tone}`} key={metric.label} style={{animationDelay:`${index*70}ms`}}><div className="metric-top"><span>{metric.label}</span><span className="metric-icon">{metric.icon}</span></div><h2>{metric.value}</h2><div className="metric-footer">{metric.note}</div></article>)}</section>
    <section className="home-lower"><article className="panel documents-panel"><div className="panel-heading"><div><span className="eyebrow">YOUR LIBRARY</span><h3>Recently added</h3></div><button className="view-all" onClick={() => window.dispatchEvent(new CustomEvent('civicfin:navigate', {detail:'Documents'}))}>View documents <span>→</span></button></div>{stats?.recent_documents.map((doc,index)=><div className="recent-document" key={doc.id} style={{animationDelay:`${index*65}ms`}}><span className="pdf-icon">PDF</span><div className="recent-doc-main"><strong>{doc.filename}</strong><small>{new Date(doc.created_at).toLocaleDateString(undefined,{day:'numeric',month:'short',year:'numeric'})} <span>·</span> {(doc.size/1024).toFixed(0)} KB</small></div><span className={`status-pill status-${doc.status.toLowerCase()}`}>{doc.status}</span></div>)}{stats?.recent_documents.length===0&&<div className="empty-library"><div className="empty-icon">＋</div><strong>Your evidence library starts here</strong><p>Add an official document or financial PDF. New uploads stay quarantined until independently verified.</p></div>}{!stats&&<div className="skeleton-row"><i/><i/><i/></div>}</article><article className="scheme-note"><div className="scheme-note-top"><span className="note-icon">i</span><span>PUBLIC SCHEME SNAPSHOT</span></div><h3>A useful starting point.<br/><em>Not an eligibility decision.</em></h3><p>PM-KISAN provides ₹6,000 per year in three equal instalments to eligible landholding farmer families. Eligibility has exclusions, and state land records are used for identification.</p><div className="note-citation"><span>01</span><div><strong>PM-KISAN operational guidelines (June 2019 revision)</strong><small>Ministry of Agriculture & Farmers Welfare · page 2</small></div></div><a className="note-source" href="https://fw.pmkisan.gov.in/Documents/Revised%20Operational%20Guidelines%20-%20PM-Kisan%20Scheme.pdf#page=2" target="_blank" rel="noreferrer">Read the official document <span>↗</span></a><small className="snapshot-disclaimer">Reference brief from official June 2019 guidelines; not an individual eligibility decision. Check the portal for current status.</small></article></section>
  </div>
}

function LiveDocumentsPage() {
  const [documents,setDocuments] = useState<DocumentRecord[]>([]); const [error,setError] = useState('')
  const [sourceUrl,setSourceUrl] = useState('https://fw.pmkisan.gov.in/Documents/Revised%20Operational%20Guidelines%20-%20PM-Kisan%20Scheme.pdf')
  const [retrieving,setRetrieving] = useState(false)
  const [retrievalResult,setRetrievalResult] = useState<{status:string;reason:string;sha256:string;indexed:boolean;chunk_count:number}|null>(null)
  const refresh=()=>api<DocumentRecord[]>('/api/documents').then(setDocuments).catch(e=>setError(e.message))
  useEffect(()=>{void refresh()},[])
  const remove=async(id:string)=>{try{await api(`/api/documents/${encodeURIComponent(id)}`,{method:'DELETE'});await refresh()}catch(e){setError((e as Error).message)}}
  const retrieve=async(event:React.FormEvent)=>{event.preventDefault();setRetrieving(true);setError('');setRetrievalResult(null);try{const result=await api<typeof retrievalResult>('/api/documents/retrieve',{method:'POST',body:JSON.stringify({url:sourceUrl})});if(result)setRetrievalResult(result);await refresh()}catch(e){setError((e as Error).message)}finally{setRetrieving(false)}}
  return <section className="dashboard"><div className="page-intro"><div><div className="eyebrow">TRUSTED DOCUMENT LIBRARY</div><h1>Documents</h1><p>Retrieve from an approved publisher or upload a PDF. Uploads stay quarantined until independently verified.</p></div></div><div className="document-actions-grid"><form className="panel source-retrieve" onSubmit={retrieve}><div className="action-icon official-icon">↗</div><div className="eyebrow">OFFICIAL SOURCE</div><h2>Retrieve a government document</h2><p>CivicFin validates the publisher, URL and download before extraction and indexing.</p><label>Official PDF URL<input type="url" required value={sourceUrl} onChange={e=>setSourceUrl(e.target.value)} /></label><button className="upload-button" disabled={retrieving}>{retrieving?'Verifying source…':'Retrieve & verify'} <span>→</span></button></form><div className="panel upload-drop"><div className="action-icon">↑</div><div className="eyebrow">YOUR DOCUMENT</div><h2>Upload a financial PDF</h2><p>New uploads are stored in quarantine. A filename or government logo does not establish authenticity.</p><label className="upload-button">Choose PDF<input hidden type="file" accept="application/pdf,.pdf" onChange={async e=>{const file=e.target.files?.[0];if(!file)return;setError('');try{await uploadDocument(file);await refresh()}catch(err){setError((err as Error).message)}e.currentTarget.value=''}} /></label></div></div>{retrievalResult&&<div className="panel retrieval-result" role="status"><div className="result-status"><span>✓</span><div><strong>Official retrieval finished</strong><small>{retrievalResult.status} · {retrievalResult.reason}</small></div></div><div className="result-facts"><span><small>SHA-256</small><code>{retrievalResult.sha256}</code></span><span><small>Extracted chunks</small><b>{retrievalResult.chunk_count}</b></span><span><small>Semantic index</small><b>{retrievalResult.indexed?'Ready':'Not available yet'}</b></span></div>{!retrievalResult.indexed&&<p>Document verification completed, but indexing did not. Check the backend model/index configuration before presenting assistant search.</p>}</div>}{error&&<div role="alert" className="demo-notice">{error}</div>}<div className="section-heading"><div><span className="eyebrow">YOUR LIBRARY</span><h2>Documents and verification status</h2></div><span className="data-note">Live account data</span></div>{documents.map(d=><div className="panel document-list-row" key={d.id}><span className="pdf-icon">PDF</span><div className="recent-doc-main"><strong>{d.filename}</strong><small>{new Date(d.created_at).toLocaleDateString()} · SHA-256 {d.sha256.slice(0,16)}…</small></div><span className={`status-pill status-${d.status.toLowerCase()}`}>{d.status}</span><button type="button" onClick={()=>downloadDocument(d.id,d.filename).catch(e=>setError(e.message))}>Download</button><button type="button" onClick={()=>remove(d.id)}>Delete</button></div>)}{documents.length===0&&<div className="panel empty-library"><div className="empty-icon">＋</div><strong>No documents in this account yet</strong><p>Retrieve the official PM-KISAN guideline above to start the evidence demo.</p></div>}</section>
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
