"use client"

import { useState } from "react"
import { toast } from "sonner"
import {
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  Clock,
  ExternalLink,
  ListTodo,
  Mail,
  Pencil,
  Phone,
  Plus,
  Trash2,
  UserRound,
} from "lucide-react"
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
import { Checkbox } from "@workspace/ui/components/checkbox"
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@workspace/ui/components/dialog"
import { Input } from "@workspace/ui/components/input"
import { Separator } from "@workspace/ui/components/separator"
import { useActions } from "@/hooks/useActions"
import { useContacts } from "@/hooks/useContacts"
import { usePreference } from "@/hooks/usePreference"
import { formatDate, formatDateTime, type TimeFormat } from "@/lib/display"
import { emitRemindersChanged } from "@/lib/reminders"
import {
  addChecklistItem,
  deleteAction,
  deleteChecklistItem,
  updateAction,
  updateChecklistItem,
} from "@/services/actions.service"
import { deleteContact } from "@/services/contacts.service"
import type { ActionResponse, ContactResponse } from "@/types"
import { ActionDialog } from "./ActionDialog"
import { ContactDialog } from "./ContactDialog"

interface Props {
  applicationId: number
  applicationLabel: string
  open: boolean
  onOpenChange: (open: boolean) => void
  onRefresh?: () => void
}

const PRIORITY_LABELS: Record<string, string> = {
  low: "Low",
  medium: "Medium",
  high: "High",
}

function isOverdue(action: ActionResponse): boolean {
  return (
    action.status === "open" &&
    action.due_at != null &&
    new Date(action.due_at).getTime() < Date.now()
  )
}

function dueLabel(action: ActionResponse, locale: string, timeFormat: TimeFormat): string | null {
  if (!action.due_at) return null
  const endsAtMidnight = action.due_at.slice(11, 16) === "23:59"
  return endsAtMidnight
    ? formatDate(action.due_at, locale)
    : formatDateTime(action.due_at, locale, timeFormat)
}

