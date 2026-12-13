"use client"

import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@workspace/ui/components/card"
import { Field, FieldGroup, FieldLabel } from "@workspace/ui/components/field"
import { Switch } from "@workspace/ui/components/switch"
import { useApplicationsTablePreferences } from "@/hooks/useApplicationsTablePreferences"

export function ApplicationsTablePreferencesCard() {
  const [prefs, setPrefs] = useApplicationsTablePreferences()

  return (
    <Card id="applications-table">
      <CardHeader>
        <CardTitle className="text-base">Applications table</CardTitle>
        <p className="text-xs text-muted-foreground">
          Hiding a column keeps its data in each application.
        </p>
      </CardHeader>
      <CardContent>
        <FieldGroup>
          <Field>
            <div className="flex items-center justify-between gap-4">
              <FieldLabel>Resume</FieldLabel>
              <Switch
                checked={prefs.showResumeColumn}
                onCheckedChange={(checked) =>
                  setPrefs({ ...prefs, showResumeColumn: checked })
                }
                aria-label="Show resume column"
              />
            </div>
          </Field>
          <Field>
            <div className="flex items-center justify-between gap-4">
              <FieldLabel>Salary</FieldLabel>
              <Switch
                checked={prefs.showSalaryColumn}
                onCheckedChange={(checked) =>
                  setPrefs({ ...prefs, showSalaryColumn: checked })
                }
                aria-label="Show salary column"
              />
            </div>
          </Field>
          <Field>
            <div className="flex items-center justify-between gap-4">
              <FieldLabel>Seniority</FieldLabel>
              <Switch
                checked={prefs.showSeniorityColumn}
                onCheckedChange={(checked) =>
                  setPrefs({ ...prefs, showSeniorityColumn: checked })
                }
                aria-label="Show seniority column"
              />
            </div>
          </Field>
          <Field>
            <div className="flex items-center justify-between gap-4">
              <FieldLabel>Date created</FieldLabel>
              <Switch
                checked={prefs.showCreatedAtColumn}
                onCheckedChange={(checked) =>
                  setPrefs({ ...prefs, showCreatedAtColumn: checked })
                }
                aria-label="Show created at column"
              />
            </div>
          </Field>
          <Field>
            <div className="flex items-center justify-between gap-4">
              <FieldLabel>Compact rows</FieldLabel>
              <Switch
                checked={prefs.compactDensity}
                onCheckedChange={(checked) =>
                  setPrefs({ ...prefs, compactDensity: checked })
                }
                aria-label="Compact table density"
              />
            </div>
          </Field>
        </FieldGroup>
      </CardContent>
    </Card>
  )
}
