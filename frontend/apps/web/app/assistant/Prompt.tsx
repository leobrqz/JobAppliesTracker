import {useEffect,useState,type RefObject} from "react"
import {assistant,type Mention} from "@/services/assistant.service"

export function matchMention(text:string,caret:number){
 const query=text.slice(0,caret).match(/(?:^|\s)@([^@\n]{0,90})$/)?.[1]
 return query===undefined ? null : {query,start:caret-query.length-1,end:caret}
}

export function Prompt({input,text,update,choose,send,busy,editing}:{input:RefObject<HTMLTextAreaElement|null>; text:string;update:(text:string)=>void;choose:(m:Mention,value:string,caret:number)=>void;send:()=>void;busy:boolean;editing:boolean}){
 const [token,setToken]=useState<ReturnType<typeof matchMention>>(null)
 const [items,setItems]=useState<Mention[]>()
 const [index,setIndex]=useState(0)
 const [error,setError]=useState("")
 useEffect(()=>{
 if(!token)return
 const controller=new AbortController()
 const timer=setTimeout(async()=>{
 const r=await assistant<Mention[]>("mentions?q="+encodeURIComponent(token.query),undefined,"GET",controller.signal)
 if(controller.signal.aborted)return
 setItems(r.data??[])
 setError(r.error??"")
 },160)
 return ()=>{clearTimeout(timer);controller.abort()}
 },[token])
 useEffect(()=>{if(token)document.getElementById("mention-"+index)?.scrollIntoView?.({block:"nearest"})},[index,token])
 function insert(m:Mention){
 if(!token)return
 const before=text.slice(0,token.start)+"@"+m.title+" "
 choose(m,before+text.slice(token.end).trimStart(),before.length)
 setToken(null)
 }
 return <>
 {token&&<div className="absolute inset-x-0 bottom-full z-10 mb-2 max-h-[32dvh] overflow-auto rounded-xl border bg-popover p-1 text-sm text-popover-foreground shadow-lg">
 <div role="listbox" aria-label="Workspace records" id="chat-mentions">
 {items?.map((m,i)=><div key={m.kind+m.id} id={"mention-"+i} role="option" aria-selected={index===i} className="flex cursor-pointer items-center gap-3 rounded-lg px-3 py-2 hover:bg-muted aria-selected:bg-accent" onMouseDown={e=>e.preventDefault()} onClick={()=>insert(m)}>
 <span className="truncate">{m.title}</span><span className="ml-auto text-xs capitalize text-muted-foreground">{m.kind}</span>
 </div>)}
 </div>
 {!items?.length && <p role="status" className="p-2 text-muted-foreground">{!items?"Searching…":error||"No matching records."}</p>}
 </div>}
 <textarea ref={input} value={text} aria-label="Message" readOnly={busy} rows={2} maxLength={12000}
 aria-autocomplete="list" aria-controls={token?"chat-mentions":undefined} aria-activedescendant={token&&items?.[index]?"mention-"+index:undefined}
 placeholder={editing?"What should change?":"Ask a question or type @ to add context…"}
 onBlur={()=>setToken(null)}
 onChange={e=>{
 const {value,selectionStart}=e.currentTarget
 update(value)
 setToken(matchMention(value,selectionStart))
 setItems(undefined)
 setIndex(0)
 }}
 onClick={()=>setToken(null)}
 onKeyDown={e=>{
 if(e.nativeEvent.isComposing)return
 if(token){
 if(e.key==="Escape"||e.key==="ArrowLeft"||e.key==="ArrowRight"){setToken(null);return}
 if(items?.length){
 if(e.key==="ArrowDown"||e.key==="ArrowUp"){
 e.preventDefault();setIndex((index+(e.key==="ArrowDown"?1:-1)+items.length)%items.length);return
 }
 if(e.key==="Enter"&&!e.shiftKey&&items[index]){e.preventDefault();insert(items[index]);return}
 }
 }
 if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();setToken(null);send()}
 }}/>
 </>
}