export function JobWorkspaceDialog({
  applicationId,
  applicationLabel,
  open,
  onOpenChange,
  onRefresh,
}: Props) {
  const [locale] = usePreference<string>("display.locale", "en-US")
  const [timeFormat] = usePreference<TimeFormat>("display.timeFormat", "12h")

  const {
    data: actions,
    isLoading: actionsLoading,
    error: actionsError,
    refetch: refetchActions,
  } = useActions({ application_id: applicationId })
  const {
    data: contacts,
    isLoading: contactsLoading,
    error: contactsError,
    refetch: refetchContacts,
  } = useContacts({ application_id: applicationId })

  const [actionDialogOpen, setActionDialogOpen] = useState(false)
  const [editingAction, setEditingAction] = useState<ActionResponse | null>(null)
  const [contactDialogOpen, setContactDialogOpen] = useState(false)
  const [editingContact, setEditingContact] = useState<ContactResponse | null>(null)

  const openActions = actions.filter((action) => action.status === "open").length
  const overdue = actions.filter(isOverdue).length

  async function toggleAction(action: ActionResponse, done: boolean) {
    const result = await updateAction(action.id, { status: done ? "done" : "open" })
    if (result.error !== null) {
      toast.error(result.error)
    } else {
      toast.success(done ? "Action completed" : "Action reopened")
      refetchActions()
      emitRemindersChanged()
      onRefresh?.()
    }
  }

  async function removeAction(action: ActionResponse) {
    const result = await deleteAction(action.id)
    if (result.error !== null) {
      toast.error(result.error)
    } else {
      toast.success("Action deleted")
      refetchActions()
      emitRemindersChanged()
      onRefresh?.()
    }
  }

  async function removeContact(contact: ContactResponse) {
    const result = await deleteContact(contact.id)
    if (result.error !== null) {
      toast.error(result.error)
    } else {
      toast.success("Contact deleted")
      refetchContacts()
    }
  }

  async function toggleChecklistItem(action: ActionResponse, itemId: number, done: boolean) {
    const result = await updateChecklistItem(action.id, itemId, { done })
    if (result.error !== null) {
      toast.error(result.error)
    } else {
      refetchActions()
    }
  }

  async function addItem(action: ActionResponse, label: string) {
    const result = await addChecklistItem(action.id, { label })
    if (result.error !== null) {
      toast.error(result.error)
      return false
    }
    refetchActions()
    return true
  }

  async function removeItem(action: ActionResponse, itemId: number) {
    const result = await deleteChecklistItem(action.id, itemId)
    if (result.error !== null) {
      toast.error(result.error)
    } else {
      refetchActions()
    }
  }

  return (
    <>
      <Dialog open={open} onOpenChange={onOpenChange}>
        <DialogContent className="max-h-[min(92vh,780px)] overflow-y-auto sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle className="text-left">Actions &amp; Contacts</DialogTitle>
            <p className="truncate text-sm text-muted-foreground">{applicationLabel}</p>
          </DialogHeader>

          <section aria-labelledby="workspace-actions-heading" className="space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <h3 id="workspace-actions-heading" className="flex items-center gap-2 text-sm font-semibold">
                <ListTodo className="size-4" aria-hidden />
                Actions
                <Badge variant="secondary">{actions.length}</Badge>
              </h3>
              {openActions > 0 && (
                <span className="text-xs text-muted-foreground">{openActions} open</span>
              )}
              {overdue > 0 && (
                <Badge variant="destructive" className="gap-1">
                  <AlertTriangle className="size-3" aria-hidden />
                  {overdue} overdue
                </Badge>
              )}
              <Button
                size="sm"
                variant="outline"
                className="ml-auto"
                onClick={() => {
                  setEditingAction(null)
                  setActionDialogOpen(true)
                }}
              >
                <Plus data-icon="inline-start" />
                New action
              </Button>
            </div>

            {actionsLoading && actions.length === 0 ? (
              <p role="status" className="py-4 text-center text-sm text-muted-foreground">
                Loading actions…
              </p>
            ) : actionsError ? (
              <p className="text-sm text-destructive">Failed to load actions: {actionsError}</p>
            ) : actions.length === 0 ? (
              <div className="rounded-md border border-dashed p-6 text-center">
                <ListTodo className="mx-auto size-6 text-muted-foreground" aria-hidden />
                <p className="mt-2 text-sm font-medium">No actions yet</p>
                <p className="mt-1 text-sm text-muted-foreground">
                  Track what is next for this job: a follow-up email, a deadline, a reminder.
                </p>
              </div>
            ) : (
              <div className="flex flex-col gap-2">
                {actions.map((action) => (
                  <ActionCard
                    key={action.id}
                    action={action}
                    locale={locale}
                    timeFormat={timeFormat}
                    onToggle={toggleAction}
                    onEdit={(item) => {
                      setEditingAction(item)
                      setActionDialogOpen(true)
                    }}
                    onDelete={removeAction}
                    onToggleItem={toggleChecklistItem}
                    onAddItem={addItem}
                    onDeleteItem={removeItem}
                  />
                ))}
              </div>
            )}
          </section>

          <Separator />

          <section aria-labelledby="workspace-contacts-heading" className="space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <h3 id="workspace-contacts-heading" className="flex items-center gap-2 text-sm font-semibold">
                <UserRound className="size-4" aria-hidden />
                Contacts
                <Badge variant="secondary">{contacts.length}</Badge>
              </h3>
              <Button
                size="sm"
                variant="outline"
                className="ml-auto"
                onClick={() => {
                  setEditingContact(null)
                  setContactDialogOpen(true)
                }}
              >
                <Plus data-icon="inline-start" />
                New contact
              </Button>
            </div>

            {contactsLoading && contacts.length === 0 ? (
              <p role="status" className="py-4 text-center text-sm text-muted-foreground">
                Loading contacts…
              </p>
            ) : contactsError ? (
              <p className="text-sm text-destructive">Failed to load contacts: {contactsError}</p>
            ) : contacts.length === 0 ? (
              <div className="rounded-md border border-dashed p-6 text-center">
                <UserRound className="mx-auto size-6 text-muted-foreground" aria-hidden />
                <p className="mt-2 text-sm font-medium">No contacts yet</p>
                <p className="mt-1 text-sm text-muted-foreground">
                  Keep recruiters and hiring managers in one place, linked to this job.
                </p>
              </div>
            ) : (
              <div className="grid gap-2 sm:grid-cols-2">
                {contacts.map((contact) => (
                  <ContactCard
                    key={contact.id}
                    contact={contact}
                    onEdit={(item) => {
                      setEditingContact(item)
                      setContactDialogOpen(true)
                    }}
                    onDelete={removeContact}
                  />
                ))}
              </div>
            )}
          </section>
        </DialogContent>
      </Dialog>

      <ActionDialog
        applicationId={applicationId}
        action={editingAction}
        open={actionDialogOpen}
        onOpenChange={setActionDialogOpen}
        onSuccess={() => {
          refetchActions()
          refetchContacts()
          emitRemindersChanged()
          onRefresh?.()
        }}
      />

      <ContactDialog
        applicationId={applicationId}
        contact={editingContact}
        open={contactDialogOpen}
        onOpenChange={setContactDialogOpen}
        onSuccess={() => {
          refetchContacts()
          refetchActions()
        }}
      />
    </>
  )
}

