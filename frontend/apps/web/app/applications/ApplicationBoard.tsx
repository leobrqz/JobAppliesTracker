"use client"

import { useMemo, useState } from "react"
import {
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  History,
  Pencil,
} from "lucide-react"
import { toast } from "sonner"
import { Badge } from "@workspace/ui/components/badge"
import { Button } from "@workspace/ui/components/button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@workspace/ui/components/select"
import { StageHistoryDialog } from "@/components/StageHistoryDialog"
import {
  STATUS_LABELS,
  STAGE_OPTIONS,
  WORK_MODE_LABELS,
} from "@/lib/application-options"
import {
  fromDateTimeLocalValue,
  nowDateTimeLocalValue,
} from "@/lib/datetime-local"
import { formatDate } from "@/lib/display"
import { usePreference } from "@/hooks/usePreference"
import { useStages } from "@/hooks/useStages"
import { advanceStage } from "@/services/applications.service"
import type { ApplicationResponse } from "@/types"

interface Props {
  data: ApplicationResponse[]
  platforms: Record<number, string>
  hasActiveFilters?: boolean
  onClearFilters?: () => void
  onEdit: (application: ApplicationResponse) => void
  onRefresh: (
    updater?: (current: ApplicationResponse[]) => ApplicationResponse[]
  ) => void
}

function stageSlug(stage: string): string {
  return stage.toLowerCase().replace(/[^a-z0-9]+/g, "-") || "stage"
}

