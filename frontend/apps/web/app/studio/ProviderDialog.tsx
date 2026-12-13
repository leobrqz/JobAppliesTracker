import { useEffect, useState } from "react"
import { ArrowUpRight, Terminal, LoaderCircle } from "lucide-react"
import { Button } from "@workspace/ui/components/button"
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
} from "@workspace/ui/components/dialog"
import {
  studio,
  type Provider,
  type ProviderOption,
  type ModelChoice,
  type ModelCatalog,
} from "@/services/studio.service"
import { usePreference } from "@/hooks/usePreference"

const names = { codex: "Codex", openai: "OpenAI", anthropic: "Anthropic" }
type Preferences = {
  last?: Provider
  selections?: Partial<Record<Provider, ModelChoice>>
}

function ModelPicker({
  chat,
  provider,
  scan,
  saved,
  send,
  onClose,
}: {
  chat?: boolean
  provider: Provider
  scan: boolean
  saved?: ModelChoice
  send: (value: ModelChoice) => void
  onClose: () => void
}) {
  const [catalog, setCatalog] = useState<ModelCatalog>()
  const [error, setError] = useState("")
  const [attempt, retry] = useState(0)
  const [selected, select] = useState("")
  const [effort, setEffort] = useState("")

  useEffect(() => {
    const controller = new AbortController()
    void studio<ModelCatalog>("models/" + provider, {}, controller.signal).then(
      (result) => {
        if (controller.signal.aborted) return
        if (!result.data) {
          setError(result.error)
          return
        }
        const models = result.data.models.filter((m) => !scan || m.images)
        if (!models.length) {
          setError("No compatible models available.")
          return
        }
        setCatalog({ ...result.data, models })
      }
    )
    return () => controller.abort()
  }, [provider, scan, attempt])

  const model =
    catalog?.models.find((m) => m.id === (selected || saved?.model)) ??
    catalog?.models.find((m) => m.id === catalog.defaultModel) ??
    catalog?.models[0]
  const preferred =
    effort || (saved?.model === model?.id ? saved?.effort : undefined)
  const level =
    model?.efforts.find((e) => e === preferred) ??
    model?.efforts.find((e) => e === model.defaultEffort) ??
    model?.efforts[0]
  return (
    <>
      {error ? (
        <div role="alert" className="flex items-center gap-3 text-sm">
          <span>{error}</span>
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              setError("")
              retry((n) => n + 1)
            }}
          >
            Retry
          </Button>
        </div>
      ) : !model ? (
        <div
          className="flex h-16 items-center justify-center gap-2 text-sm text-muted-foreground"
          role="status"
        >
          <LoaderCircle className="size-4 motion-safe:animate-spin" />
          Loading models…
        </div>
      ) : (
        <div className="grid min-w-0 gap-3 sm:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
          <label className="grid min-w-0 gap-1.5 text-sm font-medium">
            Model
            <select
              className="w-full min-w-0 font-normal"
              value={model.id}
              onChange={(e) => {
                select(e.target.value)
                setEffort("")
              }}
            >
              {catalog?.models.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name}
                </option>
              ))}
            </select>
          </label>
          <label className="grid min-w-0 gap-1.5 text-sm font-medium">
            Effort
            <select
              className="w-full min-w-0 font-normal"
              value={level ?? ""}
              disabled={!level}
              onChange={(e) => setEffort(e.target.value)}
            >
              {!level && <option value="">Default</option>}
              {model.efforts.map((e) => (
                <option key={e} value={e}>
                  {e === "xhigh"
                    ? "Extra high"
                    : e.charAt(0).toUpperCase() + e.slice(1)}
                </option>
              ))}
            </select>
          </label>
        </div>
      )}
      <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
        <Button variant="ghost" onClick={onClose}>
          Cancel
        </Button>
        <Button
          disabled={!model}
          onClick={() => {
            if (model)
              send({
                provider,
                model: model.id,
                ...(level ? { effort: level } : {}),
              })
          }}
        >
          {chat ? (
            "Use model"
          ) : (
            <>
              Send to {names[provider]}
              <ArrowUpRight />
            </>
          )}
        </Button>
      </div>
    </>
  )
}