function ActionCard({
  action,
  locale,
  timeFormat,
  onToggle,
  onEdit,
  onDelete,
  onToggleItem,
  onAddItem,
  onDeleteItem,
}: {
  action: ActionResponse
  locale: string
  timeFormat: TimeFormat
  onToggle: (action: ActionResponse, done: boolean) => void
  onEdit: (action: ActionResponse) => void
  onDelete: (action: ActionResponse) => void
  onToggleItem: (action: ActionResponse, itemId: number, done: boolean) => void
  onAddItem: (action: ActionResponse, label: string) => Promise<boolean>
  onDeleteItem: (action: ActionResponse, itemId: number) => void
}) {
  const [expanded, setExpanded] = useState(false)
  const [newItem, setNewItem] = useState("")
  const [adding, setAdding] = useState(false)
  const done = action.status === "done"
  const cancelled = action.status === "cancelled"
  const late = isOverdue(action)
  const total = action.checklist.length
  const checked = action.checklist.filter((item) => item.done).length
  const due = dueLabel(action, locale, timeFormat)
  const reminder = action.remind_at ? formatDateTime(action.remind_at, locale, timeFormat) : null

  async function submitItem(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const label = newItem.trim()
    if (!label) return
    setAdding(true)
    const ok = await onAddItem(action, label)
    setAdding(false)
    if (ok) setNewItem("")
  }

  return (
    <div className={`rounded-md border p-3 ${cancelled ? "opacity-70" : ""}`}>
      <div className="flex items-start gap-3">
        {!cancelled && (
          <Checkbox
            className="mt-0.5"
            checked={done}
            onCheckedChange={(value) => onToggle(action, value === true)}
            aria-label={done ? `Reopen ${action.title}` : `Mark ${action.title} as done`}
          />
        )}
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <p className={`text-sm font-medium ${done ? "line-through text-muted-foreground" : ""}`}>
              {action.title}
            </p>
            <Badge variant={action.priority === "high" ? "destructive" : "outline"}>
              {PRIORITY_LABELS[action.priority] ?? action.priority}
            </Badge>
            {cancelled && <Badge variant="ghost">Cancelled</Badge>}
            {late && (
              <Badge variant="destructive" className="gap-1">
                <AlertTriangle className="size-3" aria-hidden />
                Overdue
              </Badge>
            )}
          </div>

          {action.description && (
            <p className="mt-1 line-clamp-2 text-xs text-muted-foreground">{action.description}</p>
          )}

          <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
            {due && (
              <span className={`inline-flex items-center gap-1 ${late ? "text-destructive" : ""}`}>
                <Clock className="size-3" aria-hidden />
                Due {due}
              </span>
            )}
            {reminder && <span>Remind {reminder}</span>}
            {action.contact_id != null && <span>Contact linked</span>}
            {total > 0 && (
              <span>
                Checklist {checked}/{total}
              </span>
            )}
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-1">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setExpanded((value) => !value)}
            aria-expanded={expanded}
            aria-label={expanded ? `Hide checklist for ${action.title}` : `Show checklist for ${action.title}`}
          >
            {expanded ? <ChevronDown /> : <ChevronRight />}
            {total > 0 ? `${checked}/${total}` : "Checklist"}
          </Button>
          <Button variant="ghost" size="sm" onClick={() => onEdit(action)} aria-label={`Edit ${action.title}`}>
            <Pencil />
          </Button>
          <AlertDialog>
            <AlertDialogTrigger asChild>
              <Button
                variant="ghost"
                size="sm"
                className="text-destructive hover:text-destructive"
                aria-label={`Delete ${action.title}`}
              >
                <Trash2 />
              </Button>
            </AlertDialogTrigger>
            <AlertDialogContent>
              <AlertDialogHeader>
                <AlertDialogTitle>Delete action?</AlertDialogTitle>
                <AlertDialogDescription>
                  &quot;{action.title}&quot; and its checklist will be permanently deleted.
                </AlertDialogDescription>
              </AlertDialogHeader>
              <AlertDialogFooter>
                <AlertDialogCancel>Cancel</AlertDialogCancel>
                <AlertDialogAction onClick={() => onDelete(action)}>Delete</AlertDialogAction>
              </AlertDialogFooter>
            </AlertDialogContent>
          </AlertDialog>
        </div>
      </div>

      {expanded && (
        <div className="mt-3 space-y-2 border-t pt-3 pl-7">
          {action.checklist.length === 0 ? (
            <p className="text-xs text-muted-foreground">No checklist items yet.</p>
          ) : (
            <ul className="space-y-1" aria-label={`Checklist for ${action.title}`}>
              {action.checklist.map((item) => (
                <li key={item.id} className="flex items-center gap-2">
                  <Checkbox
                    id={`checklist-${action.id}-${item.id}`}
                    checked={item.done}
                    onCheckedChange={(value) => onToggleItem(action, item.id, value === true)}
                  />
                  <label
                    htmlFor={`checklist-${action.id}-${item.id}`}
                    className={`flex-1 text-sm ${item.done ? "text-muted-foreground line-through" : ""}`}
                  >
                    {item.label}
                  </label>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="size-7 text-muted-foreground hover:text-destructive"
                    onClick={() => onDeleteItem(action, item.id)}
                    aria-label={`Delete checklist item ${item.label}`}
                  >
                    <Trash2 />
                  </Button>
                </li>
              ))}
            </ul>
          )}

          <form onSubmit={submitItem} className="flex items-center gap-2">
            <Input
              value={newItem}
              onChange={(event) => setNewItem(event.target.value)}
              placeholder="Add a checklist item…"
              aria-label={`New checklist item for ${action.title}`}
              className="h-8"
            />
            <Button type="submit" size="sm" variant="outline" disabled={adding || !newItem.trim()}>
              Add
            </Button>
          </form>
        </div>
      )}
    </div>
  )
}

