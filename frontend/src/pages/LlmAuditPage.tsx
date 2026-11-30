import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import { useI18n } from '../state/i18n'

export function LlmAuditPage() {
  const { t } = useI18n()
  const [id, setId] = useState('')
  const q = useQuery({ queryKey:['llm',id], queryFn: ()=>api.llmCall(id), enabled: !!id })
  return <div className="panel"><div className="section-head"><div><h2>{t('audit')}</h2><p>{t('auditDesc')}</p></div></div>
    <div className="field"><label>{t('llmId')}</label><div className="row"><input value={id} onChange={e=>setId(e.target.value)} placeholder="llm_call_id" /><button className="btn ghost" onClick={()=>q.refetch()}>{t('load')}</button></div></div>
    {q.data && <div className="grid g2" style={{marginTop:14}}>
      <div className="list-item"><div className="label muted">Provider</div><div style={{fontSize:'1.2rem',marginTop:4}}>{q.data.provider} / {q.data.model}</div><div className="muted" style={{marginTop:8}}>{q.data.task_type} · {q.data.agent_name}</div></div>
      <div className="list-item"><div className="label muted">{t('legend')}</div><div style={{marginTop:6}}>{t('legendText')}</div></div>
      <div><label className="muted">{t('maskedPrompt')}</label><pre>{q.data.masked_prompt}</pre></div>
      <div><label className="muted">{t('reply')}</label><pre>{q.data.masked_reply}</pre></div>
    </div>}
  </div>
}
