"use client"

import { useEffect, useRef, useState } from "react"
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  ExternalLink,
  Loader2,
  RefreshCw,
  RotateCw,
  ShieldCheck,
} from "lucide-react"
import { Button } from "@workspace/ui/components/button"
import { Card, CardContent, CardHeader, CardTitle } from "@workspace/ui/components/card"
import {
  checkForUpdate,
  getUpdateStatus,
  installUpdate,
  type UpdateStatus,
} from "@/services/update.service"

function isBusyStatus(status: UpdateStatus | null): boolean {
  return Boolean(
    status &&
      (status.installing ||
        status.status === "downloading" ||
        status.status === "verifying" ||
        status.status === "restarting")
  )
}

function formatChecked(value: string | null): string | null {
  if (!value) return null
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return null
  return parsed.toLocaleString()
}

export function UpdateCard() {
  const [status, setStatus] = useState<UpdateStatus | null>(null)
  const [loading, setLoading] = useState(true)
  const [checking, setChecking] = useState(false)
  const [starting, setStarting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const initialVersion = useRef<string | null>(null)
  const pollStarted = useRef<number | null>(null)

  useEffect(() => {
    let cancelled = false
    void getUpdateStatus().then((result) => {
      if (cancelled) return
      if (result.data) {
        if (!initialVersion.current) initialVersion.current = result.data.current_version
        setStatus(result.data)
      } else {
        setError(result.error)
      }
      setLoading(false)
    })
    return () => {
      cancelled = true
    }
  }, [])

  const polling = isBusyStatus(status)

  useEffect(() => {
    if (!polling) {
      pollStarted.current = null
      return
    }
    if (pollStarted.current === null) pollStarted.current = Date.now()
    const timer = window.setInterval(async () => {
      const result = await getUpdateStatus()
      if (result.data) {
        const next = result.data
        if (
          initialVersion.current &&
          next.current_version !== initialVersion.current &&
          !next.installing
        ) {
          window.clearInterval(timer)
          window.location.reload()
          return
        }
        setStatus(next)
        if (next.status === "error") window.clearInterval(timer)
        return
      }
      if (pollStarted.current && Date.now() - pollStarted.current > 90_000) {
        window.clearInterval(timer)
        setStatus((previous) =>
          previous
            ? {
                ...previous,
                installing: false,
                status: "error",
                message:
                  "The restart is taking longer than expected. Close and reopen JobTracker to finish updating.",
              }
            : previous
        )
      }
    }, 1000)
    return () => window.clearInterval(timer)
  }, [polling])

  async function handleCheck() {
    if (checking || starting || polling) return
    setChecking(true)
    setError(null)
    const result = await checkForUpdate()
    setChecking(false)
    if (result.data) {
      setStatus(result.data)
    } else {
      setError(result.error)
    }
  }

  async function handleInstall() {
    if (checking || starting || polling) return
    setStarting(true)
    setError(null)
    const result = await installUpdate()
    setStarting(false)
    if (result.data) {
      setStatus(result.data)
    } else {
      setError(result.error)
    }
  }

  const checkedLabel = formatChecked(status?.last_checked ?? null)
  const busy = loading || checking || starting || polling
  const hasError = Boolean(error || status?.error)
  const statusMessage =
    status?.status === "restarting"
      ? status.message || "Restarting JobTracker to finish the update…"
      : polling
        ? status?.message
        : status?.message || "Check GitHub for a newer stable version."

  return (
    <Card id="updates">
      <CardHeader>
        <div className="flex flex-col gap-1">
          <CardTitle className="flex items-center gap-2 text-base">
            <RefreshCw className="size-4" aria-hidden="true" />
            Updates
            {status && (
              <span className="rounded-full border px-2 py-0.5 text-[11px] font-medium text-muted-foreground">
                v{status.current_version}
              </span>
            )}
          </CardTitle>
          <p className="text-xs text-muted-foreground">
            Signed updates are downloaded from this project&apos;s stable GitHub
            releases. Your data, settings and API keys stay in the data folder.
          </p>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <div
          className="flex items-start gap-3 rounded-md border p-3 text-sm"
          role="status"
          aria-live="polite"
        >
          <span className="mt-0.5 shrink-0" aria-hidden="true">
            {loading || checking ? (
              <Loader2 className="size-4 animate-spin text-muted-foreground" />
            ) : status?.status === "restarting" ? (
              <RotateCw className="size-4 animate-spin text-muted-foreground" />
            ) : hasError ? (
              <AlertTriangle className="size-4 text-destructive" />
            ) : status?.update_available ? (
              <Download className="size-4" />
            ) : (
              <CheckCircle2 className="size-4 text-emerald-600 dark:text-emerald-400" />
            )}
          </span>
          <div className="min-w-0 flex-1 space-y-1">
            <p className="font-medium">
              {loading
                ? "Reading update status…"
                : checking
                  ? "Checking for updates…"
                  : status?.update_available && status.latest_version
                    ? status.status === "restarting"
                      ? `Version ${status.latest_version} is ready`
                      : `Version ${status.latest_version} is available`
                    : hasError
                      ? "Update status unavailable"
                      : "You're up to date"}
            </p>
            {hasError && (
              <p role="alert" className="text-xs text-destructive">
                {error ?? status?.error}
              </p>
            )}
            {!hasError && statusMessage && (
              <p className="text-xs text-muted-foreground">{statusMessage}</p>
            )}
            {polling &&
              status &&
              (status.status === "downloading" ||
                status.status === "verifying") && (
                <div className="space-y-1 pt-1">
                  <div
                    className="h-1.5 overflow-hidden rounded-full bg-muted"
                    role="progressbar"
                    aria-label="Update progress"
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={Math.max(0, Math.min(100, status.progress))}
                  >
                    <div
                      className="h-full rounded-full bg-primary transition-all"
                      style={{
                        width: `${Math.max(4, Math.min(100, status.progress))}%`,
                      }}
                    />
                  </div>
                  <p className="text-[11px] text-muted-foreground">
                    {status.status === "downloading"
                      ? `Downloading ${Math.round(status.progress)}%`
                      : `Verifying package ${Math.round(status.progress)}%`}
                  </p>
                </div>
              )}
            {checkedLabel && !polling && (
              <p className="text-[11px] text-muted-foreground">
                Last checked: {checkedLabel}
              </p>
            )}
          </div>
        </div>

        {status && !status.portable && (
          <p className="rounded-md border border-dashed p-3 text-xs text-muted-foreground">
            Development mode: automatic install is enabled in the portable
            Windows build. You can still check which stable release is latest,
            or download it from GitHub.
          </p>
        )}

        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            variant="outline"
            onClick={() => void handleCheck()}
            disabled={busy}
          >
            {checking ? (
              <Loader2 data-icon="inline-start" className="animate-spin" aria-hidden="true" />
            ) : (
              <RefreshCw data-icon="inline-start" aria-hidden="true" />
            )}
            {checking ? "Checking…" : "Check for updates"}
          </Button>

          {status?.update_available && status.portable && status.latest_version && (
            <Button
              type="button"
              onClick={() => void handleInstall()}
              disabled={busy}
            >
              {polling || starting ? (
                <Loader2 data-icon="inline-start" className="animate-spin" aria-hidden="true" />
              ) : (
                <Download data-icon="inline-start" aria-hidden="true" />
              )}
              {status.status === "restarting"
                ? "Restarting…"
                : polling || starting
                  ? "Updating…"
                  : `Update to v${status.latest_version} and restart`}
            </Button>
          )}

          {status?.releases_url && (
            <Button type="button" variant="ghost" asChild>
              <a
                href={status.manual_update_url || status.releases_url}
                target="_blank"
                rel="noreferrer"
              >
                <ExternalLink data-icon="inline-start" aria-hidden="true" />
                Manual download
              </a>
            </Button>
          )}
        </div>

        {status?.update_available && status.release_url && (
          <p className="flex items-start gap-2 text-xs text-muted-foreground">
            <ShieldCheck className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
            <span>
              Updates are verified against a signed manifest before the launcher
              replaces the app files. If anything fails, the previous version is
              restored and your data stays untouched.{" "}
              <a
                href={status.release_url}
                target="_blank"
                rel="noreferrer"
                className="underline underline-offset-2"
              >
                Release notes
              </a>
            </span>
          </p>
        )}
      </CardContent>
    </Card>
  )
}
