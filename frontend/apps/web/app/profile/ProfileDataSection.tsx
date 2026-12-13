"use client"

import { useState } from "react"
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
import { Button } from "@workspace/ui/components/button"
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@workspace/ui/components/card"
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@workspace/ui/components/dialog"
import { Input } from "@workspace/ui/components/input"
import { Label } from "@workspace/ui/components/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@workspace/ui/components/select"
import { Copy, Pencil, Plus, Trash2, ContactRound, Text } from "lucide-react"
import { fields } from "./ProfileEditor"
import { Skeleton } from "@workspace/ui/components/skeleton"
import type { useProfileData } from "@/hooks/useProfileData"
import {
  createProfileData,
  deleteProfileData,
  updateProfileData,
} from "@/services/profile-data.service"
import type { ProfileDataResponse } from "@/types"

const TYPE_OPTIONS = ["text", "link", "email"]

const PRESET_LABELS = new Set(fields.map((f) => f.label))
interface EntryFormState {
  label: string
  value: string
  type: string
}

const DEFAULT_FORM: EntryFormState = { label: "", value: "", type: "text" }

export function ProfileDataSection({
  profile,
  onEdit,
}: {
  profile: ReturnType<typeof useProfileData>
  onEdit: (label: string) => void
}) {
  const { data, isLoading, error, refetch } = profile
  const [formOpen, setFormOpen] = useState(false)
  const [editTarget, setEditTarget] = useState<ProfileDataResponse | null>(null)
  const [form, setForm] = useState<EntryFormState>(DEFAULT_FORM)

  function openCreate() {
    setEditTarget(null)
    setForm(DEFAULT_FORM)
    setFormOpen(true)
  }

  function openEdit(entry: ProfileDataResponse) {
    setEditTarget(entry)
    setForm({
      label: entry.label,
      value: entry.value,
      type: entry.type,
    })
    setFormOpen(true)
  }

  function closeForm() {
    setFormOpen(false)
    setEditTarget(null)
  }

  const [busy, setBusy] = useState(false)
  async function handleSave() {
    if (busy) return
    if (
      PRESET_LABELS.has(form.label.trim()) ||
      data.some((e) => e.label === form.label.trim() && e.id !== editTarget?.id)
    ) {
      toast.error("Choose a unique field name")
      return
    }
    if (!form.label.trim() || !form.value.trim()) {
      toast.error("Label and value are required")
      return
    }

    setBusy(true)
    try {
      if (editTarget) {
        const result = await updateProfileData(editTarget.id, {
          label: form.label.trim(),
          value: form.value.trim(),
          type: form.type,
        })
        if (result.error) {
          toast.error(result.error)
          return
        }
        toast.success("Entry updated")
      } else {
        const result = await createProfileData({
          label: form.label.trim(),
          value: form.value.trim(),
          type: form.type,
        })
        if (result.error) {
          toast.error(result.error)
          return
        }
        toast.success("Entry saved")
      }

      closeForm()
      refetch()
    } finally {
      setBusy(false)
    }
  }

  async function handleCopy(value: string) {
    try {
      await navigator.clipboard.writeText(value)
      toast.success("Copied to clipboard")
    } catch {
      toast.error("Failed to copy")
    }
  }

  async function handleDelete(id: number) {
    const result = await deleteProfileData(id)
    if (result.error) toast.error(result.error)
    else {
      toast.success("Entry deleted")
      refetch()
    }
  }

  const dataMap = new Map(data.map((e) => [e.label, e]))
  const customEntries = data.filter((e) => !PRESET_LABELS.has(e.label))

  return (
    <Card className="details">
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle>
            <ContactRound />
            Personal details
          </CardTitle>
          <Button
            size="sm"
            variant="outline"
            disabled={isLoading || !!error}
            onClick={openCreate}
          >
            <Plus />
            Custom field
          </Button>
        </div>
      </CardHeader>
      <CardContent>
        {isLoading ? (
          <Skeleton className="h-60 w-full" />
        ) : error ? (
          <div role="alert">
            Could not load your details.{" "}
            <Button variant="link" onClick={refetch}>
              Retry
            </Button>
          </div>
        ) : (
          [
            ...fields,
            ...customEntries.map((e) => ({ label: e.label, icon: Text })),
          ].map(({ label, icon: Icon }) => {
            const entry = dataMap.get(label)
            const edit = () =>
              entry && !PRESET_LABELS.has(label)
                ? openEdit(entry)
                : onEdit(label)
            return (
              <div className="detail-row" key={label}>
                <button className="detail-field" onClick={edit}>
                  <Icon />
                  <span className="min-w-0">
                    <span>{label}</span>
                    {entry && (
                      <strong title={entry.value}>{entry.value}</strong>
                    )}
                  </span>
                </button>
                {entry ? (
                  <div className="flex">
                    <Button
                      size="icon"
                      variant="ghost"
                      onClick={() => handleCopy(entry.value)}
                      aria-label={"Copy " + label}
                      title="Copy"
                    >
                      <Copy />
                    </Button>
                    <Button
                      size="icon"
                      variant="ghost"
                      onClick={edit}
                      aria-label={"Edit " + label}
                      title="Edit"
                    >
                      <Pencil />
                    </Button>
                    <AlertDialog>
                      <AlertDialogTrigger asChild>
                        <Button
                          size="icon"
                          variant="ghost"
                          aria-label={"Delete " + label}
                          title="Delete"
                          className="hover:text-destructive"
                        >
                          <Trash2 />
                        </Button>
                      </AlertDialogTrigger>
                      <AlertDialogContent>
                        <AlertDialogHeader>
                          <AlertDialogTitle>Delete {label}?</AlertDialogTitle>
                          <AlertDialogDescription>
                            This profile entry will be permanently deleted.
                          </AlertDialogDescription>
                        </AlertDialogHeader>
                        <AlertDialogFooter>
                          <AlertDialogCancel>Cancel</AlertDialogCancel>
                          <AlertDialogAction
                            className="bg-destructive"
                            onClick={() => handleDelete(entry.id)}
                          >
                            Delete
                          </AlertDialogAction>
                        </AlertDialogFooter>
                      </AlertDialogContent>
                    </AlertDialog>
                  </div>
                ) : (
                  <Button
                    variant="ghost"
                    size="sm"
                    className="text-muted-foreground hover:text-primary"
                    aria-label={"Add " + label}
                    onClick={edit}
                  >
                    <Plus />
                    Add
                  </Button>
                )}
              </div>
            )
          })
        )}
      </CardContent>

      <Dialog
        open={formOpen}
        onOpenChange={(open) => {
          if (!open) closeForm()
        }}
      >
        <DialogContent className="max-w-sm">
          <DialogHeader>
            <DialogTitle>
              {editTarget ? `Edit — ${form.label}` : "New Custom Entry"}
            </DialogTitle>
          </DialogHeader>
          <div className="flex flex-col gap-3">
            <div className="flex flex-col gap-1">
              <Label htmlFor="pd-label">Label</Label>
              <Input
                autoFocus
                id="pd-label"
                value={form.label}
                onChange={(e) =>
                  setForm((f) => ({ ...f, label: e.target.value }))
                }
                placeholder="e.g. Location"
              />
            </div>
            <div className="flex flex-col gap-1">
              <Label htmlFor="pd-value">Value</Label>
              <Input
                id="pd-value"
                value={form.value}
                onChange={(e) =>
                  setForm((f) => ({ ...f, value: e.target.value }))
                }
              />
            </div>

            <div className="flex flex-col gap-1">
              <Label>Type</Label>
              <Select
                value={form.type}
                onValueChange={(v) => setForm((f) => ({ ...f, type: v }))}
              >
                <SelectTrigger aria-label="Type">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {TYPE_OPTIONS.map((t) => (
                    <SelectItem key={t} value={t}>
                      {t}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="flex justify-end gap-2 pt-1">
              <Button variant="outline" onClick={closeForm}>
                Cancel
              </Button>
              <Button disabled={busy} onClick={handleSave}>
                {editTarget ? "Save" : "Add"}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </Card>
  )
}
