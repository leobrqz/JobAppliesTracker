"use client"

import { useState } from "react"
import { CalendarDays, ChevronDown, Plus } from "lucide-react"
import { Button } from "@workspace/ui/components/button"
import {
  Card,
  CardHeader,
  CardTitle,
  CardContent,
} from "@workspace/ui/components/card"
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@workspace/ui/components/collapsible"
import { Skeleton } from "@workspace/ui/components/skeleton"
import { AppointmentDialog } from "@/components/AppointmentDialog"
import { useAppointments } from "@/hooks/useAppointments"
import { usePreference } from "@/hooks/usePreference"
import { formatTime, type TimeFormat } from "@/lib/display"
import type { AppointmentResponse } from "@/types"

function weekDays() {
  const now = new Date()
  return Array.from({ length: 7 }, (_, index) => {
    const day = new Date(
      now.getFullYear(),
      now.getMonth(),
      now.getDate() - ((now.getDay() + 6) % 7) + index
    )
    const key = [day.getFullYear(), day.getMonth() + 1, day.getDate()]
      .map((v) => String(v).padStart(2, "0"))
      .join("-")
    return { day, key, today: day.getDay() === now.getDay() }
  })
}

export function CalendarStrip() {
  const [locale] = usePreference("display.locale", "en-US")
  const [timeFormat] = usePreference<TimeFormat>("display.timeFormat", "12h")
  const [open, setOpen] = usePreference(
    "dashboard-calendar-strip-expanded",
    true
  )
  const [selected, setSelected] = useState("")
  const [editing, setEditing] = useState<AppointmentResponse | null>(null)
  const [dialog, setDialog] = useState(false)
  const [week] = useState(weekDays)
  const { data, isLoading, error, refetch } = useAppointments({
    start: week[0]!.key + "T00:00:00",
    end: week[6]!.key + "T23:59:59",
  })
  const events = data
    .filter((x) => x.starts_at.startsWith(selected))
    .sort((a, b) => a.starts_at.localeCompare(b.starts_at))
  function show(event: AppointmentResponse | null) {
    setEditing(event)
    setDialog(true)
  }
  return (
    <Card>
      <Collapsible open={open} onOpenChange={setOpen}>
        <CardHeader className="flex flex-row items-center justify-between gap-2">
          <CardTitle>
            <CollapsibleTrigger className="flex items-center gap-2">
              <CalendarDays />
              This week
              <ChevronDown className={open ? "rotate-180" : ""} />
            </CollapsibleTrigger>
          </CardTitle>
          <Button variant="outline" size="sm" onClick={() => show(null)}>
            <Plus />
            Appointment
          </Button>
        </CardHeader>
        <CollapsibleContent>
          <CardContent className="mt-4">
            {!isLoading && (
              <div className="week">
                {week.map(({ day, key, today }) => (
                  <button
                    key={key}
                    aria-pressed={selected === key}
                    aria-current={today ? "date" : undefined}
                    title={day.toLocaleDateString(locale)}
                    onClick={() => setSelected(selected === key ? "" : key)}
                  >
                    {day.toLocaleDateString(locale, { weekday: "short" })}
                    <strong>{day.getDate()}</strong>
                    {data.some((event) => event.starts_at.startsWith(key)) && (
                      <i />
                    )}
                  </button>
                ))}
              </div>
            )}
            {isLoading ? (
              <Skeleton className="h-28" />
            ) : error ? (
              <Button variant="link" onClick={refetch}>
                Could not load appointments. Retry
              </Button>
            ) : events.length ? (
              <div className="max-h-52 overflow-auto">
                {events.map((event) => (
                  <button
                    key={event.id}
                    className="flex w-full items-center gap-3 rounded-md p-2 text-left hover:bg-muted"
                    onClick={() => show(event)}
                  >
                    <span className="shrink-0 text-xs text-muted-foreground">
                      {new Date(event.starts_at).toLocaleDateString(locale, {
                        weekday: "short",
                      })}{" "}
                      · {formatTime(event.starts_at, locale, timeFormat)}
                    </span>
                    <span className="truncate">{event.title}</span>
                  </button>
                ))}
              </div>
            ) : (
              <p
                role="status"
                className="py-4 text-center text-sm text-muted-foreground"
              >
                No appointments {selected ? "on this day" : "this week"}.
              </p>
            )}
          </CardContent>
        </CollapsibleContent>
      </Collapsible>
      <AppointmentDialog
        open={dialog}
        onOpenChange={setDialog}
        appointment={editing}
        onSuccess={refetch}
      />
    </Card>
  )
}
