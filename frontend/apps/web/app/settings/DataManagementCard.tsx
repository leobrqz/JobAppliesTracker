"use client"

import { useRef, useState } from "react"
import { DatabaseBackup, Download, FileUp, Loader2, RotateCcw } from "lucide-react"
import { toast } from "sonner"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@workspace/ui/components/alert-dialog"
import { Button } from "@workspace/ui/components/button"
import { Card, CardContent, CardHeader, CardTitle } from "@workspace/ui/components/card"
import { Checkbox } from "@workspace/ui/components/checkbox"
import { Input } from "@workspace/ui/components/input"
import { Label } from "@workspace/ui/components/label"
import {
  applicationsCsvUrl,
  backupUrl,
  restoreBackup,
  type RestoreResult,
} from "@/services/data-transfer.service"

export function DataManagementCard() {
  const inputRef = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [confirmed, setConfirmed] = useState(false)
  const [restoring, setRestoring] = useState(false)
  const [result, setResult] = useState<RestoreResult | null>(null)
  const [error, setError] = useState<string | null>(null)

  function chooseFile(selected: File | null) {
    setFile(selected)
    setConfirmed(false)
    setResult(null)
    setError(null)
  }

  async function handleRestore() {
    if (!file || !confirmed || restoring) return
    setRestoring(true)
    setError(null)
    const response = await restoreBackup(file)
    setRestoring(false)
    if (response.error) {
      setError(response.error)
      toast.error(response.error)
      return
    }
    setResult(response.data)
    toast.success("Backup restored")
    setFile(null)
    setConfirmed(false)
    if (inputRef.current) inputRef.current.value = ""
  }

  return (
    <Card id="data-management">
      <CardHeader>
        <div className="flex flex-col gap-1">
          <CardTitle className="flex items-center gap-2 text-base">
            <DatabaseBackup className="size-4" aria-hidden="true" />
            Data, attachments and export
          </CardTitle>
          <p className="text-xs text-muted-foreground">
            Download a ZIP with a consistent database snapshot and every uploaded attachment. Restoring
            validates the archive first and keeps an automatic pre-restore backup.
          </p>
        </div>
      </CardHeader>
      <CardContent className="space-y-5">
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" asChild>
            <a href={backupUrl()} download>
              <Download data-icon="inline-start" aria-hidden="true" />
              Download backup
            </a>
          </Button>
          <Button variant="outline" asChild>
            <a href={applicationsCsvUrl()} download>
              <Download data-icon="inline-start" aria-hidden="true" />
              Export applications CSV
            </a>
          </Button>
        </div>

        <div className="space-y-2 rounded-md border p-3">
          <h3 className="flex items-center gap-2 text-sm font-medium">
            <RotateCcw className="size-4" aria-hidden="true" />
            Restore from a backup
          </h3>
          <p id="restore-help" className="text-xs text-muted-foreground">
            The restore replaces the current database and attachments. A pre-restore backup is saved in
            the storage folder before anything changes. Invalid, incomplete or oversized files are
            rejected without touching your data.
          </p>

          <div className="space-y-1">
            <Label htmlFor="restore-file">Backup ZIP file</Label>
            <Input
              id="restore-file"
              ref={inputRef}
              type="file"
              accept=".zip,application/zip"
              aria-describedby="restore-help"
              onChange={(event) => chooseFile(event.target.files?.[0] ?? null)}
            />
            {file && (
              <p className="text-xs text-muted-foreground" aria-live="polite">
                Selected: {file.name}
              </p>
            )}
          </div>

          <div className="flex items-start gap-2">
            <Checkbox
              id="restore-confirm"
              checked={confirmed}
              onCheckedChange={(checked) => setConfirmed(checked === true)}
              aria-describedby="restore-help"
            />
            <Label htmlFor="restore-confirm" className="text-xs font-normal leading-5">
              I understand this replaces the current data and attachments.
            </Label>
          </div>

          <AlertDialog>
            <AlertDialogTrigger asChild>
              <Button disabled={!file || !confirmed || restoring}>
                {restoring ? (
                  <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden="true" />
                ) : (
                  <FileUp data-icon="inline-start" aria-hidden="true" />
                )}
                {restoring ? "Restoring…" : "Restore backup"}
              </Button>
            </AlertDialogTrigger>
            <AlertDialogContent>
              <AlertDialogHeader>
                <AlertDialogTitle>Restore this backup?</AlertDialogTitle>
                <AlertDialogDescription>
                  Your current database and attachments will be replaced by the contents of {file?.name}.
                  A pre-restore backup is kept in the storage folder so this can be undone.
                </AlertDialogDescription>
              </AlertDialogHeader>
              <AlertDialogFooter>
                <AlertDialogCancel>Cancel</AlertDialogCancel>
                <AlertDialogAction onClick={handleRestore}>Restore</AlertDialogAction>
              </AlertDialogFooter>
            </AlertDialogContent>
          </AlertDialog>
        </div>

        <div role="status" aria-live="polite" className="space-y-1 text-sm">
          {error && (
            <p role="alert" className="text-destructive">
              {error}
            </p>
          )}
          {result && (
            <p className="text-muted-foreground">
              Restored {result.counts.applications} application(s), {result.counts.resumes} resume(s) and{" "}
              {result.counts.history_entries} history entr{result.counts.history_entries === 1 ? "y" : "ies"}.
              Safety copy: <code>{result.safety_backup}</code>. Reload the page to see the restored data.
            </p>
          )}
        </div>
      </CardContent>
    </Card>
  )
}
