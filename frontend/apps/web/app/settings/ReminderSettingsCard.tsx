"use client"

import { AlertTriangle, Bell, BellRing, CheckCircle2 } from "lucide-react"
import { Button } from "@workspace/ui/components/button"
import { Card, CardContent, CardHeader, CardTitle } from "@workspace/ui/components/card"
import { Field, FieldGroup, FieldLabel } from "@workspace/ui/components/field"
import { useReminders } from "@/components/ReminderProvider"

export function ReminderSettingsCard() {
  const { due, upcoming, permission, requestPermission, sendTestNotification } = useReminders()

  return (
    <Card id="reminders">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <Bell className="size-4" aria-hidden />
          Reminders
        </CardTitle>
        <p className="text-xs text-muted-foreground">
          Reminders come from the reminder time set on each action. JobTracker checks them every
          minute while it is open in a browser tab. If you close the app, nothing fires; there is no
          background service.
        </p>
      </CardHeader>
      <CardContent>
        <FieldGroup>
          <Field>
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="space-y-1">
                <FieldLabel>Browser notifications</FieldLabel>
                <p className="text-xs text-muted-foreground">
                  {permission === "granted"
                    ? "Allowed for this site. Reminders also appear as in-app toasts, and as system notifications when permission is granted."
                    : permission === "denied"
                      ? "Blocked by the browser for this site. In-app reminders still appear. To unblock, open this site's notification permissions in your browser settings and allow them, then reload."
                      : permission === "unsupported"
                        ? "This browser does not support the Notification API. In-app reminders still appear while the app is open."
                        : "Not decided yet. Ask to enable only when you click the button; JobTracker never prompts on its own."}
                </p>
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
                <span className="text-sm text-muted-foreground">Unsupported</span>
              ) : (
                <Button variant="outline" onClick={() => void requestPermission()}>
                  Enable browser notifications
                </Button>
              )}
            </div>
          </Field>

          <Field>
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="space-y-1">
                <FieldLabel>Test a reminder</FieldLabel>
                <p className="text-xs text-muted-foreground">
                  Shows an in-app toast and, when allowed, one system notification. The app must stay
                  open.
                </p>
              </div>
              <Button variant="outline" onClick={sendTestNotification}>
                <BellRing data-icon="inline-start" />
                Send test
              </Button>
            </div>
          </Field>

          <Field>
            <div className="flex items-center justify-between gap-4 text-sm">
              <span className="text-muted-foreground">Currently due</span>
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
