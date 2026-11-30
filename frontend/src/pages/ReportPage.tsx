import { useQuery, useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../api/client'
import { useI18n } from '../state/i18n'

export function ReportPage() {
  const { t, lang } = useI18n()
  const report = useQuery({ queryKey:['weekly'], queryFn: api.weekly })
  const [msg,setMsg]=useState(''); const [chat,setChat]=useState<{speaker:string;text:string}[]>([]); const [sid,setSid]=useState<string|undefined>()
  const m = useMutation({ mutationFn: (message:string)=>api.chat(message,sid,lang), onSuccess: (d:any)=>{
    setSid(d.session_id)
    const source = d.sources?.length ? ` · ${d.sources.join(', ')}` : ''
    setChat(c=>[...c, {speaker:'You', text:msg}, {speaker:`VyaparOS · ${String(d.language || lang).toUpperCase()}${source}`, text:d.reply}])
    setMsg('')
  } })
  return <div className="grid g2">
    <div className="panel"><div className="section-head"><div><h2>{t('weekly')}</h2><p>{t('reportDesc')}</p></div></div><pre>{JSON.stringify(report.data || {}, null, 2)}</pre></div>
    <div className="panel"><div className="section-head"><div><h2>{t('chat')}</h2><p>{t('ask')}</p></div><span className="kbd">data + app help · {lang.toUpperCase()}</span></div>
      <div style={{minHeight:220,maxHeight:320,overflow:'auto',marginBottom:12}}>{chat.map((l,i)=><div key={i} className="list-item"><div className="label muted">{l.speaker}</div><div style={{whiteSpace:'pre-wrap',marginTop:6}}>{l.text}</div></div>)}{!chat.length && <div className="muted">Ask for cash, receivables, suppliers, stock, compliance, actions, run ID, or LLM call ID.</div>}</div>
      <div className="row"><input value={msg} onChange={e=>setMsg(e.target.value)} placeholder={t('ask')} /><button className="btn" onClick={()=>msg.trim()&&m.mutate(msg)}>{t('send')}</button></div>
    </div>
  </div>
}
