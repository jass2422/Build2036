import { useQuery } from '@tanstack/react-query'
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api/client'
import { useI18n } from '../state/i18n'

export function DashboardPage() {
  const { t } = useI18n()
  const cash = useQuery({ queryKey:['cash'], queryFn: api.cashflow, refetchOnWindowFocus: true })
  const inv = useQuery({ queryKey:['inv'], queryFn: api.inventory, refetchOnWindowFocus: true })
  const comp = useQuery({ queryKey:['comp'], queryFn: api.compliance, refetchOnWindowFocus: true })
  const pos = cash.data?.cash_position || {}
  const ageing = cash.data?.receivables_ageing?.buckets || {}
  const trend = cash.data?.cashflow_trend || []
  const ageingData = Object.entries(ageing).map(([name, value]: any) => ({ name, value: Number(value || 0) }))
  const stockData = (inv.data?.items || []).map((i: any) => ({ name: i.name, cover: Number(i.cover_days?.days_of_cover ?? i.cover_days ?? 0), qty: Number(i.stock_qty ?? 0) }))
  const compData = (comp.data?.rules || []).map((r: any) => ({ name: r.rule_id.replaceAll('_', ' '), exposure: Number(r.rupee_exposure || 0), triggered: r.triggered ? 1 : 0 }))
  return <div className="grid" style={{gap:14}}>
    <div className="grid g3">
      <div className="metric"><div className="label">{t('cash')}</div><div className="metric-val">₹{Math.round(pos.cash_on_hand ?? pos.cash_balance ?? 0).toLocaleString('en-IN')}</div></div>
      <div className="metric"><div className="label">{t('receivables')}</div><div className="metric-val">₹{Math.round(pos.open_receivables ?? pos.receivables_outstanding ?? 0).toLocaleString('en-IN')}</div></div>
      <div className="metric"><div className="label">{t('payables')}</div><div className="metric-val">₹{Math.round(pos.open_payables ?? pos.payables_outstanding ?? 0).toLocaleString('en-IN')}</div></div>
    </div>

    <div className="grid g2">
      <div className="panel"><div className="section-head"><div><h2>{t('ageing')}</h2><p>Receivables by bucket (live DB).</p></div></div>
        <div style={{height:260}}><ResponsiveContainer width="100%" height="100%"><BarChart data={ageingData}><CartesianGrid stroke="rgba(255,255,255,.08)" /><XAxis dataKey="name" stroke="#97a3b6"/><YAxis stroke="#97a3b6"/><Tooltip /><Bar dataKey="value" fill="#66e3ff" radius={[8,8,0,0]} /></BarChart></ResponsiveContainer></div>
      </div>
      <div className="panel"><div className="section-head"><div><h2>Cashflow Trend</h2><p>Net cash by date from payments.</p></div></div>
        <div style={{height:260}}><ResponsiveContainer width="100%" height="100%"><LineChart data={trend}><CartesianGrid stroke="rgba(255,255,255,.08)" /><XAxis dataKey="date" hide /><YAxis stroke="#97a3b6"/><Tooltip /><Line type="monotone" dataKey="net_cash" stroke="#c7ff3a" strokeWidth={2} dot={false} /></LineChart></ResponsiveContainer></div>
      </div>
    </div>

    <div className="grid g2">
      <div className="panel"><div className="section-head"><div><h2>{t('stock')}</h2><p>Days of cover per item.</p></div></div>
        <div style={{height:280}}><ResponsiveContainer width="100%" height="100%"><BarChart data={stockData} layout="vertical" margin={{left:20}}><CartesianGrid stroke="rgba(255,255,255,.08)" /><XAxis type="number" stroke="#97a3b6"/><YAxis type="category" dataKey="name" width={110} stroke="#97a3b6"/><Tooltip /><Bar dataKey="cover" fill="#c7ff3a" radius={[0,8,8,0]} /></BarChart></ResponsiveContainer></div>
      </div>
      <div className="panel"><div className="section-head"><div><h2>{t('compliance')}</h2><p>Rule exposure (₹), cited by rule engine.</p></div></div>
        <div style={{height:280}}><ResponsiveContainer width="100%" height="100%"><BarChart data={compData}><CartesianGrid stroke="rgba(255,255,255,.08)" /><XAxis dataKey="name" hide /><YAxis stroke="#97a3b6"/><Tooltip /><Bar dataKey="exposure">{compData.map((d:any,i:number)=><Cell key={i} fill={d.triggered ? '#ff7b7b' : '#66e3ff'} />)}</Bar></BarChart></ResponsiveContainer></div>
        <div className="muted" style={{marginTop:8}}>{compData.filter((d:any)=>d.triggered).length} triggered rules</div>
      </div>
    </div>
  </div>
}
