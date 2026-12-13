"use client"

import Link from "next/link"
import { Bell, BellRing, Settings2 } from "lucide-react"
import { Badge } from "@workspace/ui/components/badge"
import { Button } from "@workspace/ui/components/button"
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@workspace/ui/components/popover"
import { Separator } from "@workspace/ui/components/separator"
import { useReminders } from "@/components/ReminderProvider"
import { usePreference } from "@/hooks/usePreference"
import { formatDateTime, type TimeFormat } from "@/lib/display"
import type { ReminderEntry } from "@/lib/reminders"

function ReminderRow({
  entry,
  locale,
  timeFormat,
}: {
  entry: ReminderEntry
  locale: string
  timeFormat: TimeFormat
}) {
  const action = entry.action
  return (
    <li className="flex flex-col gap-1 rounded-md border p-2">
      <Link
        href="/applications"
        className="text-sm font-medium underline-offset-4 hover:underline"
      >
        {action.title}
      </Link>
      {entry.applicationLabel && (
        <span className="truncate text-xs text-muted-foreground">
          {entry.applicationLabel}
        </span>
      )}
      <span className="text-xs text-muted-foreground">
        {action.remind_at
          ? formatDateTime(action.remind_at, locale, timeFormat)
          : ""}
        {action.due_at
          ? ` · deadline ${formatDateTime(action.due_at, locale, timeFormat)}`
          : ""}
      </span>
    </li>
  )
}

export function ReminderBell() {
  const {
    due,
    upcoming,
    permission,
    requestPermission,
    refresh,
    isRefreshing,
    error,
  } = useReminders()
  const [locale] = usePreference<string>("display.locale", "en-US")
  const [timeFormat] = usePreference<TimeFormat>("display.timeFormat", "12h")
  const count = due.length

  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button
          variant="ghost"
          size="icon"
          title="Reminders"
          className="relative text-muted-foreground"
          aria-label={count > 0 ? `Reminders, ${count} due` : "Reminders"}
        >
          {count > 0 ? (
            <BellRing className="h-4 w-4 shrink-0" />
          ) : (
            <Bell className="h-4 w-4 shrink-0" />
          )}

          {count > 0 && (
            <Badge
              variant="destructive"
              className="absolute -top-1 -right-1 text-[10px]"
            >
              {count}
            </Badge>
          )}
        </Button>
      </PopoverTrigger>
      <PopoverContent
        align="end"
        side="bottom"
        className="max-h-[80dvh] w-80 max-w-[95vw] overflow-auto p-3"
      >
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">Reminders</h2>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => void refresh()}
            disabled={isRefreshing}
            aria-label="Check reminders now"
          >
            {isRefreshing ? "Checking…" : "Check now"}
          </Button>
        </div>

        {error && (
          <p className="mt-2 text-xs text-destructive">
            Could not load reminders: {error}
          </p>
        )}

        <div className="mt-3 max-h-64 space-y-3 overflow-y-auto pr-1">
          {!error && !isRefreshing && !count && !upcoming.length && (
            <p className="text-sm text-muted-foreground">
              No reminders in the next 7 days.
            </p>
          )}
          {[
            { title: "Due now", items: due },
            { title: "Next 7 days", items: upcoming },
          ].map(
            ({ title, items }) =>
              items.length > 0 && (
                <section key={title}>
                  <h3 className="mb-1 text-xs font-medium text-muted-foreground">
                    {title}
                  </h3>
                  <ul className="space-y-1">
                    {items.map((entry) => (
                      <ReminderRow
                        key={entry.action.id}
                        entry={entry}
                        locale={locale}
                        timeFormat={timeFormat}
                      />
                    ))}
                  </ul>
                </section>
              )
          )}
        </div>

        <Separator className="my-3" />
        <p className="mb-2 text-xs text-muted-foreground">
          Keep JobTracker open to receive reminders.
        </p>
        {permission === "default" && (
          <Button
            size="sm"
            variant="outline"
            className="mb-2 w-full"
            onClick={() => void requestPermission()}
          >
            Enable browser notifications
          </Button>
        )}
        <Button variant="outline" size="sm" className="w-full" asChild>
          <Link href="/settings#reminders">
            <Settings2 data-icon="inline-start" />
            Notification settings
          </Link>
        </Button>
      </PopoverContent>
    </Popover>
  )
}