function ContactCard({
  contact,
  onEdit,
  onDelete,
}: {
  contact: ContactResponse
  onEdit: (contact: ContactResponse) => void
  onDelete: (contact: ContactResponse) => void
}) {
  return (
    <div className="rounded-md border p-3">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate text-sm font-medium">{contact.name}</p>
          {contact.role && <p className="truncate text-xs text-muted-foreground">{contact.role}</p>}
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => onEdit(contact)}
            aria-label={`Edit ${contact.name}`}
          >
            <Pencil />
          </Button>
          <AlertDialog>
            <AlertDialogTrigger asChild>
              <Button
                variant="ghost"
                size="sm"
                className="text-destructive hover:text-destructive"
                aria-label={`Delete ${contact.name}`}
              >
                <Trash2 />
              </Button>
            </AlertDialogTrigger>
            <AlertDialogContent>
              <AlertDialogHeader>
                <AlertDialogTitle>Delete contact?</AlertDialogTitle>
                <AlertDialogDescription>
                  &quot;{contact.name}&quot; will be removed. Actions linked to this contact stay, without the link.
                </AlertDialogDescription>
              </AlertDialogHeader>
              <AlertDialogFooter>
                <AlertDialogCancel>Cancel</AlertDialogCancel>
                <AlertDialogAction onClick={() => onDelete(contact)}>Delete</AlertDialogAction>
              </AlertDialogFooter>
            </AlertDialogContent>
          </AlertDialog>
        </div>
      </div>

      <div className="mt-2 flex flex-col gap-1 text-xs">
        {contact.email && (
          <a
            href={`mailto:${contact.email}`}
            className="inline-flex items-center gap-1 text-primary underline-offset-4 hover:underline"
          >
            <Mail className="size-3" aria-hidden />
            <span className="truncate">{contact.email}</span>
          </a>
        )}
        {contact.phone && (
          <a
            href={`tel:${contact.phone.replace(/\s+/g, "")}`}
            className="inline-flex items-center gap-1 text-primary underline-offset-4 hover:underline"
          >
            <Phone className="size-3" aria-hidden />
            {contact.phone}
          </a>
        )}
        {contact.linkedin_url && (
          <a
            href={contact.linkedin_url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 text-primary underline-offset-4 hover:underline"
          >
            Profile
            <ExternalLink className="size-3" aria-hidden />
          </a>
        )}
        {contact.notes && <p className="line-clamp-2 text-muted-foreground">{contact.notes}</p>}
      </div>
    </div>
  )
}
