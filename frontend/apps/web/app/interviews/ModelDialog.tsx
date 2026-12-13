"use client"

import { useEffect, useState } from "react"
import { LoaderCircle, Terminal } from "lucide-react"
import { Button } from "@workspace/ui/components/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@workspace/ui/components/dialog"
import { studio, type ModelCatalog } from "@/services/studio.service"
import type { Choice, ProviderOption } from "./service"
import { fieldClass, providerLabel } from "./utils"

export function ModelDialog({
  providers,
  value,
  onSelect,
  onClose,
}: {
  providers: ProviderOption[]
  value: Choice
  onSelect: (choice: Choice) => void
  onClose: () => void
}) {
  const real = providers.filter((provider) => provider.id !== "offline")
  const initial =
    value.provider === "offline" ||
    real.some((provider) => provider.id === value.provider)
      ? value.provider
      : (real[0]?.id ?? "offline")
  const [provider, setProvider] = useState(initial)
  const [selected, setSelected] = useState(
    value.provider === initial ? value.model : ""
  )
  const [effort, setEffort] = useState(
    value.provider === initial ? (value.effort ?? "") : ""
  )
  const [loaded, setLoaded] = useState<{ provider: string; attempt: number; catalog?: ModelCatalog; error?: string }>()
  const [attempt, retry] = useState(0)

  useEffect(() => {
    if (provider === "offline") return
    const controller = new AbortController()
    void studio<ModelCatalog>("models/" + provider, {}, controller.signal).then(
      (result) => {
        if (controller.signal.aborted) return
        if (!result.data) {
          setLoaded({ provider, attempt, error: result.error })
          return
        }
        setLoaded({ provider, attempt, catalog: result.data })
      }
    )
    return () => controller.abort()
  }, [provider, attempt])

  const current = loaded?.provider === provider && loaded.attempt === attempt ? loaded : undefined
  const catalog = current?.catalog
  const error = current?.error ?? ""
  const saved = value.provider === provider ? value : undefined
  const model =
    catalog?.models.find((item) => item.id === (selected || saved?.model)) ??
    catalog?.models.find((item) => item.id === catalog.defaultModel) ??
    catalog?.models[0]
  const preferred =
    effort || (saved?.model === model?.id ? saved?.effort : undefined)
  const level =
    model?.efforts.find((item) => item === preferred) ??
    model?.efforts.find((item) => item === model.defaultEffort) ??
    model?.efforts[0]

  function choose(id: string) {
    setProvider(id)
    setSelected("")
    setEffort("")
  }

  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose()
      }}
    >
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Generation model</DialogTitle>
          <DialogDescription>
            Submitted questions, answers, offer details or job context may be
            sent to the selected provider. Profile experience is used for
            question generation and STAR preparation. Contacts and private
            notes are never included; offline practice stays on this device.
          </DialogDescription>
        </DialogHeader>

        <div className="grid min-w-0 gap-4">
          <div className="grid gap-2">
            <span className="text-xs font-medium text-muted-foreground">
              Provider
            </span>
            <div className="flex flex-wrap gap-2" role="group" aria-label="Provider">
              <Button
                type="button"
                size="sm"
                variant={provider === "offline" ? "secondary" : "outline"}
                aria-pressed={provider === "offline"}
                onClick={() => choose("offline")}
              >
                Offline
              </Button>
              {real.map((option) => (
                <Button
                  key={option.id}
                  type="button"
                  size="sm"
                  variant={provider === option.id ? "secondary" : "outline"}
                  aria-pressed={provider === option.id}
                  onClick={() => choose(option.id)}
                >
                  {option.id === "codex" && <Terminal />}
                  {providerLabel(option.id)}
                </Button>
              ))}
            </div>
          </div>

          {provider === "offline" ? (
            <div className="grid gap-1.5 rounded-lg border bg-muted/40 p-3 text-sm leading-relaxed">
              <strong className="font-medium">Offline question bank</strong>
              <p className="text-muted-foreground">
                Uses deterministic local questions and feedback. Nothing leaves
                this device.
              </p>
            </div>
          ) : error ? (
            <div
              role="alert"
              className="flex flex-wrap items-center gap-3 rounded-lg border p-3 text-sm"
            >
              <span className="min-w-0 flex-1">{error}</span>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => retry((value) => value + 1)}
              >
                Retry
              </Button>
            </div>
          ) : !model ? (
            <div
              role="status"
              className="flex h-16 items-center justify-center gap-2 text-sm text-muted-foreground"
            >
              <LoaderCircle className="motion-safe:animate-spin" />
              Loading models…
            </div>
          ) : (
            <div className="grid min-w-0 gap-3 sm:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
              <label className="grid min-w-0 gap-1.5 text-sm font-medium">
                Model
                <select
                  className={fieldClass}
                  value={model.id}
                  onChange={(event) => {
                    setSelected(event.target.value)
                    setEffort("")
                  }}
                >
                  {catalog?.models.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="grid min-w-0 gap-1.5 text-sm font-medium">
                Effort
                <select
                  className={fieldClass}
                  value={level ?? ""}
                  disabled={!level}
                  onChange={(event) => setEffort(event.target.value)}
                >
                  {!level && <option value="">Default</option>}
                  {model.efforts.map((item) => (
                    <option key={item} value={item}>
                      {item === "xhigh"
                        ? "Extra high"
                        : item.charAt(0).toUpperCase() + item.slice(1)}
                    </option>
                  ))}
                </select>
              </label>
            </div>
          )}

          {!real.length && (
            <p className="text-xs text-muted-foreground">
              No AI provider is connected. Offline practice, feedback, STAR
              preparation and follow-ups are fully available.
            </p>
          )}
        </div>

        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            disabled={provider !== "offline" && !model}
            onClick={() => {
              if (provider === "offline") {
                onSelect({ provider: "offline", model: "" })
                return
              }
              if (!model) return
              onSelect({
                provider,
                model: model.id,
                ...(level ? { effort: level } : {}),
              })
            }}
          >
            Use model
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
