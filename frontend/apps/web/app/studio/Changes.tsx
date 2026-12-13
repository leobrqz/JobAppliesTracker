import {useEffect,useMemo,useState} from "react"
import {History as HistoryIcon,Check,X} from "lucide-react"
import {toast} from "sonner"
import {Button} from "@workspace/ui/components/button"
import {Dialog,DialogContent,DialogHeader,DialogTitle} from "@workspace/ui/components/dialog"
import {studio} from "@/services/studio.service"
import {differences,plain,type Snapshot,type Version} from "./canvas"

export function Changes({current,next,choices,decide}:{
  current:string;next:string;choices?:Record<number,boolean>;decide?:(index:number,value:boolean)=>void
}){
  const edits=useMemo(()=>differences(current,next),[current,next])
  const count=edits.filter(e=>!e.unchanged).length
  if(!count)return <p>No text changes.</p>
  return <div className="grid gap-2">
    <p>{count} {count===1?"change":"changes"} · {decide?"Edits are included unless you reject them.":"Current → saved"}</p>
    <div className="canvas-diff">
    {edits.map((edit,i)=>edit.unchanged?null:<div key={i}>
      {edit.before.length>0&&<del>{edit.before.join("\n")||"Blank line"}</del>}
      {edit.after.length>0&&<ins>{edit.after.join("\n")||"Blank line"}</ins>}
      {decide&&<div className="flex justify-end gap-1">
        <Button size="sm" variant={choices?.[i]===false?"secondary":"ghost"} aria-pressed={choices?.[i]===false} onClick={()=>decide(i,false)}><X/>Reject</Button>
        <Button size="sm" variant={choices?.[i]!==false?"default":"ghost"} aria-pressed={choices?.[i]!==false} onClick={()=>decide(i,true)}><Check/>Accept</Button>
      </div>}
    </div>)}
    </div>
  </div>
}

export function History({snapshot,restore,disabled}:{snapshot?:Snapshot;restore:(doc:Snapshot)=>void; disabled?:boolean}){
  const [open,setOpen]=useState(false)
  const [versions,setVersions]=useState<Version[]>()
  const [chosen,choose]=useState<Snapshot>()
  const [busy,setBusy]=useState(false)
  const [name,setName]=useState("")
  const id=snapshot?.document_id
  useEffect(()=>{
    if(!open)return
    const controller=new AbortController()
    void studio<Version[]>("canvas/versions"+(id?"?document_id="+id:""),undefined,controller.signal).then(result=>{
      if(controller.signal.aborted)return
      if(result.data)setVersions(result.data)
      else {toast.error(result.error); setVersions([])}
    })
    return ()=>controller.abort()
  },[open,id])
  async function read(version:Version){
    setBusy(true)
    const result=await studio<Snapshot>("canvas/versions/"+version.id)
    setBusy(false)
    if(result.data)choose(result.data)
    else toast.error(result.error)
  }
  async function save(){
    if(!snapshot)return
    setBusy(true)
    const result=await studio<Version>("canvas/versions",{...snapshot,name})
    setBusy(false)
    if(!result.data)return toast.error(result.error)
    setVersions([result.data,...(versions??[])])
    toast.success("Version saved locally")
  }
  return <>
    <Button size="sm" variant="outline" disabled={disabled} onClick={()=>{choose(undefined);setVersions(undefined);setName(snapshot?.name??"");setOpen(true)}}><HistoryIcon/>{snapshot?"Versions":"Version history"}</Button>
    <Dialog open={open} onOpenChange={value=>{if(!busy)setOpen(value)}}>
      <DialogContent className="studio max-h-[85dvh] overflow-y-auto sm:max-w-xl">
        <DialogHeader><DialogTitle>{chosen?chosen.name:"Version history"}</DialogTitle></DialogHeader>
        {chosen?<div className="grid min-w-0 gap-4">
          {snapshot?<Changes current={plain(snapshot)} next={plain(chosen)}/>:<div className="max-h-80 overflow-auto text-sm whitespace-pre-wrap wrap-anywhere">{plain(chosen)}</div>}
          <p>{chosen.template==="modern"?"Modern":"Classic"} · {chosen.sections.length} sections · {chosen.original.role||"Resume"}</p>
          {snapshot&&<p>Restoring replaces the open draft, job requirements, template and cover letter. Save your current version first to keep it.</p>}
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={()=>choose(undefined)}>Back</Button>
            <Button onClick={()=>{setOpen(false);restore(chosen)}}>Restore version</Button>
          </div>
        </div>:<>
          {snapshot&&<>
            <p>Save your draft, job description and cover letter on this device.</p>
            <div className="studio-row">
              <input aria-label="Version name" value={name} maxLength={160} onChange={e=>setName(e.target.value)}/>
              <Button disabled={busy||!versions||!name.trim()||!plain(snapshot).trim()} onClick={save}>Save version</Button>
            </div>
          </>}
          {!versions?<p>Loading…</p>:!versions.length?<p>No versions yet. Save one from the draft editor.</p>:<div className="grid min-w-0 divide-y">
          {versions.map(v=><button key={v.id} className="grid min-w-0 gap-1 rounded-md p-3 text-left hover:bg-muted" disabled={busy} onClick={()=>read(v)}>
            <span className="truncate font-medium">{v.name}</span>
            <span className="text-xs text-muted-foreground">#{v.id} · {new Date(v.created_at+"Z").toLocaleString()}</span>
          </button>)}
          </div>}
        </>}
      </DialogContent>
    </Dialog>
  </>
}
