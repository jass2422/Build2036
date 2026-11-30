import { useState } from 'react'
import type { Action, Decision } from '../api/types'
import { useI18n } from '../state/i18n'

export function ActionCard({ action, onDecision }: { action: Action; onDecision: (id: string, d: Decision, edited?: string, reason?: string) => void }) {
  const { t } = useI18n()
  const [draft, setDraft] = useState(action.draft_message || '')
  const [reason, setReason] = useState('')
  return <div className="panel" style={{marginBottom:14}}>
    <div className="section-head"><div><h2 style={{fontSize:'1.3rem'}}>{action.title}</h2><p><span className="kbd">{action.action_type}</span></p></div><div className="pill">Score {action.priority_score?.toFixed?.(2) ?? action.priority_score}</div></div>
    <div className="grid g3">
      <div className="metric"><div className="label">{t('impact')}</div><div className="metric-val">₹{action.rupee_impact}</div></div>
      <div className="metric"><div className="label">{t('reason')}</div><div style={{marginTop:8}}>{action.reason}</div></div>
      <div className="metric"><div className="label">{t('rule')}</div><div style={{marginTop:8}}>{action.rule_cited || '—'}</div></div>
    </div>
    <div className="field" style={{marginTop:14}}><label>{t('draft')}</label><textarea value={draft} onChange={e=>setDraft(e.target.value)} rows={4} /></div>
    <div className="field"><label>{t('reason')}</label><input value={reason} onChange={e=>setReason(e.target.value)} /></div>
    <div className="row">
      <button className="btn" onClick={()=>onDecision(action.id,'approve',draft,reason)}>{t('approve')}</button>
      <button className="btn ghost" onClick={()=>onDecision(action.id,'edit',draft,reason)}>{t('edit')}</button>
      <button className="btn danger" onClick={()=>onDecision(action.id,'reject',draft,reason)}>{t('reject')}</button>
    </div>
  </div>
}
