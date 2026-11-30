import { useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import { useI18n } from '../state/i18n'

const AGENTS = ['Finance Agent','Inventory Agent','Procurement Agent','Data Intelligence Agent','Business Analyst Agent','Execution Agent']

export function UploadPage() {
  const { t } = useI18n()
  const qc = useQueryClient()
  const [msg, setMsg] = useState('')
  const [docFile, setDocFile] = useState<File | null>(null)
  const [xlsFile, setXlsFile] = useState<File | null>(null)
  const [runId, setRunId] = useState('')
  const [events, setEvents] = useState<any[]>([])
  const [brain, setBrain] = useState<any>(null)
  const [showAgents, setShowAgents] = useState(false)
  const metrics = useQuery({ queryKey: ['metrics'], queryFn: api.metrics, retry: 1 })

  const onErr = (e: any) => setMsg(JSON.stringify({ status: 'error', message: String(e?.message || e) }, null, 2))
  const watchRun = (id?: string) => {
    if (!id) return
    setRunId(id); setEvents([]); setBrain(null); setShowAgents(true)
    const es = new EventSource(api.streamUrl(id))
    es.addEventListener('step', e => setEvents(prev => [...prev, JSON.parse((e as MessageEvent).data)]))
    es.addEventListener('done', e => { const d = JSON.parse((e as MessageEvent).data); setBrain(d.brain || d); setShowAgents(false); es.close(); qc.invalidateQueries({queryKey:['metrics']}); qc.invalidateQueries({queryKey:['cashflow']}); qc.invalidateQueries({queryKey:['inventory']}); qc.invalidateQueries({queryKey:['compliance']}) })
    es.onerror = () => { setShowAgents(false); es.close() }
  }
  const doc = useMutation({ mutationFn: api.ingestDocument, onSuccess: d => { setMsg(JSON.stringify(d, null, 2)); watchRun(d.run_id) }, onError: onErr })
  const xls = useMutation({ mutationFn: api.ingestExcel, onSuccess: d => { setMsg(JSON.stringify(d, null, 2)); watchRun(d.run_id); qc.invalidateQueries({queryKey:['metrics']}) }, onError: onErr })
  const voice = useMutation({ mutationFn: api.ingestVoice, onSuccess: d => { setMsg(JSON.stringify(d, null, 2)); watchRun(d.run_id) }, onError: onErr })
  const onMic = () => {
    const SR: any = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition
    if (!SR) return setMsg(JSON.stringify({ status: 'error', message: t('micNA') }, null, 2))
    const rec = new SR(); rec.lang = 'en-IN'
    rec.onresult = (e: any) => { const text = e.results[0][0].transcript; setMsg(JSON.stringify({ status: 'transcribed', text }, null, 2)); voice.mutate(text) }
    rec.onerror = () => onErr('Speech recognition failed')
    rec.start()
  }
  const busy = doc.isPending || xls.isPending || voice.isPending || showAgents
  const agentStatus = useMemo(() => {
    const map: Record<string,string> = {}
    AGENTS.forEach(a => map[a] = 'waiting')
    events.forEach(e => { if (e.agent) map[e.agent] = e.status === 'done' ? 'done' : 'running' })
    return map
  }, [events])

  return <div className="grid g2">
    <div className="panel">
      <div className="section-head"><div><h2>{t('upload')}</h2><p>{t('uploadDesc')}</p></div><span className="kbd">{busy ? 'processing...' : t('live')}</span></div>
      <div className="row" style={{marginBottom:12, flexWrap:'wrap'}}>
        <span className="pill">RAG data preloaded</span>
        <span className="pill">runs: {metrics.data?.runs ?? '-'}</span>
        <span className="pill">pending actions: {metrics.data?.actions_pending ?? '-'}</span>
      </div>
      <div className="field"><label>{t('photoPdf')}</label><input type="file" accept="image/*,.pdf,.txt" onChange={e=>setDocFile(e.target.files?.[0] || null)} /></div>
      <div className="row" style={{marginBottom:12}}><button className="btn" disabled={!docFile || busy} onClick={()=>docFile && doc.mutate(docFile)}>Process Document</button>{docFile && <span className="muted">{docFile.name}</span>}</div>
      <div className="field"><label>{t('excel')}</label><input type="file" accept=".xlsx,.xls,.csv" onChange={e=>setXlsFile(e.target.files?.[0] || null)} /></div>
      <div className="row" style={{marginBottom:12}}><button className="btn" disabled={!xlsFile || busy} onClick={()=>xlsFile && xls.mutate(xlsFile)}>Process Excel</button>{xlsFile && <span className="muted">{xlsFile.name}</span>}</div>
      <div className="row"><button className="btn ghost" onClick={onMic} disabled={busy}>{t('mic')}</button></div>
      {runId && <div className="muted" style={{marginTop:12}}>Run: <span className="kbd">{runId}</span></div>}
    </div>
    <div className="panel"><div className="section-head"><div><h2>Extraction / Brain Feed</h2><p>Masked, validated, routed; shows agents and data brain used.</p></div></div>
      <pre>{msg || '{\n  "status": "waiting for input"\n}'}</pre>
      {brain && <><div className="section-head" style={{marginTop:12}}><div><h2>Brain Used</h2><p>Documents/tables/agents used for this run.</p></div></div><pre>{JSON.stringify(brain, null, 2)}</pre></>}
    </div>
    {showAgents && <div style={{position:'fixed',inset:0,background:'rgba(2,6,23,.55)',display:'grid',placeItems:'center',zIndex:50}}>
      <div className="panel" style={{width:'min(760px,92vw)'}}>
        <div className="section-head"><div><h2>Multi-Agent Processing</h2><p>Live agent status for the current document/run.</p></div><span className="kbd">{runId || 'starting'}</span></div>
        <div className="grid g2">{AGENTS.map(a => <div key={a} className="panel" style={{padding:12}}><div className="row" style={{justifyContent:'space-between'}}><strong>{a}</strong><span className="pill">{agentStatus[a]}</span></div></div>)}</div>
        <pre style={{marginTop:12,maxHeight:220}}>{events.map(e=>`${e.agent || e.step}: ${e.message || e.status}`).join('\n') || 'Starting agents...'}</pre>
      </div>
    </div>}
  </div>
}
