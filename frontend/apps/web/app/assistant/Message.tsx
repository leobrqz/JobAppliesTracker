// Adapted from vercel/ai-elements packages/elements/src/message.tsx.
// Copyright 2023 Vercel, Inc. Licensed under Apache-2.0.
// https://www.apache.org/licenses/LICENSE-2.0
import { memo, type ComponentProps } from "react"
import type { UIMessage } from "ai"
import { Streamdown } from "streamdown"
import { Button } from "@workspace/ui/components/button"

type MessageProps = ComponentProps<"div"> & { from: UIMessage["role"] }

export function Message({ from, className, ...props }: MessageProps) {
  const alignment = from === "user"
    ? "is-user ml-auto flex max-w-[92%] flex-col items-end"
    : "is-assistant min-w-0"
  return <div className={`${alignment}${className ? ` ${className}` : ""}`} {...props} />
}

export function MessageActions(props: ComponentProps<"div">) {
  return <div className="my-1 flex flex-wrap items-center gap-1 text-muted-foreground" {...props} />
}

export function MessageAction({
  label,
  className,
  ...props
}: ComponentProps<typeof Button> & { label: string }) {
  return (
    <Button
      variant="ghost"
      size="icon"
      className={`size-8${className ? ` ${className}` : ""}`}
      type="button"
      aria-label={label}
      title={label}
      {...props}
    />
  )
}

const allowedElements = [
  "p", "strong", "em", "del", "ul", "ol", "li", "blockquote", "pre",
  "code", "hr", "br", "a", "table", "thead", "tbody", "tr", "th", "td",
  "h1", "h2", "h3", "h4", "h5", "h6",
]

export const MessageResponse = memo(function MessageResponse({
  children,
  streaming = false,
}: {
  children: string
  streaming?: boolean
}) {
  return (
    <Streamdown
      className="chat-markdown"
      mode={streaming ? "streaming" : "static"}
      isAnimating={streaming}
      controls={false}
      skipHtml
      allowedElements={allowedElements}
      components={{
        a: ({ href, children: linkChildren }) => href && /^https?:\/\//i.test(href)
          ? <a href={href} target="_blank" rel="noopener noreferrer">{linkChildren}</a>
          : <>{linkChildren}</>,
        table: ({ children: tableChildren }) => <div className="overflow-x-auto"><table>{tableChildren}</table></div>,
      }}
    >
      {children}
    </Streamdown>
  )
})
