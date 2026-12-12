"use client"

import { useEffect } from "react"
import { useForm } from "react-hook-form"
import { toast } from "sonner"
import { Button } from "@workspace/ui/components/button"
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@workspace/ui/components/dialog"
import { Input } from "@workspace/ui/components/input"
import { Label } from "@workspace/ui/components/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@workspace/ui/components/select"
import { Textarea } from "@workspace/ui/components/textarea"
import { useContacts } from "@/hooks/useContacts"
import { fromDateTimeLocalValue, toDateTimeLocalValue } from "@/lib/datetime-local"
import { createAction, updateAction } from "@/services/actions.service"
import type { ActionPriority, ActionResponse, ActionStatus } from "@/types"

const NO_CONTACT = "__none__"

const PRIORITY_OPTIONS: { value: ActionPriority; label: string }[] = [
  { value: "low", label: "Low" },
  { value: "medium", label: "Medium" },
  { value: "high", label: "High" },
]

const STATUS_OPTIONS: { value: ActionStatus; label: string }[] = [
  { value: "open", label: "Open" },
  { value: "done", label: "Done" },
  { value: "cancelled", label: "Cancelled" },
]

interface Props {
  applicationId: number
  action?: ActionResponse | null
  open: boolean
  onOpenChange: (open: boolean) => void
  onSuccess: () => void
}

interface FormValues {
  title: string
  description: string
  dueDate: string
  remindAt: string
  priority: ActionPriority
  status: ActionStatus
  contactId: string
  checklist: string
}

function emptyValues(): FormValues {
  return {
    title: "",
    description: "",
    dueDate: "",
    remindAt: "",
    priority: "medium",
    status: "open",
    contactId: NO_CONTACT,
    checklist: "",
  }
}

