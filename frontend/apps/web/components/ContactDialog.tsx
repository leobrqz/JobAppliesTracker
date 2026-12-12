"use client"

import { useEffect } from "react"
import { useForm } from "react-hook-form"
import { toast } from "sonner"
import { Button } from "@workspace/ui/components/button"
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@workspace/ui/components/dialog"
import { Input } from "@workspace/ui/components/input"
import { Label } from "@workspace/ui/components/label"
import { Textarea } from "@workspace/ui/components/textarea"
import { createContact, updateContact } from "@/services/contacts.service"
import type { ContactResponse } from "@/types"

interface Props {
  applicationId: number
  contact?: ContactResponse | null
  open: boolean
  onOpenChange: (open: boolean) => void
  onSuccess: () => void
}

interface FormValues {
  name: string
  role: string
  email: string
  phone: string
  linkedin_url: string
  notes: string
}

function emptyValues(): FormValues {
  return { name: "", role: "", email: "", phone: "", linkedin_url: "", notes: "" }
}

export function ContactDialog({ applicationId, contact, open, onOpenChange, onSuccess }: Props) {
  const isEdit = contact != null

  const { register, handleSubmit, reset, formState: { isSubmitting } } = useForm<FormValues>({
    defaultValues: emptyValues(),
  })

  useEffect(() => {
    if (!open) return
    if (contact) {
      reset({
        name: contact.name,
        role: contact.role ?? "",
        email: contact.email ?? "",
        phone: contact.phone ?? "",
        linkedin_url: contact.linkedin_url ?? "",
        notes: contact.notes ?? "",
      })
    } else {
      reset(emptyValues())
    }
  }, [open, contact, reset])

  async function onSubmit(values: FormValues) {
    const name = values.name.trim()
    if (!name) {
      toast.error("Name is required")
      return
    }
    const payload = {
      name,
      role: values.role.trim() || null,
      email: values.email.trim() || null,
      phone: values.phone.trim() || null,
      linkedin_url: values.linkedin_url.trim() || null,
      notes: values.notes.trim() || null,
    }

    if (isEdit && contact) {
      const result = await updateContact(contact.id, payload)
      if (result.error !== null) {
        toast.error(result.error)
      } else {
        toast.success("Contact updated")
        onSuccess()
        onOpenChange(false)
      }
      return
    }

    const result = await createContact({ application_id: applicationId, ...payload })
    if (result.error !== null) {
      toast.error(result.error)
    } else {
      toast.success("Contact created")
      onSuccess()
      onOpenChange(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[min(90vh,720px)] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{isEdit ? "Edit Contact" : "New Contact"}</DialogTitle>
        </DialogHeader>

        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <Label htmlFor="contact-name">Name</Label>
              <Input id="contact-name" placeholder="e.g. Ana Souza" {...register("name")} />
            </div>
            <div className="space-y-1">
              <Label htmlFor="contact-role">Role</Label>
              <Input id="contact-role" placeholder="e.g. recruiter" {...register("role")} />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <Label htmlFor="contact-email">Email</Label>
              <Input id="contact-email" type="email" placeholder="name@company.com" {...register("email")} />
            </div>
            <div className="space-y-1">
              <Label htmlFor="contact-phone">Phone</Label>
              <Input id="contact-phone" type="tel" placeholder="+55 11 90000-0000" {...register("phone")} />
            </div>
          </div>

          <div className="space-y-1">
            <Label htmlFor="contact-linkedin">LinkedIn</Label>
            <Input
              id="contact-linkedin"
              type="url"
              placeholder="https://www.linkedin.com/in/..."
              {...register("linkedin_url")}
            />
          </div>

          <div className="space-y-1">
            <Label htmlFor="contact-notes">Notes</Label>
            <Textarea id="contact-notes" rows={2} placeholder="Referral, timezone, preferences…" {...register("notes")} />
          </div>

          <Button type="submit" disabled={isSubmitting} className="w-full">
            {isSubmitting ? "Saving…" : isEdit ? "Save Changes" : "Create Contact"}
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}
