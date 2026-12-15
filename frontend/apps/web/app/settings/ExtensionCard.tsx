"use client"

import { useEffect, useState } from "react"
import {
  Check,
  Copy,
  KeyRound,
  Loader2,
  Puzzle,
  ShieldCheck,
  Unplug,
} from "lucide-react"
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
import { Badge } from "@workspace/ui/components/badge"
import { Button } from "@workspace/ui/components/button"
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@workspace/ui/components/card"
import { Input } from "@workspace/ui/components/input"
import { Label } from "@workspace/ui/components/label"
import { apiRequest } from "@/services/api-client"
import { getApiBase } from "@/services/api-base"

type Persistence = "system" | "session"

interface PairingStatus {
  paired: boolean
  persistence: Persistence | null
}

interface PairingToken extends PairingStatus {
  token: string
}

export function ExtensionCard() {
  const [status, setStatus] = useState<PairingStatus | null>(null)
  const [token, setToken] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [copied, setCopied] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [apiUrl, setApiUrl] = useState(() =>
    (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "")
  )

  async function loadStatus() {
    setLoading(true)
    setError(null)
    const result = await apiRequest<PairingStatus>("/api/extension/pairing")
    setLoading(false)
    if (result.error || !result.data) {
      setError(result.error ?? "Could not read the pairing status")
      return
    }
    setStatus(result.data)
  }

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- runtime config is only available in the browser
    setApiUrl(getApiBase())
    void loadStatus()
  }, [])

  async function handleCreate() {
    if (busy) return
    setBusy(true)
    setError(null)
    const result = await apiRequest<PairingToken>("/api/extension/pairing", {
      method: "POST",
    })
    setBusy(false)
    if (result.error || !result.data) {
      const message = result.error ?? "Could not create a pairing token"
      setError(message)
      toast.error(message)
      return
    }
    setStatus({ paired: true, persistence: result.data.persistence })
    setToken(result.data.token)
    setCopied(false)
    toast.success("Pairing token created")
  }

  async function handleRevoke() {
    if (busy) return
    setBusy(true)
    setError(null)
    const result = await apiRequest<PairingStatus>("/api/extension/pairing", {
      method: "DELETE",
    })
    setBusy(false)
    if (result.error || !result.data) {
      const message = result.error ?? "Could not revoke the pairing"
      setError(message)
      toast.error(message)
      return
    }
    setStatus(result.data)
    setToken(null)
    setCopied(false)
    toast.success("Extension access revoked")
  }

  async function copyToken() {
    if (!token) return
    try {
      await navigator.clipboard.writeText(token)
      setCopied(true)
      toast.success("Token copied")
    } catch {
      toast.error("Could not copy automatically. Select the token and copy it.")
    }
  }

  const persistenceLabel =
    status?.persistence === "system"
      ? "Saved in this computer's keyring."
      : "Stored for this app session only. Pair again after restarting the app."

  return (
    <Card id="browser-extension">
      <CardHeader>
        <div className="space-y-1">
          <CardTitle className="flex items-center gap-2 text-base">
            <Puzzle className="size-4" aria-hidden="true" />
            Browser extension
          </CardTitle>
          <p className="text-xs text-muted-foreground">
            Connect the Chrome or Edge extension to capture jobs and check how
            well a posting fits your profile. Access stays on this device.
          </p>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        {loading ? (
          <p className="flex items-center gap-2 text-sm text-muted-foreground">
            <Loader2 className="size-4 animate-spin" aria-hidden="true" />
            Checking pairing status…
          </p>
        ) : status ? (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border p-3">
            <div className="flex items-start gap-3">
              {status.paired ? (
                <ShieldCheck
                  className="mt-0.5 size-4 text-primary"
                  aria-hidden="true"
                />
              ) : (
                <KeyRound
                  className="mt-0.5 size-4 text-muted-foreground"
                  aria-hidden="true"
                />
              )}
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="text-sm font-medium">
                    {status.paired ? "Paired" : "Not paired"}
                  </p>
                  <Badge variant={status.paired ? "secondary" : "outline"}>
                    {status.paired ? "Connected" : "No access"}
                  </Badge>
                </div>
                <p className="text-xs text-muted-foreground">
                  {status.paired
                    ? persistenceLabel
                    : "Create a token to let the extension reach this app."}
                </p>
              </div>
            </div>

            {status.paired ? (
              <AlertDialog>
                <AlertDialogTrigger asChild>
                  <Button variant="outline" disabled={busy}>
                    <Unplug data-icon="inline-start" aria-hidden="true" />
                    Revoke access
                  </Button>
                </AlertDialogTrigger>
                <AlertDialogContent>
                  <AlertDialogHeader>
                    <AlertDialogTitle>Revoke extension access?</AlertDialogTitle>
                    <AlertDialogDescription>
                      The extension will stop working immediately. You can
                      create a new token later.
                    </AlertDialogDescription>
                  </AlertDialogHeader>
                  <AlertDialogFooter>
                    <AlertDialogCancel>Cancel</AlertDialogCancel>
                    <AlertDialogAction onClick={() => void handleRevoke()}>
                      Revoke
                    </AlertDialogAction>
                  </AlertDialogFooter>
                </AlertDialogContent>
              </AlertDialog>
            ) : (
              <Button onClick={() => void handleCreate()} disabled={busy}>
                {busy ? (
                  <Loader2
                    className="animate-spin"
                    data-icon="inline-start"
                    aria-hidden="true"
                  />
                ) : (
                  <KeyRound data-icon="inline-start" aria-hidden="true" />
                )}
                {busy ? "Creating…" : "Create pairing token"}
              </Button>
            )}
          </div>
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border p-3">
            <p className="text-sm text-muted-foreground">
              Pairing status is unavailable.
            </p>
            <Button variant="outline" onClick={() => void loadStatus()}>
              Try again
            </Button>
          </div>
        )}

        {token && (
          <div className="space-y-3 rounded-md border p-3">
            <div className="space-y-1">
              <Label htmlFor="extension-token">Pairing token</Label>
              <p id="extension-token-help" className="text-xs text-muted-foreground">
                Copy this token now. It is shown once and cannot be recovered.
              </p>
            </div>
            <div className="flex flex-col gap-2 sm:flex-row">
              <Input
                id="extension-token"
                value={token}
                readOnly
                spellCheck={false}
                autoComplete="off"
                aria-describedby="extension-token-help"
                className="font-mono text-xs"
                onFocus={(event) => event.currentTarget.select()}
              />
              <Button
                type="button"
                variant="outline"
                onClick={() => void copyToken()}
                className="shrink-0"
              >
                {copied ? (
                  <Check data-icon="inline-start" aria-hidden="true" />
                ) : (
                  <Copy data-icon="inline-start" aria-hidden="true" />
                )}
                {copied ? "Copied" : "Copy"}
              </Button>
            </div>
            <ol className="list-decimal space-y-1 pl-5 text-xs text-muted-foreground">
              <li>Open the extension popup and select Settings.</li>
              <li>
                Set the API URL to <code className="break-all">{apiUrl}</code>.
              </li>
              <li>Paste the token and save.</li>
            </ol>
          </div>
        )}

        <div role="status" aria-live="polite">
          {error && (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          )}
        </div>
      </CardContent>
    </Card>
  )
}
