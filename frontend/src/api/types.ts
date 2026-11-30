export type Decision = 'approve' | 'edit' | 'reject'
export interface Action { id:string; run_id:string; action_type:string; title:string; draft_message?:string; rupee_impact:number; urgency:number; priority_score:number; reason:string; rule_cited?:string; status:string; payload?:any }
export interface Run { run_id?:string; id?:string; status:string; state?:any; actions?:Action[] }
export interface IntakeItem { id:string; source_file?:string; extraction_json:string; confidence:number; status:string }
export interface LlmCall { id:string; provider:string; model:string; task_type:string; agent_name:string; masked_prompt:string; masked_reply:string; created_at:string; cache_hit:number }
