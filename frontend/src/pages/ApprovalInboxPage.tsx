import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import { ActionCard } from '../components/ActionCard'
import type { Decision } from '../api/types'
import { useI18n } from '../state/i18n'

export function ApprovalInboxPage() {
  const { t } = useI18n()
  const qc = useQueryClient()
  const q = useQuery({ queryKey:['actions','pending'], queryFn: ()=>api.actions('pending') })
  const m = useMutation({ mutationFn: ({id,d,edited,reason}:{id:string;d:Decision;edited?:string;reason?:string})=>api.decide(id,d,edited,reason), onSuccess: ()=>qc.invalidateQueries({queryKey:['actions']}) })
  return <div><div className="section-head"><div><h2 style={{fontFamily:'Space Grotesk'}}>{t('inbox')}</h2><p className="muted">{t('inboxDesc')}</p></div><span className="pill">{q.data?.length||0} {t('pending')}</span></div>
    {q.data?.map(a => <ActionCard key={a.id} action={a} onDecision={(id,d,edited,reason)=>m.mutate({id,d,edited,reason})} />)}
    {!q.data?.length && <div className="panel muted">{t('noActions')}</div>}</div>
}
