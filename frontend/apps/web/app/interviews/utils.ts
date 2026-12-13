import type { Choice } from "./service"

export const fieldClass =
  "h-8 w-full min-w-0 rounded-lg border border-input bg-transparent px-2.5 text-base outline-none transition-colors placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 disabled:pointer-events-none disabled:opacity-50 md:text-sm dark:bg-input/30"

export const providerNames: Record<string, string> = {
  codex: "Codex",
  openai: "OpenAI",
  anthropic: "Anthropic",
}

export function providerLabel(provider: string) {
  return providerNames[provider] ?? provider
}

export function choiceLabel(choice: Choice) {
  if (choice.provider === "offline") return "Offline question bank"
  return [providerLabel(choice.provider), choice.model, choice.effort]
    .filter(Boolean)
    .join(" · ")
}

export function modelPayload(choice: Choice) {
  if (choice.provider === "offline") return { provider: "offline" }
  return {
    provider: choice.provider,
    ...(choice.model ? { model: choice.model } : {}),
    ...(choice.effort ? { effort: choice.effort } : {}),
  }
}

export function formatDay(value: string | null) {
  if (!value) return ""
  const normalized =
    value.endsWith("Z") || /[+-]\d\d:?\d\d$/.test(value) ? value : value + "Z"
  return new Date(normalized).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
  })
}