export function ActionDialog({ applicationId, action, open, onOpenChange, onSuccess }: Props) {
  const isEdit = action != null
  const { data: contacts } = useContacts({ application_id: applicationId })

  const { register, handleSubmit, reset, setValue, watch, formState: { isSubmitting } } = useForm<FormValues>({
    defaultValues: emptyValues(),
  })

  useEffect(() => {
    if (!open) return
    if (action) {
      reset({
        title: action.title,
        description: action.description ?? "",
        dueDate: action.due_at ? action.due_at.slice(0, 10) : "",
        remindAt: action.remind_at ? toDateTimeLocalValue(action.remind_at) : "",
        priority: action.priority,
        status: action.status,
        contactId: action.contact_id != null ? String(action.contact_id) : NO_CONTACT,
        checklist: "",
      })
    } else {
      reset(emptyValues())
    }
  }, [open, action, reset])

  const priority = watch("priority")
  const status = watch("status")
  const contactId = watch("contactId")
  const dueDate = watch("dueDate")

  function applyReminderPreset(hoursBefore: number) {
    if (!dueDate) {
      toast.error("Set a deadline before choosing a reminder.")
      return
    }
    const deadline = new Date(`${dueDate}T23:59:00`)
    if (Number.isNaN(deadline.getTime())) {
      toast.error("The deadline date is invalid.")
      return
    }
    deadline.setTime(deadline.getTime() - hoursBefore * 60 * 60 * 1000)
    setValue("remindAt", toDateTimeLocalValue(deadline.toISOString()))
  }

  async function onSubmit(values: FormValues) {
    const title = values.title.trim()
    if (!title) {
      toast.error("Title is required")
      return
    }

    const due_at = values.dueDate ? `${values.dueDate}T23:59:00` : null
    const remind_at = values.remindAt ? fromDateTimeLocalValue(values.remindAt) : null
    if (due_at && remind_at && new Date(remind_at) > new Date(due_at)) {
      toast.error("Reminder must not be after the deadline.")
      return
    }

    const contact_id = values.contactId === NO_CONTACT ? null : Number(values.contactId)

    if (isEdit && action) {
      const result = await updateAction(action.id, {
        title,
        description: values.description.trim() || null,
        due_at,
        remind_at,
        priority: values.priority,
        status: values.status,
        contact_id,
      })
      if (result.error !== null) {
        toast.error(result.error)
      } else {
        toast.success("Action updated")
        onSuccess()
        onOpenChange(false)
      }
      return
    }

    const checklist = values.checklist
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean)

    const result = await createAction({
      application_id: applicationId,
      title,
      description: values.description.trim() || null,
      due_at,
      remind_at,
      priority: values.priority,
      status: values.status,
      contact_id,
      checklist,
    })
    if (result.error !== null) {
      toast.error(result.error)
    } else {
      toast.success("Action created")
      onSuccess()
      onOpenChange(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[min(90vh,720px)] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{isEdit ? "Edit Action" : "New Action"}</DialogTitle>
        </DialogHeader>

        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
          <div className="space-y-1">
            <Label htmlFor="action-title">Title</Label>
            <Input id="action-title" placeholder="e.g. Send salary expectation" {...register("title")} />
          </div>

          <div className="space-y-1">
            <Label htmlFor="action-description">Description</Label>
            <Textarea
              id="action-description"
              placeholder="What needs to happen, and any context…"
              rows={2}
              {...register("description")}
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <Label htmlFor="action-due">Deadline</Label>
              <Input id="action-due" type="date" {...register("dueDate")} />
            </div>
            <div className="space-y-1">
              <Label htmlFor="action-remind">Reminder</Label>
              <Input id="action-remind" type="datetime-local" {...register("remindAt")} />
            </div>
          </div>
          <div className="-mt-1 flex flex-wrap items-center gap-1">
            <span className="text-xs text-muted-foreground">Quick reminder:</span>
            <Button type="button" variant="outline" size="sm" onClick={() => applyReminderPreset(24)}>
              1 day before
            </Button>
            <Button type="button" variant="outline" size="sm" onClick={() => applyReminderPreset(2)}>
              2 hours before
            </Button>
            <Button type="button" variant="outline" size="sm" onClick={() => applyReminderPreset(0)}>
              At deadline
            </Button>
          </div>
          <p className="-mt-2 text-xs text-muted-foreground">
            The reminder cannot be later than the deadline. Browser notifications only fire while
            JobTracker is open in a tab; in-app reminders appear on every visit.
          </p>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <Label>Priority</Label>
              <Select value={priority} onValueChange={(v) => setValue("priority", v as ActionPriority)}>
                <SelectTrigger aria-label="Priority">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {PRIORITY_OPTIONS.map((option) => (
                    <SelectItem key={option.value} value={option.value}>
                      {option.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <Label>Status</Label>
              <Select value={status} onValueChange={(v) => setValue("status", v as ActionStatus)}>
                <SelectTrigger aria-label="Status">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {STATUS_OPTIONS.map((option) => (
                    <SelectItem key={option.value} value={option.value}>
                      {option.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>

          <div className="space-y-1">
            <Label>Contact</Label>
            <Select value={contactId} onValueChange={(v) => setValue("contactId", v)}>
              <SelectTrigger aria-label="Linked contact">
                <SelectValue placeholder="No contact" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={NO_CONTACT}>No contact</SelectItem>
                {contacts.map((contact) => (
                  <SelectItem key={contact.id} value={String(contact.id)}>
                    {contact.name}
                    {contact.role ? ` — ${contact.role}` : ""}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          {!isEdit && (
            <div className="space-y-1">
              <Label htmlFor="action-checklist">Checklist</Label>
              <Textarea
                id="action-checklist"
                placeholder={"One item per line, e.g.\nReview CV\nSend email"}
                rows={3}
                {...register("checklist")}
              />
              <p className="text-xs text-muted-foreground">Optional. You can tick and add items later.</p>
            </div>
          )}

          <Button type="submit" disabled={isSubmitting} className="w-full">
            {isSubmitting ? "Saving…" : isEdit ? "Save Changes" : "Create Action"}
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}
