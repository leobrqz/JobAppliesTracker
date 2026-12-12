"use client"

import { Copy } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@workspace/ui/components/button"

export function ApplicationDescription({ description }: { description: string | null | undefined }) {
  if (!description) {
    return <p className="text-sm text-muted-foreground">—</p>
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(description ?? "")
      toast.success("Job description copied")
    } catch {
      toast.error("Could not copy the description")
    }
  }

  return (
    <div className="space-y-1">
      <div className="flex justify-end">
        <Button type="button" variant="outline" size="sm" onClick={copy}>
          <Copy data-icon="inline-start" />
          Copy
        </Button>
      </div>
      <p className="max-h-60 overflow-y-auto whitespace-pre-wrap rounded-md bg-muted/40 p-2 text-sm">
        {description}
      </p>
    </div>
  )
}
