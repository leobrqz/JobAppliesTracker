"use client"

import Link from "next/link"
import { AlertTriangle, Bell, BellRing, CheckCircle2, ExternalLink, Settings2 } from "lucide-react"
import { Badge } from "@workspace/ui/components/badge"
import { Button } from "@workspace/ui/components/button"
import { Popover, PopoverContent, PopoverTrigger } from "@workspace/ui/components/popover"
import { Separator } from "@workspace/ui/components/separator"
import { useReminders } from "@/components/ReminderProvider"
import { usePreference } from "@/hooks/usePreference"
import { formatDateTime, type TimeFormat } from "@/lib/display"
import type { ReminderEntry } from "@/lib/reminders"

function ReminderRow({ entry, locale, timeFormat }: { entry: ReminderEntry; locale: string; timeFormat: TimeFormat }) {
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
        <span className="truncate text-xs text-muted-foreground">{entry.applicationLabel}</span>
      )}
      <span className="text-xs text-muted-foreground">
        {action.remind_at ? formatDateTime(action.remind_at, locale, timeFormat) : ""}
        {action.due_at ? ` · deadline ${formatDateTime(action.due_at, locale, timeFormat)}` : ""}
      </span>
    </li>
  )
}

export function ReminderBell() {
  const { due, upcoming, permission, requestPermission, refresh, isRefreshing, error } = useReminders()
  const [locale] = usePreference<string>("display.locale", "en-US")
  const [timeFormat] = usePreference<TimeFormat>("display.timeFormat", "12h")
  const count = due.length

  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button
          variant="ghost"
          className="mt-auto w-full justify-start gap-3 px-3 text-sm font-medium text-muted-foreground hover:bg-accent hover:text-accent-foreground"
          aria-label={count > 0 ? `Reminders, ${count} due` : "Reminders"}
        >
          {count > 0 ? <BellRing className="h-4 w-4 shrink-0" /> : <Bell className="h-4 w-4 shrink-0" />}
          <span>Reminders</span>
          {count > 0 && (
            <Badge variant="destructive" className="ml-auto text-[10px]">
              {count}
            </Badge>
          )}
        </Button>
      </PopoverTrigger>
      <PopoverContent align="start" side="right" className="w-80 p-3">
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

        <div className="mt-2 rounded-md border bg-muted/40 p-2 text-xs">
          {permission === "granted" ? (
            <span className="flex items-center gap-1 text-foreground">
              <CheckCircle2 className="size-3.5" aria-hidden />
              Browser notifications are on.
            </span>
          ) : permission === "denied" ? (
            <span className="flex items-start gap-1 text-muted-foreground">
              <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-destructive" aria-hidden />
              Browser notifications are blocked for this site. Allow them in your browser&apos;s site
              settings; in-app reminders still appear.
            </span>
          ) : permission === "unsupported" ? (
            <span className="text-muted-foreground">
              This browser does not support notifications. In-app reminders still appear.
            </span>
          ) : (
            <div className="flex flex-col gap-2">
              <span className="text-muted-foreground">
                Enable browser notifications to see reminders even when this tab is in the background.
              </span>
              <Button
                size="sm"
                variant="outline"
                onClick={() => void requestPermission()}
                className="self-start"
              >
                Enable browser notifications
              </Button>
            </div>
          )}
          <p className="mt-2 text-muted-foreground">
            JobTracker checks every minute. Browser notifications only fire while the app is open in a
            tab; in-app reminders are always shown.
          </p>
        </div>

        {error && <p className="mt-2 text-xs text-destructive">Could not load reminders: {error}</p>}

        <div className="mt-3 max-h-64 space-y-3 overflow-y-auto pr-1">
          <div>
            <p className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">
              Due now
            </p>
            {due.length === 0 ? (
              <p className="text-xs text-muted-foreground">Nothing due.</p>
            ) : (
              <ul className="space-y-1">
                {due.map((entry) => (
                  <ReminderRow
                    key={entry.action.id}
                    entry={entry}
                    locale={locale}
                    timeFormat={timeFormat}
                  />
                ))}
              </ul>
            )}
          </div>
          <Separator />
          <div>
            <p className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">
              Next 7 days
            </p>
            {upcoming.length === 0 ? (
              <p className="text-xs text-muted-foreground">Nothing in the next 7 days.</p>
            ) : (
              <ul className="space-y-1">
                {upcoming.map((entry) => (
                  <ReminderRow
                    key={entry.action.id}
                    entry={entry}
                    locale={locale}
                    timeFormat={timeFormat}
                  />
                ))}
              </ul>
            )}
          </div>
        </div>

        <Separator className="my-3" />
        <Button variant="outline" size="sm" className="w-full" asChild>
          <Link href="/settings#reminders">
            <Settings2 data-icon="inline-start" />
            Notification settings
            <ExternalLink data-icon="inline-end" className="ml-auto" />
          </Link>
        </Button>
      </PopoverContent>
    </Popover>
  )
}
