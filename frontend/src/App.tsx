import { useState } from 'react'
import { I18nProvider, useI18n } from './state/i18n'
import { UploadPage } from './pages/UploadPage'
import { IntakeReviewPage } from './pages/IntakeReviewPage'
import { DashboardPage } from './pages/DashboardPage'
import { ApprovalInboxPage } from './pages/ApprovalInboxPage'
import { LlmAuditPage } from './pages/LlmAuditPage'
import { LiveRunTracePage } from './pages/LiveRunTracePage'
import { FeedbackPage } from './pages/FeedbackPage'
import { ReportPage } from './pages/ReportPage'

const pages = ['upload','intake','dashboard','inbox','audit','trace','feedback','report'] as const
type Page = typeof pages[number]

function Shell() {
  const { t, lang, toggle } = useI18n()
  const [page, setPage] = useState<Page>('dashboard')
  const labels: Record<Page,string> = { upload:t('upload'), intake:t('intake'), dashboard:t('dashboard'), inbox:t('inbox'), audit:t('audit'), trace:t('trace'), feedback:t('feedback'), report:t('report') }
  const descs: Record<Page,string> = { upload:t('uploadDesc'), intake:t('intakeDesc'), dashboard:t('dashboardDesc'), inbox:t('inboxDesc'), audit:t('auditDesc'), trace:t('traceDesc'), feedback:t('feedbackDesc'), report:t('reportDesc') }
  return <div className="shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-mark">V</div><div><h1>{t('brand')}</h1><p>{t('year')}</p></div></div>
      <nav className="nav">{pages.map((p,i) => <button key={p} className={p===page?'active':''} onClick={()=>setPage(p)}><span>{labels[p]}</span><span className="idx">0{i+1}</span></button>)}</nav>
      <div className="side-foot"><div className="muted">{t('secure')}</div><div style={{fontSize:'.85rem',marginTop:4}}>Local-first. HITL enforced.</div><button className="lang" onClick={toggle}>{lang==='en'?'हिंदी / English':'English / हिंदी'}</button></div>
    </aside>
    <main className="main">
      <section className="hero">
        <div><div className="pill live">{t('live')} · MSME AI</div><h2>{labels[page]}</h2><p>{descs[page]}</p></div>
        <div className="pills"><span className="pill">{t('tagline')}</span><span className="pill">Privacy Gateway</span><span className="pill">HITL Actions</span></div>
      </section>
      {page==='upload' && <UploadPage />}
      {page==='intake' && <IntakeReviewPage />}
      {page==='dashboard' && <DashboardPage />}
      {page==='inbox' && <ApprovalInboxPage />}
      {page==='audit' && <LlmAuditPage />}
      {page==='trace' && <LiveRunTracePage />}
      {page==='feedback' && <FeedbackPage />}
      {page==='report' && <ReportPage />}
    </main>
  </div>
}

export default function App() { return <I18nProvider><Shell /></I18nProvider> }
