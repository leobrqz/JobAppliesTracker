"use client"

import { useEffect, useMemo, useState } from "react"
import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react"
import { toast } from "sonner"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@workspace/ui/components/alert-dialog"
import { Badge } from "@workspace/ui/components/badge"
import { Button } from "@workspace/ui/components/button"
import { Card, CardContent, CardHeader, CardTitle } from "@workspace/ui/components/card"
import { Input } from "@workspace/ui/components/input"
import { useStages } from "@/hooks/useStages"
import { createStage, deleteStage, reorderStages, updateStage } from "@/services/stages.service"

export function StagesSettingsCard() {
  const { data, isLoading, error, refetch } = useStages()
  const [names, setNames] = useState<Record<number, string>>({})
  const [newStage, setNewStage] = useState("")
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    setNames(Object.fromEntries(data.map((stage) => [stage.id, stage.name])))
  }, [data])

  const ordered = useMemo(
    () => [...data].sort((a, b) => a.position - b.position || a.id - b.id),
    [data],
  )

  async function handleAdd() {
    const value = newStage.trim()
    if (!value) {
      toast.error("Enter a stage name first.")
      return
    }
    setBusy(true)
    const result = await createStage(value)
    setBusy(false)
    if (result.error || !result.data) {
      toast.error(result.error ?? "Could not add the stage")
      return
    }
    toast.success(`Stage "${result.data.name}" added`)
    setNewStage("")
    await refetch()
  }

  async function handleRename(id: number) {
    const value = (names[id] ?? "").trim()
    if (!value) {
      toast.error("Stage name cannot be blank.")
      return
    }
    setBusy(true)
    const result = await updateStage(id, { name: value })
    setBusy(false)
    if (result.error) {
      toast.error(result.error)
      return
    }
    toast.success("Stage renamed; history entries were updated")
    await refetch()
  }

  async function handleMove(id: number, direction: -1 | 1) {
    const index = ordered.findIndex((stage) => stage.id === id)
    const target = index + direction
    if (target < 0 || target >= ordered.length) return
    const ids = ordered.map((stage) => stage.id)
    const a = ids[index]
    const b = ids[target]
    if (a === undefined || b === undefined) return
    ids[index] = b
    ids[target] = a
    setBusy(true)
    const result = await reorderStages(ids)
    setBusy(false)
    if (result.error) {
      toast.error(result.error)
      return
    }
    await refetch()
  }

  async function handleDelete(id: number) {
    setBusy(true)
    const result = await deleteStage(id)
    setBusy(false)
    if (result.error) {
      toast.error(result.error)
      return
    }
    toast.success("Stage deleted")
    await refetch()
  }

  return (
    <Card id="pipeline-stages">
      <CardHeader>
        <div className="space-y-1">
          <CardTitle className="text-base">Pipeline stages</CardTitle>
          <p className="text-xs text-muted-foreground">
            Rename stages freely: every application and history entry follows the new name. Stages that
            are still in use cannot be deleted, so the history is never lost.
          </p>
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        {isLoading ? (
          <p className="text-sm text-muted-foreground">Loading stages…</p>
        ) : error ? (
          <p className="text-sm text-destructive">Failed to load stages: {error}</p>
        ) : (
          <div className="flex flex-col gap-2">
            {ordered.map((stage, index) => {
              const value = names[stage.id] ?? stage.name
              const changed = value.trim() !== stage.name
              return (
                <div key={stage.id} className="flex flex-wrap items-center gap-2">
                  <Badge variant="outline" className="w-8 justify-center tabular-nums">
                    {index + 1}
                  </Badge>
                  <Input
                    aria-label={`Name of stage ${stage.name}`}
                    value={value}
                    onChange={(event) =>
                      setNames((current) => ({ ...current, [stage.id]: event.target.value }))
                    }
                    className="h-8 w-48"
                  />
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={!changed || busy}
                    onClick={() => handleRename(stage.id)}
                  >
                    Save
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8"
                    aria-label={`Move ${stage.name} up`}
                    disabled={index === 0 || busy}
                    onClick={() => handleMove(stage.id, -1)}
                  >
                    <ArrowUp />
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8"
                    aria-label={`Move ${stage.name} down`}
                    disabled={index === ordered.length - 1 || busy}
                    onClick={() => handleMove(stage.id, 1)}
                  >
                    <ArrowDown />
                  </Button>
                  <span className="text-xs text-muted-foreground">
                    {stage.count} application{stage.count === 1 ? "" : "s"}
                  </span>
                  <AlertDialog>
                    <AlertDialogTrigger asChild>
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        className="h-8 w-8 text-destructive hover:text-destructive"
                        aria-label={`Delete ${stage.name}`}
                        disabled={stage.count > 0 || ordered.length <= 1 || busy}
                        title={
                          stage.count > 0
                            ? "Rename this stage instead; it still has applications or history."
                            : ordered.length <= 1
                              ? "At least one stage is required."
                              : undefined
                        }
                      >
                        <Trash2 />
                      </Button>
                    </AlertDialogTrigger>
                    <AlertDialogContent>
                      <AlertDialogHeader>
                        <AlertDialogTitle>Delete the “{stage.name}” stage?</AlertDialogTitle>
                        <AlertDialogDescription>
                          This stage is unused, so removing it keeps every application and history entry
                          intact.
                        </AlertDialogDescription>
                      </AlertDialogHeader>
                      <AlertDialogFooter>
                        <AlertDialogCancel>Cancel</AlertDialogCancel>
                        <AlertDialogAction onClick={() => handleDelete(stage.id)}>Delete</AlertDialogAction>
                      </AlertDialogFooter>
                    </AlertDialogContent>
                  </AlertDialog>
                </div>
              )
            })}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2 border-t pt-3">
          <Input
            aria-label="New stage name"
            placeholder="New stage name, e.g. technical interview"
            value={newStage}
            onChange={(event) => setNewStage(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault()
                handleAdd()
              }
            }}
            className="h-8 w-72"
          />
          <Button type="button" size="sm" onClick={handleAdd} disabled={busy}>
            <Plus data-icon="inline-start" />
            Add stage
          </Button>
        </div>
      </CardContent>
    </Card>
  )
}
