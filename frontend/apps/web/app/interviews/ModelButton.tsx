"use client"

import { ChevronDown, Sparkles } from "lucide-react"
import { Button } from "@workspace/ui/components/button"
import type { Choice } from "./service"
import { choiceLabel } from "./utils"

export function ModelButton({
  choice,
  onClick,
  disabled,
}: {
  choice: Choice
  onClick: () => void
  disabled?: boolean
}) {
  return (
    <Button
      type="button"
      variant="outline"
      size="sm"
      disabled={disabled}
      onClick={onClick}
      className="min-w-0 max-w-full justify-start text-muted-foreground"
      title="Choose the model used for generation"
    >
      <Sparkles />
      <span className="truncate">{choiceLabel(choice)}</span>
      <ChevronDown className="ml-1" />
    </Button>
  )
}
