"use client"

import Link from "next/link"
import { PageHeader } from "../PageHeader"
import { Plus } from "lucide-react"
import { useState, useEffect } from "react"
import {
  BookmarkPlus,
  Download,
  LayoutGrid,
  Link2,
  Settings,
  Table2,
} from "lucide-react"
import { Button } from "@workspace/ui/components/button"
import { Skeleton } from "@workspace/ui/components/skeleton"
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from "@workspace/ui/components/tooltip"
import { useApplications } from "@/hooks/useApplications"
import { useCompanies } from "@/hooks/useCompanies"
import { usePlatforms } from "@/hooks/usePlatforms"
import { usePreference } from "@/hooks/usePreference"
import { useResumeMap } from "@/hooks/useResumeMap"
import { applicationsCsvUrl } from "@/services/data-transfer.service"
import { getApplication } from "@/services/applications.service"
import type { ApplicationFilters, ApplicationResponse } from "@/types"
import { ApplicationBoard } from "./ApplicationBoard"
import { ApplicationFiltersBar } from "./ApplicationFilters"
import { ApplicationForm } from "./ApplicationForm"
import { ApplicationTable } from "./ApplicationTable"
import { JobCaptureDialog } from "./JobCaptureDialog"

export default function ApplicationsPage() {
  const [filters, setFilters] = useState<ApplicationFilters>({
    archived: false,
  })
  const [formOpen, setFormOpen] = useState(false)
  const [formIntent, setFormIntent] = useState<"saved" | "active">("active")
  const [selected, setSelected] = useState<ApplicationResponse | null>(null)
  const [captureOpen, setCaptureOpen] = useState(false)
  const [view, setView] = usePreference<"table" | "board">(
    "applications.view",
    "table"
  )

  const { data, isLoading, error, refetch, setData } = useApplications(filters)
  const { data: platforms } = usePlatforms()
  const { map: resumeMap } = useResumeMap()
  const { data: companies } = useCompanies()

  const platformMap = Object.fromEntries(
    platforms.map((p) => [p.id, p.name])
  ) as Record<number, string>
  const hasActiveFilters = Boolean(
    filters.q ||
    filters.work_mode ||
    filters.status ||
    filters.stage ||
    filters.platform_id != null ||
    filters.company_id != null
  )

  function openCreate(intent: "saved" | "active" = "active") {
    setSelected(null)
    setFormIntent(intent)
    setFormOpen(true)
  }

  useEffect(() => {
    function checkAction() {
      const hash = window.location.hash
      if (hash !== "#new" && hash !== "#save") return
      openCreate(hash === "#save" ? "saved" : "active")
      window.history.replaceState(
        null,
        "",
        window.location.pathname + window.location.search
      )
    }
    checkAction()
    window.addEventListener("hashchange", checkAction)
    return () => window.removeEventListener("hashchange", checkAction)
  }, [])

  function openEdit(application: ApplicationResponse) {
    setFormIntent("active")
    if (application.job_description !== undefined) {
      setSelected(application)
      setFormOpen(true)
      return
    }
    void getApplication(application.id).then((result) => {
      setSelected(result.data ?? application)
      setFormOpen(true)
    })
  }

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="Applications"
        subtitle={filters.archived ? "Archived applications" : undefined}
      >
        <Button variant="outline" onClick={() => setCaptureOpen(true)}>
          <Link2 data-icon="inline-start" />
          Capture from URL
        </Button>
        <Button variant="outline" onClick={() => openCreate("saved")}>
          <BookmarkPlus data-icon="inline-start" />
          Save job
        </Button>
        <Button onClick={() => openCreate("active")}>
          <Plus />
          New Application
        </Button>
      </PageHeader>

      <div className="application-toolbar">
        <ApplicationFiltersBar filters={filters} onChange={setFilters} />
        <div className="ml-auto flex flex-wrap items-center justify-end gap-2">
          <div
            role="group"
            aria-label="Application view"
            className="view-choice"
          >
            <Button
              variant={view === "table" ? "secondary" : "outline"}
              size="sm"
              aria-pressed={view === "table"}
              onClick={() => setView("table")}
            >
              <Table2 data-icon="inline-start" aria-hidden="true" />
              Table
            </Button>
            <Button
              variant={view === "board" ? "secondary" : "outline"}
              size="sm"
              aria-pressed={view === "board"}
              onClick={() => setView("board")}
            >
              <LayoutGrid data-icon="inline-start" aria-hidden="true" />
              Board
            </Button>
          </div>
          <Button variant="outline" asChild>
            <a
              href={applicationsCsvUrl(filters.archived ?? false)}
              download
              aria-label="Export CSV"
              title="Export CSV"
            >
              <Download data-icon="inline-start" aria-hidden="true" />
              <span className="hidden sm:inline">Export CSV</span>
            </a>
          </Button>
          <TooltipProvider>
            <Tooltip>
              <TooltipTrigger asChild>
                <Button variant="outline" size="icon" asChild>
                  <Link
                    href="/settings#applications-table"
                    aria-label="Customize table columns"
                  >
                    <Settings />
                  </Link>
                </Button>
              </TooltipTrigger>
              <TooltipContent>Customize table columns</TooltipContent>
            </Tooltip>
          </TooltipProvider>
        </div>
      </div>

      {isLoading ? (
        <div className="space-y-2">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-12 w-full" />
          ))}
        </div>
      ) : error ? (
        <div role="alert" className="text-sm">
          Could not load applications. {error}{" "}
          <Button variant="link" onClick={refetch}>
            Retry
          </Button>
        </div>
      ) : !data.length && !hasActiveFilters && !filters.archived ? (
        <div className="start-panel">
          <h2>No applications yet</h2>
        </div>
      ) : view === "board" ? (
        <ApplicationBoard
          data={data}
          platforms={platformMap}
          hasActiveFilters={hasActiveFilters}
          onClearFilters={() =>
            setFilters({ archived: filters.archived ?? false })
          }
          onEdit={openEdit}
          onRefresh={(updater) => {
            if (updater) {
              setData((current) => updater(current))
            } else {
              refetch()
            }
          }}
        />
      ) : (
        <ApplicationTable
          data={data}
          platforms={platformMap}
          resumeMap={resumeMap}
          companies={companies}
          archived={filters.archived ?? false}
          hasActiveFilters={hasActiveFilters}
          onClearFilters={() =>
            setFilters({ archived: filters.archived ?? false })
          }
          onEdit={openEdit}
          onRefresh={(updater) => {
            if (updater) {
              setData((current) => updater(current))
            } else {
              refetch()
            }
          }}
        />
      )}

      <ApplicationForm
        selectedApplication={selected}
        open={formOpen}
        onOpenChange={setFormOpen}
        onSuccess={refetch}
        initialStatus={formIntent}
      />
      <JobCaptureDialog
        open={captureOpen}
        onOpenChange={setCaptureOpen}
        onSuccess={refetch}
      />
    </div>
  )
}
