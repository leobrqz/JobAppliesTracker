import { useState } from "react"
import Link from "next/link"
import { ArrowUpRight, Check, CircleAlert, LoaderCircle, AtSign } from "lucide-react"
import type { DashboardSummary } from "@/types"
import type { Mention, Results, Source } from "@/services/assistant.service"
import { MessageAction } from "./Message"

function MetricsChart({metrics}:{metrics:DashboardSummary}){
 const [mode,setMode]=useState("outcomes")
 const rows:[string,number][] = mode==="time" ? metrics.avg_days_per_stage.map(s=>[s.stage,s.avg_days]) : [
 ["Applications",metrics.total_applications],
 ["Offers",metrics.total_offers],["Rejections",metrics.total_rejections],
 ]
 const maximum=Math.max(1,...rows.map(([,value])=>value))
 return <figure className="chat-change">
 <figcaption className="mb-4 flex flex-wrap items-center justify-between gap-2">
 <strong className="font-medium">{metrics.response_rate}% response rate</strong>
 <select className="rounded-md border bg-background p-1.5 text-xs" aria-label="Metric" value={mode} onChange={e=>setMode(e.target.value)}>
 <option value="outcomes">Outcomes</option>
 <option value="time">Days per stage</option>
 </select>
 </figcaption>
 <ul className="grid gap-2 text-xs">
 {rows.map(([name,value])=><li key={name} className="grid grid-cols-[32%_1fr_auto] items-center gap-3">
 <span>{name}</span><span className="h-2 rounded-sm bg-muted"><span className="block h-full rounded-sm bg-primary" style={{width:value/maximum*100+"%"}}/></span>
 <span className="tabular-nums">{value}{mode==="time"?" days":""}</span>
 </li>)}
 </ul>
 {!rows.length && <p className="text-sm text-muted-foreground">No stage history yet.</p>}
 </figure>
}

function sourceUrl({kind,id}:Source){
 switch(kind){
 case "job":case "application":return "/studio?job="+id
 case "resume":return "/studio?resume="+id
 case "experience":case "project":case "profile":return "/profile"
 case "memory": case "knowledge":case "note":return "/knowledge"
 default:return null
 }
}

export function ToolResults({results,mention,busy}:{results?:Results;mention:(m:Mention)=>void;busy:boolean}){
 if(!results)return null
 const {tools,sources,usage,jobs,metrics}=results
 return <>
 {!!tools?.length && <details className="my-2 text-xs text-muted-foreground" open={tools.some(t=>t.status==="running")}>
 <summary className="cursor-pointer py-1.5">{tools.length} tool {tools.length===1?"call":"calls"}{tools.some(t=>t.status==="error")?" · Check errors":""}</summary>
 <ol className="space-y-2 border-l pl-3">
 {tools.map(t=><li key={t.id} className="flex items-start gap-2">
 {t.status==="running"?<LoaderCircle className="mt-0.5 shrink-0 motion-safe:animate-spin" size={14}/>:t.status==="error"?<CircleAlert size={14} className="shrink-0 text-destructive"/>:<Check size={14} className="shrink-0"/>}
 <span><span className="sr-only">{t.status} </span>{t.name.replaceAll("_"," ")}{t.summary && " · "+t.summary}</span>
 </li>)}
 </ol>
 </details>}
 {metrics && <MetricsChart metrics={metrics}/>}
 {jobs && <div className="chat-jobs my-3 overflow-x-auto rounded-lg border">
 <table>
 <caption className="p-3 text-left font-medium">{jobs.items.length} of {jobs.total} jobs</caption>
 <thead><tr><th>Role</th><th>Status</th><th>Stage</th><th>Actions</th></tr></thead>
 <tbody>{jobs.items.map(job=>{
 const title=[job.company,job.role].filter(Boolean).join(" — ")
 return <tr key={job.id}>
 <td>{job.role}<div className="text-muted-foreground">{job.company}</div></td><td>{job.status}</td><td>{job.stage}</td>
 <td><div className="flex items-center">
 <MessageAction label={"Mention "+title} disabled={busy} onClick={()=>mention({kind:"job",title,id:job.id})}><AtSign/></MessageAction>
 <Link className="p-2" href={"/studio?job="+job.id} title="Tailor resume" aria-label={"Tailor resume for "+title}><ArrowUpRight size={16}/></Link>
 </div></td></tr>
 })}</tbody></table></div>}
 {!!sources?.length && <details className="my-2 text-xs text-muted-foreground">
 <summary className="cursor-pointer py-1.5">{sources.length} {sources.length===1?"reference":"references"}</summary>
 <ul>{sources.map((s,i)=>{
 const url=sourceUrl(s)
 return <li key={i} className="py-1">{s.kind} · {url?<Link className="underline underline-offset-2" href={url}>{s.title}</Link>:s.title}</li>
 })}</ul></details>}
 {usage && <div className="mt-2 text-xs tabular-nums text-muted-foreground">{usage.input_tokens} tokens in · {usage.output_tokens} out{usage.cost_usd!=null?" · Est. $"+usage.cost_usd.toFixed(4):""}</div>}
 </>
}
