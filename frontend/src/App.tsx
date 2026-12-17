
import { useState } from 'react'
import './App.css'
const navigation = [
  { icon: '▦', label: 'Dashboard' },
  { icon: '▤', label: 'Documents' },
  { icon: '◈', label: 'Source Verification' },
  { icon: '▥', label: 'Analysis' },
  { icon: '▧', label: 'Reports' },
  { icon: '✦', label: 'AI Assistant' },
]

const documents = [
  { name: 'Union Budget 2026–27', type: 'Budget Report', date: '17 Dec 2026', status: 'Verified' },
  { name: 'Ministry of Finance Annual Report', type: 'Annual Report', date: '15 Dec 2026', status: 'Verified' },
  { name: 'Infrastructure Expenditure Report', type: 'Expenditure', date: '12 Dec 2026', status: 'Pending' },
  { name: 'Public Sector Allocation Review', type: 'Financial Review', date: '10 Dec 2026', status: 'Verified' },
]

type Page =
  | 'Dashboard'
  | 'Documents'
  | 'Source Verification'
  | 'Analysis'
  | 'AI Assistant'
  | 'Settings'

function App() {
  const [activePage, setActivePage] = useState<Page>('Dashboard')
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

      {item.label === 'Documents' && (
        <span className="nav-count">4</span>
      )}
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
              <strong>Workspace Admin</strong>
              <span>Administrator</span>
            </div>
            <span className="profile-menu">···</span>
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
        {activePage === 'Documents' ? (
  <DocumentsPage />
) : activePage === 'Source Verification' ? (
  <SourceVerificationPage />
) : activePage === 'Analysis' ? (
  <AnalysisPage />
) : activePage === 'Reports' ? (
  <ReportsPage />
) : activePage === 'AI Assistant' ? (
  <AIAssistantPage />
) : activePage === 'Settings' ? (
  <SettingsPage />
) : (
  <div className="dashboard">
          <section className="welcome-section">
            <div>
              <div className="eyebrow">CIVIC FINANCIAL INTELLIGENCE</div>
              <h1>Financial Overview</h1>
              <p>Understand public spending. Verify government sources. Follow the money.</p>
            </div>
            <button className="upload-button">
              <span>＋</span> Upload Document
            </button>
          </section>

          <div className="demo-notice">
            <span className="notice-dot" />
            DEMO DASHBOARD · Sample figures shown until backend integration is complete.
          </div>

          <section className="metrics-grid">
            <div className="metric-card">
              <div className="metric-top">
                <span>Total Documents</span>
                <span className="metric-icon blue">▤</span>
              </div>
              <h2>128</h2>
              <div className="metric-footer">
                <span className="positive">↑ 12%</span>
                <span> compared to last month</span>
              </div>
            </div>

            <div className="metric-card">
              <div className="metric-top">
                <span>Verified Sources</span>
                <span className="metric-icon green">✓</span>
              </div>
              <h2>96</h2>
              <div className="metric-footer">
                <span className="positive">75%</span>
                <span> of total documents</span>
              </div>
            </div>

            <div className="metric-card">
              <div className="metric-top">
                <span>Under Analysis</span>
                <span className="metric-icon purple">◈</span>
              </div>
              <h2>18</h2>
              <div className="metric-footer">
                <span>12 completed this week</span>
              </div>
            </div>

            <div className="metric-card">
              <div className="metric-top">
                <span>Pending Review</span>
                <span className="metric-icon orange">◷</span>
              </div>
              <h2>14</h2>
              <div className="metric-footer">
                <span className="pending-text">Requires attention</span>
              </div>
            </div>
          </section>

          <section className="content-grid">
            <div className="panel spending-panel">
              <div className="panel-heading">
                <div>
                  <h3>Public Expenditure</h3>
                  <p>Illustrative allocation overview</p>
                </div>
                <select aria-label="Select financial year" defaultValue="2026-27">
                  <option value="2026-27">2026–27</option>
                  <option value="2025-26">2025–26</option>
                </select>
              </div>

              <div className="spending-total">
                <h2>₹ 48,500 Cr</h2>
                <span>Illustrative total allocation</span>
              </div>

              <div className="chart">
                <div className="chart-y-labels">
                  <span>15k</span>
                  <span>10k</span>
                  <span>5k</span>
                  <span>0</span>
                </div>
                <div className="chart-main">
                  <div className="chart-gridlines">
                    <span /><span /><span /><span />
                  </div>
                  <div className="chart-bars">
                    {[55, 72, 44, 90, 65, 78, 52, 84, 61, 95, 70, 87].map((height, i) => (
                      <div className="bar-column" key={i}>
                        <div className="bar" style={{ height: `${height}%` }} />
                        <span>{['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][i]}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
              <div className="chart-footnote">
                <span className="legend-dot" /> Illustrative monthly allocation
              </div>
            </div>

            <div className="panel verification-panel">
              <div className="panel-heading">
                <div>
                  <h3>Source Verification</h3>
                  <p>Document authenticity overview</p>
                </div>
                <span className="small-arrow">↗</span>
              </div>

              <div className="verification-visual">
                <div className="donut">
                  <div className="donut-inner">
                    <strong>75%</strong>
                    <span>Verified</span>
                  </div>
                </div>
              </div>

              <div className="verification-legend">
                <div><span className="legend-dot verified-dot" /> Verified <strong>96</strong></div>
                <div><span className="legend-dot pending-dot" /> Pending <strong>18</strong></div>
                <div><span className="legend-dot unverified-dot" /> Unverified <strong>14</strong></div>
              </div>
            </div>
          </section>

          <section className="panel documents-panel">
            <div className="panel-heading documents-heading">
              <div>
                <h3>Recent Documents</h3>
                <p>Recently added government financial documents</p>
              </div>
              <a href="#" className="view-all">View all documents →</a>
            </div>

            <div className="document-table">
              <div className="table-row table-header">
                <span>DOCUMENT NAME</span>
                <span>CATEGORY</span>
                <span>DATE ADDED</span>
                <span>STATUS</span>
              </div>

              {documents.map((doc) => (
                <div className="table-row" key={doc.name}>
                  <span className="document-name">
                    <span className="pdf-icon">PDF</span>
                    {doc.name}
                  </span>
                  <span className="category">{doc.type}</span>
                  <span className="date">{doc.date}</span>
                  <span>
                    <span className={`status ${doc.status.toLowerCase()}`}>
                      <span /> {doc.status}
                    </span>
                  </span>
                </div>
              ))}
            </div>
          </section>

          <footer className="footer">
            <span>© 2026 CivicFin · Building financial transparency.</span>
            <span>Transparency starts with verified information.</span>
          </footer>
          </div>
)}
      </main>
    </div>
  )
}


function DocumentsPage() {
  const [searchTerm, setSearchTerm] = useState('')
  const [filter, setFilter] = useState('All')

  const sampleDocuments = [
    {
      name: 'Union Budget 2026–27',
      department: 'Ministry of Finance',
      category: 'Budget Report',
      date: '17 Dec 2026',
      verification: 'Verified',
      ingestion: 'Completed',
    },
    {
      name: 'Ministry of Finance Annual Report',
      department: 'Ministry of Finance',
      category: 'Annual Report',
      date: '15 Dec 2026',
      verification: 'Verified',
      ingestion: 'Completed',
    },
    {
      name: 'Infrastructure Expenditure Report',
      department: 'Ministry of Infrastructure',
      category: 'Expenditure',
      date: '12 Dec 2026',
      verification: 'Pending',
      ingestion: 'Processing',
    },
    {
      name: 'Public Sector Allocation Review',
      department: 'Public Sector',
      category: 'Financial Review',
      date: '10 Dec 2026',
      verification: 'Verified',
      ingestion: 'Completed',
    },
  ]

  const filteredDocuments = sampleDocuments.filter((doc) => {
    const matchesSearch =
      doc.name.toLowerCase().includes(searchTerm.toLowerCase()) ||
      doc.department.toLowerCase().includes(searchTerm.toLowerCase())

    const matchesFilter =
      filter === 'All' || doc.verification === filter

    return matchesSearch && matchesFilter
  })

  return (
    <div className="dashboard">
      <section className="welcome-section">
        <div>
          <div className="eyebrow">DOCUMENT MANAGEMENT</div>
          <h1>Government Documents</h1>
          <p>Browse, search and monitor government financial documents.</p>
        </div>
      </section>

      <div className="demo-notice">
        <span className="notice-dot" />
        DEMO DATA · Document records are illustrative until backend integration.
      </div>

      <section className="metrics-grid">
        <div className="metric-card">
          <div className="metric-top">
            <span>Total Documents</span>
            <span className="metric-icon blue">▤</span>
          </div>
          <h2>{sampleDocuments.length}</h2>
          <div className="metric-footer">Sample records</div>
        </div>

        <div className="metric-card">
          <div className="metric-top">
            <span>Verified</span>
            <span className="metric-icon green">✓</span>
          </div>
          <h2>{sampleDocuments.filter(d => d.verification === 'Verified').length}</h2>
          <div className="metric-footer">Sample records</div>
        </div>

        <div className="metric-card">
          <div className="metric-top">
            <span>Pending Verification</span>
            <span className="metric-icon orange">◷</span>
          </div>
          <h2>{sampleDocuments.filter(d => d.verification === 'Pending').length}</h2>
          <div className="metric-footer">Sample records</div>
        </div>
      </section>

      <section className="panel documents-panel">
        <div className="panel-heading documents-heading">
          <div>
            <h3>Document Repository</h3>
            <p>Search and filter available sample records.</p>
          </div>
        </div>

        <div className="document-controls">
          <input
            className="document-search"
            placeholder="Search document or department..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
          />

          <select
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            aria-label="Filter by verification status"
          >
            <option value="All">All statuses</option>
            <option value="Verified">Verified</option>
            <option value="Pending">Pending</option>
          </select>
        </div>

        <div className="document-table">
          <div className="table-row table-header">
            <span>DOCUMENT</span>
            <span>CATEGORY</span>
            <span>DATE ADDED</span>
            <span>VERIFICATION</span>
            <span>INGESTION</span>
          </div>

          {filteredDocuments.map((doc) => (
            <div className="table-row" key={doc.name}>
              <span className="document-name">
                <span className="pdf-icon">PDF</span>
                <span>
                  <strong>{doc.name}</strong>
                  <small>{doc.department}</small>
                </span>
              </span>
              <span className="category">{doc.category}</span>
              <span className="date">{doc.date}</span>
              <span>
                <span className={`status ${doc.verification.toLowerCase()}`}>
                  <span /> {doc.verification}
                </span>
              </span>
              <span>{doc.ingestion}</span>
            </div>
          ))}

          {filteredDocuments.length === 0 && (
            <p className="empty-documents">
              No matching documents found.
            </p>
          )}
        </div>
      </section>
    </div>
  )
}

function SourceVerificationPage() {
  const sources = [
    {
      name: 'Union Budget 2026–27',
      source: 'Government financial portal',
      url: 'Official source URL pending integration',
      verification: 'Verified',
      download: 'Completed',
    },
    {
      name: 'Infrastructure Expenditure Report',
      source: 'Government department portal',
      url: 'Official source URL pending integration',
      verification: 'Pending',
      download: 'Not started',
    },
    {
      name: 'Public Sector Allocation Review',
      source: 'Government financial portal',
      url: 'Official source URL pending integration',
      verification: 'Failed',
      download: 'Blocked',
    },
  ]

  return (
    <div className="dashboard">
      <section className="welcome-section">
        <div>
          <div className="eyebrow">SOURCE AUTHENTICITY & SECURITY</div>
          <h1>Source Verification</h1>
          <p>
            Monitor government source validation and secure document retrieval.
          </p>
        </div>
      </section>

      <div className="demo-notice">
        <span className="notice-dot" />
        DEMO DATA · Verification results are illustrative, not live backend results.
      </div>

      <section className="metrics-grid">
        <div className="metric-card">
          <div className="metric-top">
            <span>Verified Sources</span>
            <span className="metric-icon green">✓</span>
          </div>
          <h2>1</h2>
          <div className="metric-footer">Illustrative records</div>
        </div>

        <div className="metric-card">
          <div className="metric-top">
            <span>Pending Review</span>
            <span className="metric-icon orange">◷</span>
          </div>
          <h2>1</h2>
          <div className="metric-footer">Illustrative records</div>
        </div>

        <div className="metric-card">
          <div className="metric-top">
            <span>Blocked Sources</span>
            <span className="metric-icon purple">!</span>
          </div>
          <h2>1</h2>
          <div className="metric-footer">Illustrative records</div>
        </div>
      </section>

      <section className="panel documents-panel">
        <div className="panel-heading documents-heading">
          <div>
            <h3>Government Source Registry</h3>
            <p>Illustrative source verification records</p>
          </div>
        </div>

        <div className="document-table">
          <div className="table-row table-header">
            <span>DOCUMENT / SOURCE</span>
            <span>VERIFICATION</span>
            <span>SECURE DOWNLOAD</span>
          </div>

          {sources.map((source) => (
            <div className="table-row" key={source.name}>
              <span className="document-name">
                <span className="pdf-icon">PDF</span>
                <span>
                  <strong>{source.name}</strong>
                  <small>{source.source}</small>
                  <small>{source.url}</small>
                </span>
              </span>

              <span>
                <span className={`status ${
                  source.verification.toLowerCase()
                }`}>
                  <span />
                  {source.verification}
                </span>
              </span>

              <span>{source.download}</span>
            </div>
          ))}
        </div>
      </section>

      <section className="panel">
        <div className="panel-heading">
          <div>
            <h3>Security Pipeline</h3>
            <p>Stages planned for backend integration</p>
          </div>
        </div>

        <div className="verification-legend">
          <div>01. Source URL validation</div>
          <div>02. SSRF protection checks</div>
          <div>03. PDF download validation</div>
          <div>04. Secure document storage</div>
          <div>05. Verification and ingestion</div>
        </div>
      </section>
    </div>
  )
}


function AnalysisPage() {
  const departments = [
    { name: 'Infrastructure', budget: 85, actual: 72 },
    { name: 'Education', budget: 70, actual: 58 },
    { name: 'Healthcare', budget: 65, actual: 61 },
    { name: 'Agriculture', budget: 55, actual: 42 },
    { name: 'Rural Development', budget: 45, actual: 36 },
  ]

  return (
    <div className="dashboard">
      <div className="page-heading">
        <div>
          <h1>Financial Analysis</h1>
          <p>Explore government budget allocation and expenditure.</p>
        </div>
        <span className="demo-badge">DEMO DATA</span>
      </div>

      <div className="stats-grid">
        <div className="stat-card">
          <p>Total Budget</p>
          <h2>₹3,20,000 Cr</h2>
          <span>Illustrative allocation</span>
        </div>
        <div className="stat-card">
          <p>Total Expenditure</p>
          <h2>₹2,69,500 Cr</h2>
          <span>Illustrative spending</span>
        </div>
        <div className="stat-card">
          <p>Utilisation Rate</p>
          <h2>84.2%</h2>
          <span>Budget utilisation</span>
        </div>
        <div className="stat-card">
          <p>Remaining Budget</p>
          <h2>₹50,500 Cr</h2>
          <span>Unspent allocation</span>
        </div>
      </div>

      <div className="content-card analysis-card">
        <div className="section-heading">
          <div>
            <h2>Department-wise Expenditure</h2>
            <p>Budget allocation compared with expenditure</p>
          </div>
        </div>

        <div className="analysis-legend">
          <span><i className="legend-budget" /> Budget</span>
          <span><i className="legend-actual" /> Expenditure</span>
        </div>

        <div className="department-chart">
          {departments.map((department) => (
            <div className="department-row" key={department.name}>
              <div className="department-label">
                {department.name}
              </div>
              <div className="department-bars">
                <div className="bar-track">
                  <div
                    className="bar budget-bar"
                    style={{ width: `${department.budget}%` }}
                  />
                </div>
                <div className="bar-track">
                  <div
                    className="bar actual-bar"
                    style={{ width: `${department.actual}%` }}
                  />
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="content-card">
        <h2>Key Financial Insights</h2>
        <div className="insight-list">
          <div className="insight-item">
            <span className="insight-icon">↗</span>
            <div>
              <h3>High Budget Utilisation</h3>
              <p>Healthcare shows relatively high expenditure against its allocation.</p>
            </div>
          </div>
          <div className="insight-item">
            <span className="insight-icon">◈</span>
            <div>
              <h3>Infrastructure Allocation</h3>
              <p>Infrastructure has the largest illustrative budget allocation.</p>
            </div>
          </div>
          <div className="insight-item">
            <span className="insight-icon">◎</span>
            <div>
              <h3>Unspent Allocation</h3>
              <p>Some departments have remaining funds that may require further review.</p>
            </div>
          </div>
        </div>
      </div>

      <p className="demo-notice">
        These figures and insights are illustrative demo data, not verified
        government financial records or live backend analysis.
      </p>
    </div>
  )
}

function ReportsPage() {
  const reports = [
    {
      id: 'RPT-001',
      name: 'Annual Budget Overview',
      category: 'Budget',
      period: '2025–26',
      status: 'Verified',
    },
    {
      id: 'RPT-002',
      name: 'Infrastructure Expenditure Report',
      category: 'Expenditure',
      period: '2025–26',
      status: 'Pending',
    },
    {
      id: 'RPT-003',
      name: 'Department Allocation Summary',
      category: 'Allocation',
      period: '2025–26',
      status: 'Verified',
    },
    {
      id: 'RPT-004',
      name: 'Public Sector Financial Review',
      category: 'Financial Review',
      period: '2024–25',
      status: 'Processing',
    },
  ]

  const [filter, setFilter] = useState('All')

  const filteredReports = reports.filter((report) => {
    return filter === 'All' || report.status === filter
  })

  return (
    <div className="dashboard">
      <div className="page-heading">
        <div>
          <h1>Financial Reports</h1>
          <p>Browse and track government financial reports.</p>
        </div>
        <span className="demo-badge">DEMO DATA</span>
      </div>

      <div className="stats-grid">
        <div className="stat-card">
          <p>Total Reports</p>
          <h2>04</h2>
          <span>Illustrative records</span>
        </div>
        <div className="stat-card">
          <p>Verified Reports</p>
          <h2>02</h2>
          <span>Demo verification status</span>
        </div>
        <div className="stat-card">
          <p>Pending Reports</p>
          <h2>01</h2>
          <span>Awaiting review</span>
        </div>
        <div className="stat-card">
          <p>Processing</p>
          <h2>01</h2>
          <span>Under preparation</span>
        </div>
      </div>

      <div className="content-card">
        <div className="section-heading">
          <div>
            <h2>Available Reports</h2>
            <p>Financial transparency and analysis records</p>
          </div>
        </div>

        <div className="document-controls">
          <select
            value={filter}
            onChange={(event) => setFilter(event.target.value)}
          >
            <option value="All">All Reports</option>
            <option value="Verified">Verified</option>
            <option value="Pending">Pending</option>
            <option value="Processing">Processing</option>
          </select>
        </div>

        <div className="table-container">
          <table>
            <thead>
              <tr>
                <th>Report ID</th>
                <th>Report Name</th>
                <th>Category</th>
                <th>Period</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {filteredReports.map((report) => (
                <tr key={report.id}>
                  <td>{report.id}</td>
                  <td>{report.name}</td>
                  <td>{report.category}</td>
                  <td>{report.period}</td>
                  <td>
                    <span className={`status-badge ${
                      report.status === 'Verified'
                        ? 'verified'
                        : report.status === 'Pending'
                        ? 'pending'
                        : 'processing'
                    }`}>
                      {report.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          {filteredReports.length === 0 && (
            <p className="empty-documents">No reports found.</p>
          )}
        </div>
      </div>

      <p className="demo-notice">
        These are illustrative report records. Actual report generation
        and downloads will be connected after backend integration.
      </p>
    </div>
  )
}


function AIAssistantPage() {
  const [message, setMessage] = useState('')
  const [messages, setMessages] = useState<
    { question: string; answer: string }[]
  >([])

  const suggestions = [
    'Explain government budget allocation.',
    'How does source verification work?',
    'What is budget utilisation?',
    'Why is financial transparency important?',
  ]

  function sendMessage(text: string) {
    const question = text.trim()
    if (!question) return

    setMessages((previous) => [
      ...previous,
      {
        question,
        answer:
          'This is a demonstration response. CivicFin AI will provide evidence-based financial explanations using verified government documents once the AI backend is integrated.',
      },
    ])

    setMessage('')
  }

  return (
    <div className="dashboard">
      <div className="page-heading">
        <div>
          <h1>CivicFin AI Assistant</h1>
          <p>Your assistant for understanding public financial information.</p>
        </div>
        <span className="demo-badge">DEMO MODE</span>
      </div>

      <div className="content-card ai-chat-card">
        <div className="ai-welcome">
          <div className="ai-avatar">✦</div>
          <h2>Hello! How can I help you?</h2>
          <p>
            Ask questions about government budgets, expenditure,
            financial reports, and source verification.
          </p>
        </div>

        {messages.length === 0 && (
          <div className="suggestion-section">
            <h3>Suggested Questions</h3>
            <div className="suggestion-list">
              {suggestions.map((suggestion) => (
                <button
                  type="button"
                  className="suggestion-button"
                  key={suggestion}
                  onClick={() => sendMessage(suggestion)}
                >
                  {suggestion} <span>→</span>
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="chat-messages">
          {messages.map((item, index) => (
            <div className="chat-exchange" key={index}>
              <div className="user-message">
                <strong>You</strong>
                <p>{item.question}</p>
              </div>
              <div className="assistant-message">
                <strong>✦ CivicFin Assistant</strong>
                <p>{item.answer}</p>
              </div>
            </div>
          ))}
        </div>

        <form
          className="ai-input-area"
          onSubmit={(event) => {
            event.preventDefault()
            sendMessage(message)
          }}
        >
          <input
            type="text"
            value={message}
            onChange={(event) => setMessage(event.target.value)}
            placeholder="Ask CivicFin anything..."
          />
          <button type="submit" disabled={!message.trim()}>
            Send ↗
          </button>
        </form>

        <p className="ai-demo-note">
          Demo mode: Responses are illustrative and are not generated
          by a connected AI model or verified financial records.
        </p>
      </div>
    </div>
  )
}

function SettingsPage() {
  const [notifications, setNotifications] = useState(true)
  const [compactView, setCompactView] = useState(false)

  return (
    <div className="dashboard">
      <div className="page-heading">
        <div>
          <h1>Settings</h1>
          <p>Manage your CivicFin application preferences.</p>
        </div>
        <span className="demo-badge">DEMO MODE</span>
      </div>

      <div className="content-card settings-card">
        <h2>Application Preferences</h2>
        <p>Customize how CivicFin appears and behaves.</p>

        <div className="settings-option">
          <div>
            <h3>Notifications</h3>
            <p>Enable notifications for document and verification updates.</p>
          </div>
          <label className="settings-toggle">
            <input
              type="checkbox"
              checked={notifications}
              onChange={(event) => setNotifications(event.target.checked)}
            />
            <span>{notifications ? 'Enabled' : 'Disabled'}</span>
          </label>
        </div>

        <div className="settings-option">
          <div>
            <h3>Compact View</h3>
            <p>Preference for a more compact interface.</p>
          </div>
          <label className="settings-toggle">
            <input
              type="checkbox"
              checked={compactView}
              onChange={(event) => setCompactView(event.target.checked)}
            />
            <span>{compactView ? 'Enabled' : 'Disabled'}</span>
          </label>
        </div>
      </div>

      <div className="content-card settings-card">
        <h2>Platform Information</h2>

        <div className="settings-info">
          <span>Application</span>
          <strong>CivicFin</strong>
        </div>
        <div className="settings-info">
          <span>Platform</span>
          <strong>Government Financial Transparency</strong>
        </div>
        <div className="settings-info">
          <span>Version</span>
          <strong>1.0.0 (Development)</strong>
        </div>
        <div className="settings-info">
          <span>Environment</span>
          <strong>Development / Demo</strong>
        </div>
      </div>

      <p className="demo-notice">
        Settings are currently local to this browser session.
        User accounts and persistent preferences will require backend integration.
      </p>
    </div>
  )
}

export default App
