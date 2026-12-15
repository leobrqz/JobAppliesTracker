"use client"

import { PageHeader } from "../PageHeader"
import * as React from "react"
import { ApplicationsTablePreferencesCard } from "./ApplicationsTablePreferencesCard"
import { DataManagementCard } from "./DataManagementCard"
import { UpdateCard } from "./UpdateCard"
import { ExtensionCard } from "./ExtensionCard"
import { ReminderSettingsCard } from "./ReminderSettingsCard"
import { StagesSettingsCard } from "./StagesSettingsCard"
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@workspace/ui/components/card"
import { Field, FieldGroup, FieldLabel } from "@workspace/ui/components/field"
import { Input } from "@workspace/ui/components/input"
import { Button } from "@workspace/ui/components/button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@workspace/ui/components/select"
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@workspace/ui/components/popover"
import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from "@workspace/ui/components/command"
import { Switch } from "@workspace/ui/components/switch"
import { useDashboardWidgets } from "@/hooks/useDashboardWidgets"
import { usePreference } from "@/hooks/usePreference"

const TIME_ZONES = [
  "Africa/Cairo",
  "Africa/Johannesburg",
  "America/Chicago",
  "America/Los_Angeles",
  "America/New_York",
  "America/Sao_Paulo",
  "Asia/Dubai",
  "Asia/Hong_Kong",
  "Asia/Kolkata",
  "Asia/Singapore",
  "Australia/Sydney",
  "Europe/Amsterdam",
  "Europe/Berlin",
  "Europe/Lisbon",
  "Europe/London",
  "Europe/Madrid",
  "Europe/Paris",
  "Europe/Rome",
  "Europe/Warsaw",
  "Pacific/Auckland",
] as const

type TimeZoneValue = (typeof TIME_ZONES)[number] | "auto"

