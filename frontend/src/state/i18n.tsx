import { createContext, useContext, useMemo, useState } from 'react'

export type Lang = 'en' | 'hi'
const dict = {
  en: {
    brand:'VyaparOS', tagline:'AI Operating System for MSMEs', year:'2036 Edition',
    upload:'Ingest', intake:'Intake Review', dashboard:'Command Center', inbox:'Approval Inbox', audit:'LLM Audit', trace:'Live Trace', feedback:'Learning Loop', report:'Weekly Brief',
    uploadDesc:'Drop invoices, PDFs, Excel or speak. AI extracts, masks PII, and validates.',
    intakeDesc:'Review low-confidence extractions before they enter your books.',
    dashboardDesc:'Real-time cash, receivables, stock cover and compliance signals.',
    inboxDesc:'Every action needs your decision. Approve, edit, or reject with reason.',
    auditDesc:'See exactly what the LLM saw — masked prompts, replies, provider.',
    traceDesc:'Watch agent steps stream live via SSE.',
    feedbackDesc:'Track acceptance, edits, and outcomes to improve the system.',
    reportDesc:'Weekly summary with a scoped AI chat.',
    approve:'Approve', edit:'Edit', reject:'Reject', reason:'Reason', confirm:'Confirm', send:'Send', load:'Load', stream:'Stream', save:'Save',
    photoPdf:'Photo / PDF / Text', excel:'Excel / CSV', mic:'Start Voice Capture', micNA:'Web Speech API not available',
    cashPos:'Cash Position', cash:'Cash', receivables:'Receivables', payables:'Payables', ageing:'Receivables Ageing', stock:'Stock Cover', compliance:'Compliance Alerts',
    noPending:'No pending items.', noActions:'No pending actions.', draft:'Draft Message', rule:'Rule cited', impact:'₹ Impact',
    llmId:'LLM Call ID', maskedPrompt:'Masked Prompt', reply:'Reply', legend:'Token Map Legend', legendText:'Tokens like [GSTIN_1], [PHONE_1], [PERSON_1] replace PII before LLM egress; values are rehydrated locally after response.',
    runId:'Run ID', outcomeTrack:'Outcome Tracking', actionId:'Action ID', outcome:'Outcome', acceptance:'Acceptance rate', editRate:'Edit rate', outcomes:'Outcomes recorded', weekly:'Weekly Report', chat:'Scoped Chat', ask:'Ask about this report',
    pending:'Pending', confidence:'Confidence', invoice:'Invoice', amount:'Amount', days:'days', editJson:'Edit extracted fields (JSON)', live:'Live', secure:'PII Masked',
  },
  hi: {
    brand:'VyaparOS', tagline:'MSME के लिए AI ऑपरेटिंग सिस्टम', year:'2036 संस्करण',
    upload:'इनजेस्ट', intake:'इनटेक समीक्षा', dashboard:'कमांड सेंटर', inbox:'अनुमोदन इनबॉक्स', audit:'LLM ऑडिट', trace:'लाइव ट्रेस', feedback:'लर्निंग लूप', report:'साप्ताहिक सार',
    uploadDesc:'इनवॉइस, PDF, Excel डालें या बोलें। AI निकालता, PII मास्क करता, और सत्यापित करता है।',
    intakeDesc:'बुक्स में जाने से पहले कम-विश्वास एक्सट्रैक्शन की समीक्षा करें।',
    dashboardDesc:'रियल-टाइम कैश, प्राप्य, स्टॉक कवर और कंप्लायंस संकेत।',
    inboxDesc:'हर एक्शन पर आपका निर्णय जरूरी है। कारण के साथ स्वीकृत, संपादित या अस्वीकार करें।',
    auditDesc:'LLM ने क्या देखा — मास्क्ड प्रॉम्प्ट, जवाब, प्रोवाइडर।',
    traceDesc:'SSE के जरिए एजेंट स्टेप्स लाइव देखें।',
    feedbackDesc:'सिस्टम सुधारने के लिए स्वीकृति, संपादन और परिणाम ट्रैक करें।',
    reportDesc:'स्कोप्ड AI चैट के साथ साप्ताहिक सारांश।',
    approve:'स्वीकृत', edit:'संपादित', reject:'अस्वीकार', reason:'कारण', confirm:'पुष्टि करें', send:'भेजें', load:'लोड', stream:'स्ट्रीम', save:'सेव',
    photoPdf:'फोटो / PDF / टेक्स्ट', excel:'एक्सेल / CSV', mic:'वॉइस कैप्चर शुरू करें', micNA:'Web Speech API उपलब्ध नहीं',
    cashPos:'कैश स्थिति', cash:'कैश', receivables:'प्राप्य', payables:'देय', ageing:'प्राप्य एजिंग', stock:'स्टॉक कवर', compliance:'कंप्लायंस अलर्ट',
    noPending:'कोई लंबित आइटम नहीं।', noActions:'कोई लंबित एक्शन नहीं।', draft:'ड्राफ्ट संदेश', rule:'नियम', impact:'₹ प्रभाव',
    llmId:'LLM कॉल ID', maskedPrompt:'मास्क्ड प्रॉम्प्ट', reply:'जवाब', legend:'टोकन मैप लेजेंड', legendText:'[GSTIN_1], [PHONE_1], [PERSON_1] जैसे टोकन LLM से पहले PII बदलते हैं; जवाब के बाद लोकल रीहाइड्रेट होते हैं।',
    runId:'रन ID', outcomeTrack:'परिणाम ट्रैकिंग', actionId:'एक्शन ID', outcome:'परिणाम', acceptance:'स्वीकृति दर', editRate:'संपादन दर', outcomes:'दर्ज परिणाम', weekly:'साप्ताहिक रिपोर्ट', chat:'स्कोप्ड चैट', ask:'इस रिपोर्ट के बारे में पूछें',
    pending:'लंबित', confidence:'विश्वास', invoice:'इनवॉइस', amount:'राशि', days:'दिन', editJson:'निकाले गए फ़ील्ड संपादित करें (JSON)', live:'लाइव', secure:'PII मास्क्ड',
  },
} as const
export type I18nKey = keyof typeof dict.en
const Ctx = createContext<{lang:Lang; t:(k:I18nKey)=>string; toggle:()=>void}>({lang:'en', t:(k)=>dict.en[k], toggle:()=>{}})
export function I18nProvider({children}:{children:React.ReactNode}) {
  const [lang,setLang]=useState<Lang>('en')
  const value = useMemo(()=>({lang, t:(k:I18nKey)=>dict[lang][k], toggle:()=>setLang(l=>l==='en'?'hi':'en')}),[lang])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}
export const useI18n=()=>useContext(Ctx)