export function ProviderDialog({
  chat,
  children,
  providers,
  scanPages,
  onClose,
  send,
}: {
  chat?: boolean
  children?: React.ReactNode
  providers: ProviderOption[]
  scanPages?: number
  onClose: () => void
  send: (choice: ModelChoice) => void
}) {
  const ready = providers.length > 0
  const [prefs, save] = usePreference<Preferences>(
    chat ? "assistant.model" : scanPages ? "studio.scan" : "studio.rewrite",
    {}
  )
  const [picked, pick] = useState<Provider>()
  const provider =
    providers.find((p) => p.id === (picked ?? prefs?.last))?.id ??
    providers[0]?.id
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose()
      }}
    >
      <DialogContent className="studio max-h-[90dvh] overflow-y-auto sm:max-w-md">
        <DialogHeader>
          <DialogTitle>
            {!ready
              ? "Connect an AI provider"
              : chat
                ? "Chat model"
                : scanPages
                  ? "Read scanned pages"
                  : "Review & rewrite"}
          </DialogTitle>
          <DialogDescription>
            {ready ? (
              <>
                {chat ? (
                  "Messages, recent chat history, jobs, metrics, profile, shared notes, resume names and attached text go"
                ) : (
                  <>
                    Send{" "}
                    {scanPages
                      ? scanPages === 1
                        ? "one scanned page"
                        : scanPages + " scanned pages"
                      : "your draft, job posting and selected notes"}
                  </>
                )}{" "}
                to {provider && names[provider]}.{" "}
                {provider === "codex"
                  ? "Uses your ChatGPT allowance."
                  : "API charges apply."}
              </>
            ) : (
              <>
                Sign in with <code>codex login</code> or add an API key to{" "}
                <code>backend/.env</code> and restart the backend.
              </>
            )}
          </DialogDescription>
        </DialogHeader>
        <div className="grid min-w-0 gap-2">
          {provider ? (
            <div className="grid min-w-0 gap-4">
              {providers.length > 1 && (
                <div
                  role="group"
                  aria-label="Provider"
                  className="doc-tabs flex-wrap"
                >
                  {providers.map(({ id }) => (
                    <button
                      key={id}
                      type="button"
                      className="flex flex-1 items-center justify-center gap-1.5"
                      aria-pressed={provider === id}
                      onClick={() => pick(id)}
                    >
                      {id === "codex" && <Terminal size={14} />}
                      {names[id]}
                    </button>
                  ))}
                </div>
              )}
              {children}
              <ModelPicker
                chat={chat}
                key={provider}
                provider={provider}
                scan={!!scanPages}
                saved={prefs?.selections?.[provider]}
                onClose={onClose}
                send={(choice) => {
                  save({
                    last: provider,
                    selections: { ...prefs?.selections, [provider]: choice },
                  })
                  send(choice)
                }}
              />
            </div>
          ) : (
            <>
              <a
                href="https://developers.openai.com/codex/cli/"
                target="_blank"
                rel="noreferrer"
                className="flex items-center justify-between rounded-lg border p-3 text-sm"
              >
                Install Codex CLI
                <ArrowUpRight size={16} />
              </a>
              <a
                href="https://platform.openai.com/api-keys"
                target="_blank"
                rel="noreferrer"
                className="flex items-center justify-between rounded-lg border p-3 text-sm"
              >
                <code>OPENAI_API_KEY</code>
                <ArrowUpRight size={16} />
              </a>
              <a
                href="https://platform.claude.com/settings/keys"
                target="_blank"
                rel="noreferrer"
                className="flex items-center justify-between rounded-lg border p-3 text-sm"
              >
                <code>ANTHROPIC_API_KEY</code>
                <ArrowUpRight size={16} />
              </a>
            </>
          )}
        </div>
        {!ready && (
          <Button variant="ghost" onClick={onClose}>
            Close setup
          </Button>
        )}
      </DialogContent>
    </Dialog>
  )
}
