"use client"

import { useEffect, useEffectEvent, useRef, useState } from "react"
import {
  ArrowRight,
  BriefcaseBusiness,
  FileUp,
  Link2,
  UserRound,
  FileText,
  ListOrdered,
} from "lucide-react"
import { Button } from "@workspace/ui/components/button"
import { toast } from "sonner"
import { PageHeader } from "../PageHeader"
import { getApplications } from "@/services/applications.service"
import { getResumes } from "@/services/resumes.service"
import { previewJobUrl } from "@/services/job-capture.service"
import {
  importResume,
  studio,
  type Review,
  type ImportResult,
  type ScanRequest,
  type ModelChoice,
  scanQuery,
  type Inputs,
} from "@/services/studio.service"
import type { ApplicationResponse, ResumeResponse } from "@/types"
import { Editor } from "./Editor"
import { History } from "./Changes"
import { plain, structure, type Snapshot } from "./canvas"
import { ProviderDialog } from "./ProviderDialog"
import "./studio.css"

const blank = { cv: "", job: "", company: "", role: "", lang: "auto" }
function title(app: ApplicationResponse) {
  return [app.job_title, app.company].filter(Boolean).join(" · ")
}
type Match = { id: number; coverage: number }

export default function Studio() {
  const [inputs, setInputs] = useState<Inputs>(blank)
  const [jobs, setJobs] = useState<ApplicationResponse[]>([])
  const [resumes, setResumes] = useState<ResumeResponse[]>([])
  const [jobId, setJobId] = useState(0)
  const [url, setUrl] = useState("")
  const [showUrl, setShowUrl] = useState(false)
  const [busy, setBusy] = useState("Loading")
  const [report, setReport] = useState<Review>()
  const [opened,setOpened]=useState<Snapshot>()
  const [lastCanvas,setLastCanvas]=useState<Snapshot>()
  const [source,setSource]=useState("Your text")
  const [draftName,setDraftName]=useState("")
  const [matches, setMatches] = useState<Match[]>()
  const [scanned, setScanned] = useState(false)
  const [pendingScan, setPendingScan] = useState<
    ScanRequest & { source: string | File }
  >()
  const upload = useRef<HTMLInputElement>(null)
  const { cv, role, company, job, lang } = inputs
  function change(patch: Partial<Inputs>) {
    if (patch.cv !== undefined) setMatches(undefined)
    setInputs((prev) => ({ ...prev, ...patch }))
  }
  function choose(app?: ApplicationResponse) {
    setJobId(app?.id ?? 0)
    change({
      job: app?.job_description ?? "",
      role: app?.job_title ?? "",
      company: app?.company ?? "",
    })
    setUrl(app?.application_url ?? "")
    setShowUrl(!!app?.application_url && !app.job_description)
  }
  function imported(data: ImportResult, source: string | File) {
    if ("scanPages" in data) {
      setPendingScan({ ...data, source })
      return
    }
    if (!data.text.trim()) {
      toast.error("Add details in Profile or paste a resume.")
      return
    }
    setScanned(!!data.scanned)
    setSource(typeof source==="string"?source==="profile"?"Profile":"Saved resume #"+source:source.name.slice(0,160))
    setDraftName("")
    change({ cv: data.text })
  }
  const loadApplication = useEffectEvent(choose)
  const loadResume = useEffectEvent(imported)
  useEffect(() => {
    let active = true
    async function load() {
      const [applications, library] = await Promise.all([
        getApplications({ archived: false }),
        getResumes(),
      ])
      if (!active) return
      const all = applications.data ?? []
      setJobs(all)
      setResumes(library.data ?? [])
      if (applications.error || library.error)
        toast.error(applications.error || library.error)
      const query = new URLSearchParams(window.location.search)
      if (query.get("from")==="assistant") {
        try {
          const item=JSON.parse(sessionStorage.getItem("jat:studio-draft")??"null")
          if(typeof item?.cv==="string"&&item.cv.trim()&&item.cv.length<=40000){
            const name=String(item.name||"Assistant draft").slice(0,160)
            setInputs({...blank,cv:item.cv})
            setSource("Assistant · "+name)
            setDraftName(name)
            sessionStorage.removeItem("jat:studio-draft")
            const result=await studio<Review>("canvas/open",{...blank,cv:item.cv})
            if(!active)return
            if(result.data){
              const snapshot={...structure(item.cv,"Assistant · "+name),document_id:crypto.randomUUID(),original:{...blank,cv:item.cv},name,template:"modern" as const,letter:"",job_id:null}
              setOpened(snapshot)
              setLastCanvas(snapshot)
              setReport(result.data)
            } else toast.error(result.error)
          }else toast.error("Draft unavailable. Reopen it from the assistant.")
        }catch{toast.error("Could not open the assistant draft.")}
        setBusy("")
        return
      }
      const app = all.find((a) => a.id === Number(query.get("job")))
      if (app) loadApplication(app)
      const id = Number(query.get("resume")) || app?.resume_id
      if (id) {
        const result = await studio<ImportResult>("import/" + id)
        if (!active) return
        if (result.data) loadResume(result.data, String(id))
        else toast.error(result.error)
      }
      setBusy("")
    }
    void load()
    return () => {
      active = false
    }
  }, [])
  async function read(source: string | File, choice?: ModelChoice) {
    if (!source || busy) return
    if (
      !choice &&
      cv.trim() &&
      !window.confirm("Replace the current resume text?")
    )
      return
    setPendingScan(undefined)
    setBusy(
      choice?.provider === "codex" ? "Reading with Codex" : "Reading resume"
    )
    const locale =
      lang === "auto"
        ? /\b(de|com|para|em|vaga|requisitos)\b/i.test(job)
          ? "pt"
          : "en"
        : lang
    const result =
      typeof source === "string"
        ? await studio<ImportResult>(
            source === "profile"
              ? "profile?lang=" + locale
              : "import/" + source + scanQuery(choice),
            choice ? {} : undefined
          )
        : await importResume(source, choice)
    setBusy("")
    if (result.data) imported(result.data, source)
    else toast.error(result.error)
  }
  async function capture() {
    if (job.trim() && !window.confirm("Replace the current posting?")) return
    setBusy("Importing job")
    const result = await previewJobUrl({ url: url.trim() })
    setBusy("")
    if (!result.data?.description) {
      toast.error(
        result.error || "No description found. Paste the posting instead."
      )
      return
    }
    change({
      job: result.data.description,
      role: role || result.data.fields.job_title || "",
      company: company || result.data.fields.company || "",
    })
    setShowUrl(false)
  }
  async function compare() {
    setBusy("Comparing")
    const result = await studio<Match[]>("matches", { cv })
    setBusy("")
    if (result.data) setMatches(result.data)
    else toast.error(result.error)
  }
  async function analyze() {
    setBusy("Analyzing")
    const result = await studio<Review>("review", inputs)
    setBusy("")
    if (result.data) {
      setReport(result.data)
      document.getElementById("content")?.scrollTo(0, 0)
    } else toast.error(result.error)
  }
  async function restore(snapshot:Snapshot){
    setBusy("Opening draft")
    const result=await studio<Review>("canvas/open",snapshot.original)
    setBusy("")
    if(!result.data){toast.error(result.error);return}
    setOpened(snapshot)
    setLastCanvas(snapshot)
    setInputs(snapshot.original)
    setSource(snapshot.sources[0]??"Saved version")
    setJobId(jobs.some(j=>j.id===snapshot.job_id)?snapshot.job_id??0:0)
    setReport(result.data)
  }
  function editDraft(){
    const name=draftName||["Resume",role,company].filter(Boolean).join(" - ").slice(0,160)
    const previous=lastCanvas
    void restore({...structure(cv,source,previous),document_id:previous?.document_id??crypto.randomUUID(),name,template:previous?.template??"modern",letter:previous?.letter??"",original:inputs,job_id:jobId||null})
  }
  if (report)
    return (
      <Editor
        key={opened?.document_id}
        opened={opened}
        source={source}
        original={inputs}
        initial={report}
        jobId={jobId}
        back={(work) => {
          if(work){
            setLastCanvas(work)
            setInputs({...inputs,cv:plain(work)})
            setDraftName(work.name)
            setSource("Edited draft")
          }
          setOpened(undefined)
          setReport(undefined)
        }}
      />
    )
  return (
    <div className="studio">
      <PageHeader title="Resume studio">
        <History disabled={!!busy} restore={restore}/>
        <select
          aria-label="Document language"
          value={lang}
          onChange={(e) => change({ lang: e.target.value })}
        >
          <option value="auto">Auto · PT / EN</option>
          <option value="pt">Português</option>
          <option value="en">English</option>
        </select>
      </PageHeader>
      {pendingScan && (
        <ProviderDialog
          providers={pendingScan.providers}
          scanPages={pendingScan.scanPages}
          onClose={() => setPendingScan(undefined)}
          send={(choice) => read(pendingScan.source, choice)}
        />
      )}
      <fieldset disabled={!!busy}>
        <div className="studio-sources">
          <section>
            <h2>
              <BriefcaseBusiness />
              Target job
            </h2>
            <div className="studio-row">
              <select
                aria-label="Choose an application"
                value={jobId}
                onChange={(e) =>
                  choose(jobs.find((a) => a.id === Number(e.target.value)))
                }
              >
                <option value="0">New posting</option>
                {jobs.map((a) => (
                  <option key={a.id} value={a.id}>
                    {title(a)}
                  </option>
                ))}
              </select>
              <Button
                variant="outline"
                size="sm"
                aria-expanded={showUrl}
                onClick={() => setShowUrl(!showUrl)}
              >
                <Link2 />
                From URL
              </Button>
            </div>
            {showUrl && (
              <div className="studio-row">
                <input
                  aria-label="Job URL"
                  type="url"
                  placeholder="https://"
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                />
                <Button disabled={!url.trim()} size="sm" onClick={capture}>
                  Import
                </Button>
              </div>
            )}
            <div className="studio-row">
              <input
                aria-label="Role"
                placeholder="Role"
                maxLength={255}
                value={role}
                onChange={(e) => change({ role: e.target.value })}
              />
              <input
                aria-label="Company"
                placeholder="Company"
                maxLength={255}
                value={company}
                onChange={(e) => change({ company: e.target.value })}
              />
            </div>
            <textarea
              aria-label="Job description"
              placeholder="Paste the job description and requirements"
              maxLength={100000}
              value={job}
              onChange={(e) => change({ job: e.target.value })}
            />
          </section>
          <section
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault()
              const file = e.dataTransfer.files[0]
              if (file) void read(file)
            }}
          >
            <h2>
              <FileText />
              Your resume
            </h2>
            <div className="studio-row">
              <select
                aria-label="Saved resumes"
                value=""
                onChange={(e) => read(e.target.value)}
                disabled={!resumes.length}
              >
                <option value="">Saved resumes</option>
                {resumes.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))}
              </select>
              <Button
                size="sm"
                variant="outline"
                onClick={() => read("profile")}
              >
                <UserRound />
                Use profile
              </Button>
            </div>
            <input
              hidden
              ref={upload}
              type="file"
              accept=".docx,.pdf,.png,.jpeg,.jpg"
              aria-label="Upload resume"
              onChange={(e) => {
                const file = e.target.files?.[0]
                if (file) void read(file)
                e.target.value = ""
              }}
            />
            <button
              className="studio-upload"
              onClick={() => upload.current?.click()}
            >
              <FileUp size={16} />
              Upload file<span>PDF, DOCX, PNG, JPG</span>
            </button>
            {scanned && (
              <p role="status">
                Check names, accents and numbers in the scanned text.
              </p>
            )}
            <textarea
              aria-label="Resume text"
              maxLength={40000}
              placeholder="Paste or write your resume"
              value={cv}
              onChange={(e) => {setSource("Your text");change({ cv: e.target.value })}}
            />
          </section>
        </div>
        <div className="studio-footer">
          {jobs.some((j) => j.status === "saved" && j.job_description) && (
            <Button variant="ghost" disabled={!cv.trim()} onClick={compare}>
              <ListOrdered />
              Compare saved jobs
            </Button>
          )}
          <span className="ml-auto text-sm text-muted-foreground" role="status">
            {busy && busy + "…"}
          </span>
          <Button variant="outline" disabled={!cv.trim()} onClick={editDraft}>Open canvas</Button>
          <Button
            disabled={job.trim().length < 2 || !cv.trim()}
            onClick={analyze}
          >
            Analyze resume
            <ArrowRight />
          </Button>
        </div>
        {matches && (
          <section className="mt-4">
            <h2>Saved jobs by keyword coverage</h2>
            {!matches.length && (
              <p>No saved jobs with recognizable requirements.</p>
            )}
            {matches.map((m) => {
              const a = jobs.find((j) => j.id === m.id)
              return (
                a && (
                  <button
                    key={m.id}
                    className="match"
                    onClick={() => {
                      choose(a)
                      document.getElementById("content")?.scrollTo(0, 0)
                    }}
                  >
                    {title(a)}
                    <strong>{m.coverage}%</strong>
                  </button>
                )
              )
            })}
          </section>
        )}
      </fieldset>
    </div>
  )
}