export function ApplicationBoard({
  data,
  platforms,
  hasActiveFilters = false,
  onClearFilters,
  onEdit,
  onRefresh,
}: Props) {
  const [locale] = usePreference<string>("display.locale", "en-US")
  const { data: configuredStages } = useStages()
  const [historyAppId, setHistoryAppId] = useState<number | null>(null)
  const [movingId, setMovingId] = useState<number | null>(null)
  const [dragged, setDragged] = useState<ApplicationResponse | null>(null)
  const [target, setTarget] = useState<string | null>(null)
  const [hideEmpty, setHideEmpty] = usePreference("board.hideEmpty", false)
  function resetDrag() {
    setDragged(null)
    setTarget(null)
  }
  const [announcement, setAnnouncement] = useState("")

  const columns = useMemo(() => {
    const ordered =
      configuredStages.length > 0
        ? configuredStages.map((stage) => stage.name)
        : [...STAGE_OPTIONS]
    for (const application of data) {
      if (!ordered.includes(application.current_stage)) {
        ordered.push(application.current_stage)
      }
    }
    return ordered
  }, [configuredStages, data])

  const grouped = useMemo(() => {
    const map = new Map<string, ApplicationResponse[]>()
    for (const stage of columns) map.set(stage, [])
    for (const application of data) {
      const list = map.get(application.current_stage) ?? []
      list.push(application)
      map.set(application.current_stage, list)
    }
    return map
  }, [columns, data])

  async function move(application: ApplicationResponse, target: string) {
    if (target === application.current_stage || movingId !== null) return
    const previous = application.current_stage
    setMovingId(application.id)
    setAnnouncement(`Moving ${application.job_title} to ${target}.`)
    onRefresh((current) =>
      current.map((item) =>
        item.id === application.id ? { ...item, current_stage: target } : item
      )
    )

    const result = await advanceStage(application.id, {
      stage: target,
      // The API stores naive wall-clock time; toISOString() would shift the
      // entry by the browser offset and distort stage durations.
      date: fromDateTimeLocalValue(nowDateTimeLocalValue()),
    })
    setMovingId(null)
    if (result.error) {
      toast.error(result.error)
      setAnnouncement(
        `Could not move ${application.job_title}. It is back in ${previous}.`
      )
      onRefresh()
      return
    }
    toast.success(`${application.job_title} moved to ${target}`)
    setAnnouncement(`${application.job_title} moved to ${target}.`)
    onRefresh()
  }

  function neighbour(stage: string, offset: number): string | null {
    const index = columns.indexOf(stage)
    const target = index + offset
    return target >= 0 && target < columns.length
      ? (columns[target] ?? null)
      : null
  }

  if (data.length === 0) {
    return (
      <div className="rounded-md border bg-card py-10 text-center text-sm text-muted-foreground">
        {hasActiveFilters ? (
          <span className="inline-flex flex-wrap items-center justify-center gap-2">
            No applications match these filters.
            {onClearFilters && (
              <Button
                variant="link"
                size="sm"
                className="h-auto p-0"
                onClick={onClearFilters}
              >
                Clear filters
              </Button>
            )}
          </span>
        ) : (
          "No applications."
        )}
      </div>
    )
  }

  return (
    <div className="space-y-2">
      <p className="sr-only" role="status" aria-live="polite">
        {announcement}
      </p>
      <div className="flex justify-end text-xs text-muted-foreground">
        <label className="flex cursor-pointer items-center gap-2 py-2">
          <input
            type="checkbox"
            className="size-4 accent-primary"
            checked={hideEmpty}
            onChange={(event) => setHideEmpty(event.target.checked)}
          />
          Hide empty stages
        </label>
      </div>
      <p id="board-keyboard-help" className="sr-only">
        Each application card has previous and next stage buttons and a stage
        selector. Use Tab to move through the cards and buttons; the board
        scrolls horizontally with the arrow keys.
      </p>
      <div
        className="flex snap-x gap-3 overflow-x-auto rounded-sm pb-3 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
        role="region"
        aria-label="Applications Kanban board"
        aria-describedby="board-keyboard-help"
        tabIndex={0}
      >
        {columns.map((stage) => {
          const applications = grouped.get(stage) ?? []
          if (hideEmpty && !applications.length) return null
          const headingId = `board-stage-${stageSlug(stage)}`
          return (
            <section
              key={stage}
              aria-labelledby={headingId}
              data-drop={target === stage && dragged?.current_stage !== stage}
              onDragOver={(event) => {
                if (!dragged) return
                event.preventDefault()
                event.dataTransfer.dropEffect = "move"
                setTarget(stage)
              }}
              onDragLeave={(event) => {
                if (
                  !event.currentTarget.contains(
                    event.relatedTarget as Node | null
                  )
                )
                  setTarget(null)
              }}
              onDrop={(event) => {
                if (!dragged) return
                event.preventDefault()
                void move(dragged, stage)
                resetDrag()
              }}
              className="stage-column flex w-72 min-w-72 snap-start flex-col rounded-md border bg-muted/30"
            >
              <header className="flex items-center justify-between gap-2 border-b px-3 py-2">
                <h2
                  id={headingId}
                  className="truncate text-sm font-semibold capitalize"
                >
                  {stage}
                </h2>
                <Badge
                  variant="secondary"
                  aria-label={`${applications.length} applications`}
                >
                  {applications.length}
                </Badge>
              </header>

              <ul
                className="flex min-h-24 flex-col gap-2 p-2"
                aria-labelledby={headingId}
              >
                {applications.map((application) => {
                  const previous = neighbour(stage, -1)
                  const next = neighbour(stage, 1)
                  const busy = movingId === application.id
                  return (
                    <li
                      key={application.id}
                      className="rounded-lg border bg-card p-3 shadow-sm transition-colors focus-within:border-primary/60 hover:border-primary/60"
                      aria-busy={busy}
                      data-dragging={dragged?.id === application.id}
                      draggable={!application.archived_at && movingId === null}
                      onDragStart={(event) => {
                        event.dataTransfer.effectAllowed = "move"
                        event.dataTransfer.setData(
                          "text/plain",
                          String(application.id)
                        )
                        setDragged(application)
                      }}
                      onDragEnd={resetDrag}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <button
                            type="button"
                            className="block max-w-full truncate text-left text-sm font-medium hover:underline"
                            onClick={() => onEdit(application)}
                            aria-label={`Edit ${application.job_title}`}
                          >
                            {application.job_title}
                          </button>
                          <p className="truncate text-xs text-muted-foreground">
                            {application.company || "No company"}
                          </p>
                        </div>
                        {application.status === "saved" && (
                          <Badge
                            variant="secondary"
                            className="shrink-0 text-[10px]"
                          >
                            Saved
                          </Badge>
                        )}
                      </div>

                      <div className="mt-2 flex flex-wrap items-center gap-1">
                        <Badge variant="outline">
                          {STATUS_LABELS[application.status] ??
                            application.status}
                        </Badge>
                        {application.work_mode && (
                          <Badge variant="outline">
                            {WORK_MODE_LABELS[application.work_mode] ??
                              application.work_mode}
                          </Badge>
                        )}
                        <span className="text-xs text-muted-foreground tabular-nums">
                          {formatDate(application.applied_at, locale)}
                        </span>
                      </div>

                      <p className="mt-1 truncate text-xs text-muted-foreground">
                        {platforms[application.platform_id] ??
                          "Unknown platform"}
                      </p>

                      <div className="mt-3 flex flex-wrap items-center gap-1">
                        <Button
                          variant="outline"
                          size="icon"
                          className="size-7"
                          disabled={!previous || busy}
                          onClick={() =>
                            previous && move(application, previous)
                          }
                          aria-label={`Move ${application.job_title} to previous stage${previous ? ` (${previous})` : ""}`}
                        >
                          <ChevronLeft />
                        </Button>
                        <Button
                          variant="outline"
                          size="icon"
                          className="size-7"
                          disabled={!next || busy}
                          onClick={() => next && move(application, next)}
                          aria-label={`Move ${application.job_title} to next stage${next ? ` (${next})` : ""}`}
                        >
                          <ChevronRight />
                        </Button>

                        <Select
                          value={application.current_stage}
                          onValueChange={(value) => move(application, value)}
                          disabled={busy}
                        >
                          <SelectTrigger
                            className="h-7 w-32 text-xs"
                            aria-label={`Move ${application.job_title} to stage`}
                          >
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            {columns.map((option) => (
                              <SelectItem key={option} value={option}>
                                {option}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>

                        <Button
                          variant="ghost"
                          size="icon"
                          className="ml-auto size-7"
                          onClick={() => setHistoryAppId(application.id)}
                          aria-label={`Stage history for ${application.job_title}`}
                        >
                          <History />
                        </Button>
                        <Button
                          variant="ghost"
                          size="icon"
                          className="size-7"
                          onClick={() => onEdit(application)}
                          aria-label={`Edit ${application.job_title}`}
                        >
                          <Pencil />
                        </Button>
                        {application.application_url && (
                          <Button
                            variant="ghost"
                            size="icon"
                            className="size-7"
                            asChild
                          >
                            <a
                              href={application.application_url}
                              target="_blank"
                              rel="noopener noreferrer"
                              aria-label={`Open posting for ${application.job_title}`}
                            >
                              <ExternalLink />
                            </a>
                          </Button>
                        )}
                      </div>
                    </li>
                  )
                })}
              </ul>
            </section>
          )
        })}
      </div>

      {historyAppId !== null && (
        <StageHistoryDialog
          applicationId={historyAppId}
          open={historyAppId !== null}
          onOpenChange={(open) => {
            if (!open) setHistoryAppId(null)
          }}
          onStageChanged={() => onRefresh()}
        />
      )}
    </div>
  )
}
