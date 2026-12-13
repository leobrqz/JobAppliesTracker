"use client"

import { AlertTriangle, Bell, BellRing, CheckCircle2 } from "lucide-react"
import { Button } from "@workspace/ui/components/button"
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@workspace/ui/components/card"
import { Field, FieldGroup, FieldLabel } from "@workspace/ui/components/field"
import { useReminders } from "@/components/ReminderProvider"

export function ReminderSettingsCard() {
  const { due, upcoming, permission, requestPermission, sendTestNotification } =
    useReminders()

  return (
    <Card id="reminders">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <Bell className="size-4" aria-hidden />
          Reminders
        </CardTitle>
        <p className="text-xs text-muted-foreground">
          Keep JobTracker open to receive reminders.
        </p>
      </CardHeader>
      <CardContent>
        <FieldGroup>
          <Field>
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="space-y-1">
                <FieldLabel>Browser notifications</FieldLabel>
                {permission === "denied" && (
                  <p className="text-xs text-muted-foreground">
                    Allow notifications in your browser settings. In-app
                    reminders still appear.
                  </p>
                )}
              </div>
              {permission === "granted" ? (
                <span className="inline-flex items-center gap-1 text-sm text-muted-foreground">
                  <CheckCircle2 className="size-4 text-primary" aria-hidden />
                  Enabled
                </span>
              ) : permission === "denied" ? (
                <span className="inline-flex items-center gap-1 text-sm text-destructive">
                  <AlertTriangle className="size-4" aria-hidden />
                  Blocked
                </span>
              ) : permission === "unsupported" ? (
                <span className="text-sm text-muted-foreground">
                  Unsupported
                </span>
              ) : (
                <Button
                  variant="outline"
                  onClick={() => void requestPermission()}
                >
                  Enable browser notifications
                </Button>
              )}
            </div>
          </Field>

          <Field>
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="space-y-1">
                <FieldLabel>Test notification</FieldLabel>
              </div>
              <Button variant="outline" onClick={sendTestNotification}>
                <BellRing data-icon="inline-start" />
                Send test
              </Button>
            </div>
          </Field>

          <Field>
            <div className="flex items-center justify-between gap-4 text-sm">
              <span className="text-muted-foreground">Due now</span>
              <span className="tabular-nums">{due.length}</span>
            </div>
            <div className="flex items-center justify-between gap-4 text-sm">
              <span className="text-muted-foreground">Next 7 days</span>
              <span className="tabular-nums">{upcoming.length}</span>
            </div>
          </Field>
        </FieldGroup>
      </CardContent>
    </Card>
  )
}
