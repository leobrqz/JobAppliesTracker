"use client"

import Link from "next/link"
import { useState } from "react"
import { BookmarkPlus, Download, LayoutGrid, Link2, Settings, Table2 } from "lucide-react"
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
import type { ApplicationFilters, ApplicationResponse } from "@/types"
import { ApplicationBoard } from "./ApplicationBoard"
import { ApplicationFiltersBar } from "./ApplicationFilters"
import { ApplicationForm } from "./ApplicationForm"
import { ApplicationTable } from "./ApplicationTable"
import { JobCaptureDialog } from "./JobCaptureDialog"

export default function ApplicationsPage() {
  const [filters, setFilters] = useState<ApplicationFilters>({ archived: false })
  const [formOpen, setFormOpen] = useState(false)
  const [formIntent, setFormIntent] = useState<"saved" | "active">("active")
  const [selected, setSelected] = useState<ApplicationResponse | null>(null)
  const [captureOpen, setCaptureOpen] = useState(false)
  const [view, setView] = usePreference<"table" | "board">("applications.view", "table")

  const { data, isLoading, error, refetch, setData } = useApplications(filters)
  const { data: platforms } = usePlatforms()
  const { map: resumeMap } = useResumeMap()
  const { data: companies } = useCompanies()

  const platformMap = Object.fromEntries(platforms.map((p) => [p.id, p.name])) as Record<number, string>
  const hasActiveFilters = Boolean(
    filters.q ||
      filters.work_mode ||
      filters.status ||
      filters.stage ||
      filters.platform_id != null ||
      filters.company_id != null,
  )

  function openCreate(intent: "saved" | "active" = "active") {
    setSelected(null)
    setFormIntent(intent)
    setFormOpen(true)
  }

  function openEdit(application: ApplicationResponse) {
    setSelected(application)
    setFormIntent("active")
    setFormOpen(true)
  }

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Applications</h1>

      <div className="flex flex-wrap items-end gap-4">
        <ApplicationFiltersBar filters={filters} onChange={setFilters} />
        <div className="ml-auto flex flex-wrap items-center justify-end gap-2">
          <div role="group" aria-label="Application view" className="flex items-center gap-1">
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
            <a href={applicationsCsvUrl(filters.archived ?? false)} download>
              <Download data-icon="inline-start" aria-hidden="true" />
              Export CSV
            </a>
          </Button>
          <TooltipProvider>
            <Tooltip>
              <TooltipTrigger asChild>
                <Button variant="outline" size="icon" asChild>
                  <Link href="/settings#applications-table" aria-label="Customize table columns">
                    <Settings />
                  </Link>
                </Button>
              </TooltipTrigger>
              <TooltipContent>Customize table columns</TooltipContent>
            </Tooltip>
          </TooltipProvider>
          <Button variant="outline" onClick={() => setCaptureOpen(true)}>
            <Link2 data-icon="inline-start" />
            Quick capture
          </Button>
          <Button variant="outline" onClick={() => openCreate("saved")}>
            <BookmarkPlus data-icon="inline-start" />
            Save Job
          </Button>
          <Button onClick={() => openCreate("active")}>New Application</Button>
        </div>
      </div>

      {isLoading ? (
        <div className="space-y-2">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-12 w-full" />
          ))}
        </div>
      ) : error ? (
        <p className="text-sm text-destructive">Failed to load applications: {error}</p>
      ) : view === "board" ? (
        <ApplicationBoard
          data={data}
          platforms={platformMap}
          hasActiveFilters={hasActiveFilters}
          onClearFilters={() => setFilters({ archived: filters.archived ?? false })}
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
          onClearFilters={() => setFilters({ archived: filters.archived ?? false })}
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
      <JobCaptureDialog open={captureOpen} onOpenChange={setCaptureOpen} onSuccess={refetch} />
    </div>
  )
}
