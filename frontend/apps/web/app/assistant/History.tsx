import { useEffect, useState } from "react"
import { GitBranch, MessageSquare, Pencil, Pin, PinOff, Trash2 } from "lucide-react"
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@workspace/ui/components/dialog"
import { Button } from "@workspace/ui/components/button"
import { assistant, type Thread, type Threads } from "@/services/assistant.service"
import { MessageAction } from "./Message"

export function History({
  show,
  current,
  open,
  close,
  refresh,
}: {
  show: boolean
  current?: string
  open: (id?: string) => void
  close: () => void
  refresh: () => void
}) {
  const [search, setSearch] = useState("")
  const [items, setItems] = useState<Thread[]>()
  const [target, setTarget] = useState<Thread>()
  const [title, setTitle] = useState<string>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [revision, reload] = useState(0)

  useEffect(() => {
    if (!show || target) return
    const controller = new AbortController()
    const timer = setTimeout(async () => {
      const result = await assistant<Threads>(
        "threads" + (search ? "?q=" + encodeURIComponent(search) : ""),
        undefined,
        "GET",
        controller.signal
      )
      if (controller.signal.aborted) return
      setItems(result.data?.threads)
      setError(result.error ?? "")
    }, search ? 200 : 0)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [search, revision, target, show])

  async function change(item: Thread, body?: Partial<Thread>) {
    setBusy(true)
    const result = await assistant(
      "threads/" + item.id,
      body,
      body ? "PATCH" : "DELETE"
    )
    setBusy(false)
    if (result.error) {
      setError(result.error)
      return
    }
    refresh()
    if (!body && item.id === current) open()
    setTarget(undefined)
    setTitle(undefined)
    setItems(undefined)
    reload((value) => value + 1)
  }

  function dismiss() {
    if (busy) return
    setTarget(undefined)
    setTitle(undefined)
    close()
  }

  return (
    <Dialog open={show} onOpenChange={(value) => { if (!value) dismiss() }}>
      <DialogContent className="max-h-[86dvh] overflow-y-auto sm:max-w-lg" showCloseButton={!busy}>
        <DialogHeader>
          <DialogTitle>
            {!target ? "History" : title === undefined ? "Delete conversation?" : "Rename conversation"}
          </DialogTitle>
        </DialogHeader>
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        {target ? (
          <form
            className="grid min-w-0 gap-4"
            onSubmit={(event) => {
              event.preventDefault()
              if (!busy) void change(target, title === undefined ? undefined : { title: title.trim() })
            }}
          >
            {title === undefined ? (
              <p className="wrap-anywhere">Remove “{target.title}” and its pending suggestions? Applied changes stay in your workspace.</p>
            ) : (
              <input
                className="min-w-0 rounded-md border p-2"
                aria-label="Conversation title"
                maxLength={90}
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                required
              />
            )}
            <DialogFooter>
              <Button type="button" disabled={busy} variant="ghost" onClick={() => { setTarget(undefined); setTitle(undefined) }}>Cancel</Button>
              <Button type="submit" disabled={busy || title?.trim() === ""} variant={title === undefined ? "destructive" : "default"}>
                {title === undefined ? "Delete" : "Save"}
              </Button>
            </DialogFooter>
          </form>
        ) : (
          <>
            <input
              type="search"
              placeholder="Search conversations"
              aria-label="Search conversations"
              value={search}
              maxLength={100}
              onChange={(event) => { setItems(undefined); setError(""); setSearch(event.target.value) }}
              className="min-w-0 rounded-md border p-2"
            />
            <div className="grid min-w-0 gap-1">
              {!items?.length && !error && (
                <p role="status" className="text-muted-foreground">
                  {items ? search ? "No matches." : "No conversations yet." : "Searching…"}
                </p>
              )}
              {items?.map((item) => (
                <div key={item.id} className="flex min-w-0 items-center rounded-md hover:bg-muted">
                  <button className="flex min-w-0 flex-1 items-center gap-2 p-2 text-left" disabled={busy} onClick={() => open(item.id)}>
                    {item.parent ? <GitBranch className="shrink-0" size={15} /> : <MessageSquare className="shrink-0" size={15} />}
                    <span className="truncate">{item.title}</span>
                  </button>
                  <MessageAction label={(item.pinned ? "Unpin " : "Pin ") + item.title} disabled={busy} onClick={() => void change(item, { pinned: !item.pinned })}>
                    {item.pinned ? <PinOff /> : <Pin />}
                  </MessageAction>
                  <MessageAction label={"Rename " + item.title} disabled={busy} onClick={() => { setTarget(item); setTitle(item.title) }}><Pencil /></MessageAction>
                  <MessageAction label={"Delete " + item.title} disabled={busy} onClick={() => { setTarget(item); setTitle(undefined) }}><Trash2 /></MessageAction>
                </div>
              ))}
            </div>
          </>
        )}
      </DialogContent>
    </Dialog>
  )
}
