import { useQuery, useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../api/client'
import { useI18n } from '../state/i18n'

export function FeedbackPage() {
  const { t } = useI18n()
  const metrics = useQuery({ queryKey:['metrics'], queryFn: api.metrics })
  const [actionId,setActionId]=useState(''); const [outcome,setOutcome]=useState('paid')
  const m = useMutation({ mutationFn: ()=>api.outcome({action_id:actionId,outcome}) })
  const mtr = metrics.data || {}
  const total = (mtr.actions_approved||0)+(mtr.actions_rejected||0)
  const accept = total ? Math.round((mtr.actions_approved/total)*100) : 0
  return <div className="grid" style={{gap:14}}>
    <div className="grid g3">
      <div className="metric"><div className="label">{t('acceptance')}</div><div className="metric-val">{accept}%</div></div>
      <div className="metric"><div className="label">{t('editRate')}</div><div className="metric-val">—</div></div>
      <div className="metric"><div className="label">{t('outcomes')}</div><div className="metric-val">{mtr.outcomes||0}</div></div>
    </div>
    <div className="panel"><div className="section-head"><div><h2>{t('outcomeTrack')}</h2><p>{t('feedbackDesc')}</p></div></div>
      <div className="grid g2"><div className="field"><label>{t('actionId')}</label><input value={actionId} onChange={e=>setActionId(e.target.value)} /></div>
      <div className="field"><label>{t('outcome')}</label><select value={outcome} onChange={e=>setOutcome(e.target.value)}><option value="paid">Paid</option><option value="ignored">Ignored</option><option value="recovered">Recovered</option></select></div></div>
      <div className="row"><button className="btn" onClick={()=>m.mutate()}>{t('save')}</button>{m.isSuccess && <span className="kbd">saved</span>}</div>
    </div>
  </div>
}
