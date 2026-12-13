"use client"

import { Pencil, Plus, AlignLeft, Copy } from "lucide-react"
import { useState } from "react"
import { toast } from "sonner"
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
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@workspace/ui/components/dialog"
import { Field, FieldGroup, FieldLabel } from "@workspace/ui/components/field"
import { Skeleton } from "@workspace/ui/components/skeleton"
import { Textarea } from "@workspace/ui/components/textarea"
import { useProfileAboutMe } from "@/hooks/useProfileAboutMe"
import { updateProfileAboutMe } from "@/services/profile-about-me.service"
import { copyText } from "./profile-section-utils"

export function AboutMeSection() {
  const { data, isLoading, error, refetch } = useProfileAboutMe()
  const [description, setDescription] = useState("")
  const [editOpen, setEditOpen] = useState(false)

  const saved = data?.description ?? ""

  async function save() {
    const result = await updateProfileAboutMe({ description })
    if (result.error) {
      toast.error(result.error)
      return
    }
    toast.success("About me updated")
    setEditOpen(false)
    refetch()
  }

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center justify-between">
          <CardTitle>
            <AlignLeft />
            About me
          </CardTitle>
          <div className="flex gap-1">
            {saved && (
              <Button
                variant="ghost"
                size="icon"
                aria-label="Copy bio"
                onClick={async () => {
                  if (await copyText(saved)) toast.success("About me copied")
                  else toast.error("Failed to copy")
                }}
              >
                <Copy />
              </Button>
            )}
            <Button
              variant="outline"
              size="sm"
              disabled={isLoading || !!error}
              onClick={() => {
                setDescription(saved)
                setEditOpen(true)
              }}
            >
              {saved ? (
                <>
                  <Pencil />
                  Edit
                </>
              ) : (
                <>
                  <Plus />
                  Add bio
                </>
              )}
            </Button>
          </div>
        </div>
      </CardHeader>
      {(isLoading || error || saved) && (
        <CardContent>
          {isLoading ? (
            <Skeleton className="h-14" />
          ) : error ? (
            <Button variant="link" onClick={refetch}>
              Could not load bio. Retry
            </Button>
          ) : (
            <p className="whitespace-pre-wrap">{saved}</p>
          )}
        </CardContent>
      )}
      <Dialog open={editOpen} onOpenChange={setEditOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{saved ? "Edit bio" : "Add bio"}</DialogTitle>
          </DialogHeader>
          <FieldGroup>
            <Field>
              <FieldLabel htmlFor="about-me-description">
                Description
              </FieldLabel>
              <Textarea
                id="about-me-description"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                rows={8}
              />
            </Field>
          </FieldGroup>
          <DialogFooter>
            <Button variant="outline" onClick={() => setEditOpen(false)}>
              Cancel
            </Button>
            <Button onClick={save}>Save</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  )
}
