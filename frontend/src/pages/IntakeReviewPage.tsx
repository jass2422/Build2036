import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import { useState } from 'react'
import { useI18n } from '../state/i18n'

export function IntakeReviewPage() {
  const { t } = useI18n()
  const qc = useQueryClient()
  const q = useQuery({ queryKey:['intake'], queryFn: api.intakeReview })
  const m = useMutation({ mutationFn: api.intakeConfirm, onSuccess: ()=>qc.invalidateQueries({queryKey:['intake']}) })
  return <div className="panel"><div className="section-head"><div><h2>{t('intake')}</h2><p>{t('intakeDesc')}</p></div><span className="pill">{q.data?.length || 0} {t('pending')}</span></div>
    {q.data?.map(item => <Row key={item.id} item={item} onConfirm={()=>m.mutate(item.id)} />)}
    {!q.data?.length && <div className="muted">{t('noPending')}</div>}
  </div>
}
function Row({item,onConfirm}:{item:any;onConfirm:()=>void}) {
  const { t } = useI18n()
  const [text,setText]=useState(item.extraction_json)
  let parsed:any={}; try{parsed=JSON.parse(text)}catch{}
  return <div className="list-item"><div className="row" style={{justifyContent:'space-between'}}><strong>{item.source_file||item.id}</strong><span className="kbd">{t('confidence')} {item.confidence}</span></div>
    <div className="field" style={{marginTop:10}}><label>{t('editJson')}</label><textarea rows={6} value={text} onChange={e=>setText(e.target.value)} /></div>
    <div className="muted">{t('invoice')}: {parsed.invoice_no || '—'} · {t('amount')}: ₹{parsed.amount ?? '—'}</div>
    <div className="row" style={{marginTop:10}}><button className="btn" onClick={onConfirm}>{t('confirm')}</button></div></div>
}
