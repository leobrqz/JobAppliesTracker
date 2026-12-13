"use client"
import { useState } from "react"
import { toast } from "sonner"
import { Button } from "@workspace/ui/components/button"
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from "@workspace/ui/components/dialog"
import { Input } from "@workspace/ui/components/input"
import { Label } from "@workspace/ui/components/label"
import {
  createProfileData,
  updateProfileData,
} from "@/services/profile-data.service"
import type { ProfileDataResponse } from "@/types"
import {
  UserRound,
  Mail,
  Phone,
  Globe2,
  Code2,
  BriefcaseBusiness,
} from "lucide-react"

export const fields = [
  {
    label: "Full Name",
    icon: UserRound,
    type: "text",
    placeholder: "Your full name",
  },
  { label: "Email", icon: Mail, type: "email", placeholder: "you@example.com" },
  { label: "Phone", icon: Phone, type: "text", placeholder: "+1 234 567 8900" },
  {
    label: "LinkedIn",
    icon: BriefcaseBusiness,
    type: "link",
    placeholder: "linkedin.com/in/handle",
  },
  {
    label: "GitHub",
    icon: Code2,
    type: "link",
    placeholder: "github.com/handle",
  },
  {
    label: "Portfolio",
    icon: Globe2,
    type: "link",
    placeholder: "yoursite.com",
  },
]

export function ProfileEditor({
  entries,
  focus,
  close,
  refresh,
}: {
  entries: Map<string, ProfileDataResponse>
  focus: string
  close: () => void
  refresh: () => void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const form = new FormData(event.currentTarget)
    const changes = fields
      .map(({ label, type }) => ({
        label,
        type,
        value: String(form.get(label)).trim(),
      }))
      .filter((item) => item.value !== (entries.get(item.label)?.value ?? ""))
    if (changes.some((item) => !item.value))
      return setError(
        "Use the trash icon on your profile to remove a saved field."
      )
    if (!changes.length) {
      close()
      return
    }
    setBusy(true)
    setError("")
    for (const [index, item] of changes.entries()) {
      const existing = entries.get(item.label)
      const result = existing
        ? await updateProfileData(existing.id, item)
        : await createProfileData(item)
      if (result.error) {
        setBusy(false)
        if (index) refresh()
        setError(
          (index ? index + " changes saved. " : "") +
            item.label +
            " — " +
            result.error
        )
        return
      }
    }
    toast.success("Profile updated")
    refresh()
    close()
  }
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !busy) close()
      }}
    >
      <DialogContent className="sm:max-w-xl" showCloseButton={!busy}>
        <DialogHeader>
          <DialogTitle>Edit profile</DialogTitle>
          <DialogDescription>All fields are optional.</DialogDescription>
        </DialogHeader>
        <form onSubmit={save} className="space-y-5">
          <fieldset disabled={busy} className="grid gap-4 sm:grid-cols-2">
            {fields.map(({ label, type, placeholder }) => (
              <div className="space-y-2" key={label}>
                <Label htmlFor={"profile-" + type + label.replaceAll(" ", "")}>
                  {label}
                </Label>
                <Input
                  name={label}
                  id={"profile-" + type + label.replaceAll(" ", "")}
                  type={
                    type === "email"
                      ? "email"
                      : label === "Phone"
                        ? "tel"
                        : "text"
                  }
                  autoFocus={label === focus}
                  placeholder={placeholder}
                  defaultValue={entries.get(label)?.value}
                />
              </div>
            ))}
          </fieldset>
          {error && (
            <p className="text-destructive" role="alert">
              {error}
            </p>
          )}
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              disabled={busy}
              onClick={close}
            >
              Cancel
            </Button>
            <Button disabled={busy}>{busy ? "Saving…" : "Save changes"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
