import { useMemo, useState } from 'react'
import { api } from '../api/client'
import { useI18n } from '../state/i18n'

const AGENTS = ['Data Intelligence Agent','Business Analyst Agent','Finance Agent','Inventory Agent','Compliance Agent','Procurement Agent','Execution Agent']

export function LiveRunTracePage() {
  const { t } = useI18n()
  const [runId, setRunId] = useState('')
  const [events, setEvents] = useState<any[]>([])
  const [brain, setBrain] = useState<any>(null)
  const start = () => {
    setEvents([]); setBrain(null)
    const es = new EventSource(api.streamUrl(runId))
    es.addEventListener('step', e => setEvents(prev=>[...prev, JSON.parse((e as MessageEvent).data)]))
    es.addEventListener('done', e => { const d = JSON.parse((e as MessageEvent).data); setBrain(d.brain || d); es.close() })
    es.onerror = () => es.close()
  }
  const status = useMemo(() => {
    const m: Record<string,string> = {}; AGENTS.forEach(a => m[a]='waiting')
    events.forEach(e => { if (e.agent) m[e.agent] = e.status === 'done' ? 'done' : 'running' })
    return m
  }, [events])
  return <div className="grid g2">
    <div className="panel"><div className="section-head"><div><h2>{t('trace')}</h2><p>{t('traceDesc')}</p></div><span className="kbd">SSE</span></div>
      <div className="field"><label>{t('runId')}</label><div className="row"><input value={runId} onChange={e=>setRunId(e.target.value)} placeholder="run_id" /><button className="btn" onClick={start}>{t('stream')}</button></div></div>
      <div className="grid g2">{AGENTS.map(a => <div key={a} className="panel" style={{padding:12}}><div className="row" style={{justifyContent:'space-between'}}><strong style={{fontSize:'.85rem'}}>{a}</strong><span className="pill">{status[a]}</span></div></div>)}</div>
      <pre style={{marginTop:12}}>{events.map(e=>`${e.agent || e.step}: ${e.message || e.status}`).join('\n') || '// waiting for stream events'}</pre>
    </div>
    <div className="panel"><div className="section-head"><div><h2>Brain Used</h2><p>Documents, tables, agents used for the run.</p></div></div><pre>{brain ? JSON.stringify(brain, null, 2) : '{\n  "status": "waiting for run completion"\n}'}</pre></div>
  </div>
}