function SettingsHashScroll() {
  React.useEffect(() => {
    if (typeof window === "undefined") return
    const target = window.location.hash.replace(/^#/, "")
    if (!target) return
    const id = window.setTimeout(() => {
      document
        .getElementById(target)
        ?.scrollIntoView({ behavior: "instant", block: "start" })
    }, 100)
    return () => window.clearTimeout(id)
  }, [])
  return null
}

export default function SettingsPage() {
  const [widgets, setWidgets] = useDashboardWidgets()
  const [calendarExpanded, setCalendarExpanded] = usePreference<boolean>(
    "dashboard-calendar-strip-expanded",
    true
  )
  const [timeFormat, setTimeFormat] = usePreference<"12h" | "24h">(
    "display.timeFormat",
    "12h"
  )
  const [timeZone, setTimeZone] = usePreference<TimeZoneValue>(
    "display.timeZone",
    "auto"
  )
  const [locale, setLocale] = usePreference<string>("display.locale", "en-US")
  const [showProgress, setShowProgress] = usePreference(
    "profile.showProgress",
    true
  )
  const [skillsCopyFormat, setSkillsCopyFormat] = usePreference<
    "bullet" | "comma"
  >("profile.skills.copyFormat", "bullet")

  return (
    <div className="flex flex-col gap-4">
      <SettingsHashScroll />
      <PageHeader title="Settings" />
      <div className="preferences">
        <nav aria-label="Settings sections">
          {Object.entries({
            dashboard: "Dashboard",
            reminders: "Reminders",
            "pipeline-stages": "Pipeline stages",
            "applications-table": "Table columns",
            "data-management": "Data & backups",
            updates: "Updates",
            "browser-extension": "Browser extension",
            display: "Time & locale",
            "profile-sections": "Profile",
          }).map(([id, label]) => (
            <a key={id} href={"#" + id}>
              {label}
            </a>
          ))}
        </nav>
        <div className="grid min-w-0 grid-cols-1 gap-5">
          <Card id="dashboard">
            <CardHeader>
              <CardTitle className="text-base">Dashboard</CardTitle>
            </CardHeader>
            <CardContent>
              <FieldGroup>
                <Field>
                  <div className="flex items-center justify-between gap-4">
                    <FieldLabel>Summary cards</FieldLabel>
                    <Switch
                      checked={widgets.showSummary}
                      onCheckedChange={(checked) =>
                        setWidgets({ ...widgets, showSummary: checked })
                      }
                      aria-label="Show summary cards"
                    />
                  </div>
                </Field>
                <Field>
                  <div className="flex items-center justify-between gap-4">
                    <FieldLabel>Weekly agenda</FieldLabel>
                    <Switch
                      checked={widgets.showCalendarStrip}
                      onCheckedChange={(checked) =>
                        setWidgets({ ...widgets, showCalendarStrip: checked })
                      }
                      aria-label="Show dashboard agenda"
                    />
                  </div>
                </Field>
                <Field>
                  <div className="flex items-center justify-between gap-4">
                    <FieldLabel>Expand agenda by default</FieldLabel>
                    <Switch
                      checked={calendarExpanded}
                      onCheckedChange={(checked) =>
                        setCalendarExpanded(checked)
                      }
                      aria-label="Dashboard agenda expanded"
                    />
                  </div>
                </Field>
                <Field>
                  <div className="flex items-center justify-between gap-4">
                    <FieldLabel>Pipeline by stage</FieldLabel>
                    <Switch
                      checked={widgets.showStatusDistribution}
                      onCheckedChange={(checked) =>
                        setWidgets({
                          ...widgets,
                          showStatusDistribution: checked,
                        })
                      }
                      aria-label="Show stage distribution chart"
                    />
                  </div>
                </Field>
                <Field>
                  <div className="flex items-center justify-between gap-4">
                    <FieldLabel>Applications by month</FieldLabel>
                    <Switch
                      checked={widgets.showTimeline}
                      onCheckedChange={(checked) =>
                        setWidgets({ ...widgets, showTimeline: checked })
                      }
                      aria-label="Show applications per month chart"
                    />
                  </div>
                </Field>
                <Field>
                  <div className="flex items-center justify-between gap-4">
                    <FieldLabel>Recent applications</FieldLabel>
                    <Switch
                      checked={widgets.showRecentApplications}
                      onCheckedChange={(checked) =>
                        setWidgets({
                          ...widgets,
                          showRecentApplications: checked,
                        })
                      }
                      aria-label="Show recent applications list"
                    />
                  </div>
                </Field>
                <Field>
                  <div className="flex items-center justify-between gap-4">
                    <FieldLabel>Platform conversion</FieldLabel>
                    <Switch
                      checked={widgets.showPlatformRanking}
                      onCheckedChange={(checked) =>
                        setWidgets({ ...widgets, showPlatformRanking: checked })
                      }
                      aria-label="Show platform ranking table"
                    />
                  </div>
                </Field>
                <Field>
                  <div className="flex items-center justify-between gap-4">
                    <FieldLabel>Application activity</FieldLabel>
                    <Switch
                      checked={widgets.showWeeklyHeatmap}
                      onCheckedChange={(checked) =>
                        setWidgets({ ...widgets, showWeeklyHeatmap: checked })
                      }
                      aria-label="Show weekly heatmap"
                    />
                  </div>
                </Field>
              </FieldGroup>
            </CardContent>
          </Card>

          <ReminderSettingsCard />

          <StagesSettingsCard />

          <ApplicationsTablePreferencesCard />

          <DataManagementCard />

          <UpdateCard />

          <ExtensionCard />

          <Card id="display">
            <CardHeader>
              <CardTitle className="text-base">Time & locale</CardTitle>
            </CardHeader>
            <CardContent>
              <FieldGroup>
                <Field>
                  <div className="flex items-center justify-between gap-4">
                    <FieldLabel>Time format</FieldLabel>
                    <Select
                      value={timeFormat}
                      onValueChange={(value) =>
                        setTimeFormat(value as "12h" | "24h")
                      }
                    >
                      <SelectTrigger className="w-32">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="12h">12-hour</SelectItem>
                        <SelectItem value="24h">24-hour</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                </Field>

                <Field>
                  <div className="flex items-center justify-between gap-4">
                    <FieldLabel>Timezone</FieldLabel>
                    <TimezoneCombobox value={timeZone} onChange={setTimeZone} />
                  </div>
                </Field>

                <Field>
                  <div className="flex items-center justify-between gap-4">
                    <FieldLabel>Date and number format</FieldLabel>
                    <Select value={locale} onValueChange={setLocale}>
                      <SelectTrigger className="w-56">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="en-US">
                          English (United States)
                        </SelectItem>
                        <SelectItem value="pt-BR">
                          Português (Brasil)
                        </SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                </Field>
              </FieldGroup>
            </CardContent>
          </Card>

          <Card id="profile-sections">
            <CardHeader>
              <CardTitle className="text-base">Profile</CardTitle>
            </CardHeader>
            <CardContent>
              <FieldGroup>
                <Field>
                  <div className="flex items-center justify-between gap-4">
                    <FieldLabel htmlFor="profile-progress">
                      Show progress on incomplete profiles
                    </FieldLabel>
                    <Switch
                      id="profile-progress"
                      checked={showProgress}
                      onCheckedChange={setShowProgress}
                    />
                  </div>
                </Field>
                <Field>
                  <div className="flex items-center justify-between gap-4">
                    <FieldLabel>Skills copy format</FieldLabel>
                    <Select
                      value={skillsCopyFormat}
                      onValueChange={(value) =>
                        setSkillsCopyFormat(value as "bullet" | "comma")
                      }
                    >
                      <SelectTrigger className="w-56">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="bullet">Bullet points</SelectItem>
                        <SelectItem value="comma">Comma separated</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                </Field>
              </FieldGroup>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  )
}

interface TimezoneComboboxProps {
  value: TimeZoneValue
  onChange: (value: TimeZoneValue) => void
}

function TimezoneCombobox({ value, onChange }: TimezoneComboboxProps) {
  const [open, setOpen] = React.useState(false)
  const current = value === "auto" ? "auto" : value

  const label =
    current === "auto"
      ? "Auto (browser)"
      : TIME_ZONES.includes(current as (typeof TIME_ZONES)[number])
        ? current
        : current

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button
          variant="outline"
          className="w-56 justify-between"
          aria-label="Select timezone"
        >
          <span className="truncate text-left">{label}</span>
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-72 p-0">
        <Command>
          <CommandInput placeholder="Search timezones..." />
          <CommandList>
            <CommandEmpty>No timezone found.</CommandEmpty>
            <CommandGroup>
              <CommandItem
                key="auto"
                value="auto"
                onSelect={() => {
                  onChange("auto")
                  setOpen(false)
                }}
              >
                Auto (browser timezone)
              </CommandItem>
              {TIME_ZONES.map((tz) => (
                <CommandItem
                  key={tz}
                  value={tz}
                  onSelect={() => {
                    onChange(tz)
                    setOpen(false)
                  }}
                >
                  {tz}
                </CommandItem>
              ))}
            </CommandGroup>
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  )
}
