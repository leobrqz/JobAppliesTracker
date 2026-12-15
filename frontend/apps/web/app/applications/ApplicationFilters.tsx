"use client"

import { useEffect, useRef, useState } from "react"
import { ListFilter, Search } from "lucide-react"
import { Input } from "@workspace/ui/components/input"
import { Label } from "@workspace/ui/components/label"
import { Button } from "@workspace/ui/components/button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@workspace/ui/components/select"
import { useCompanies } from "@/hooks/useCompanies"
import { usePlatforms } from "@/hooks/usePlatforms"
import { useStages } from "@/hooks/useStages"
import {
  STAGE_OPTIONS as DEFAULT_STAGE_OPTIONS,
  STATUS_OPTIONS,
  STATUS_LABELS,
  WORK_MODE_LABELS,
  WORK_MODE_OPTIONS,
} from "@/lib/application-options"
import type {
  ApplicationFilters,
  CompanyResponse,
  JobPlatformResponse,
} from "@/types"

const ALL_SENTINEL = "__all__"

interface Props {
  filters: ApplicationFilters
  onChange: (filters: ApplicationFilters) => void
}

export function ApplicationFiltersBar({ filters, onChange }: Props) {
  const [expanded, setExpanded] = useState(false)
  const [search, setSearch] = useState(filters.q ?? "")
  const lastSent = useRef(filters.q ?? "")
  useEffect(() => {
    const external = filters.q ?? ""
    if (external !== lastSent.current) {
      lastSent.current = external
      setSearch(external)
    }
  }, [filters.q])
  useEffect(() => {
    if (search === lastSent.current) return
    // Send the first keystroke and clearing immediately; debounce the rest.
    const immediate = lastSent.current === "" || search === ""
    const timer = window.setTimeout(() => {
      lastSent.current = search
      onChange({ ...filters, q: search || undefined })
    }, immediate ? 0 : 150)
    return () => window.clearTimeout(timer)
  }, [search, filters, onChange])
  const { data: platforms } = usePlatforms()
  const { data: companies } = useCompanies()
  const { data: stages } = useStages()
  const stageOptions =
    stages.length > 0
      ? stages.map((stage) => stage.name)
      : [...DEFAULT_STAGE_OPTIONS]

  const hasActiveFilters =
    Boolean(filters.q) ||
    Boolean(filters.work_mode) ||
    Boolean(filters.status) ||
    Boolean(filters.stage) ||
    filters.platform_id != null ||
    filters.company_id != null ||
    Boolean(filters.archived)

  function update(patch: Partial<ApplicationFilters>) {
    onChange({ ...filters, ...patch })
  }

  return (
    <div className="contents">
      <div className="directory-search">
        <Search />
        <Label className="sr-only" htmlFor="applications-search">
          Search
        </Label>
        <Input
          id="applications-search"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          placeholder="Company, role, stage…"
          type="search"
        />
      </div>

      <Button
        variant="outline"
        aria-expanded={expanded}
        onClick={() => setExpanded((v) => !v)}
      >
        <ListFilter />
        Filters{" "}
        {Object.values({ ...filters, q: undefined }).filter(Boolean).length ||
          ""}
      </Button>
      {expanded && (
        <div className="filter-panel">
          <div className="space-y-1">
            <Label className="text-xs">Work mode</Label>
            <Select
              value={filters.work_mode ?? ALL_SENTINEL}
              onValueChange={(v: string) =>
                update({ work_mode: v === ALL_SENTINEL ? undefined : v })
              }
            >
              <SelectTrigger aria-label="Work mode" className="w-full">
                <SelectValue placeholder="All modes" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL_SENTINEL}>All modes</SelectItem>
                {WORK_MODE_OPTIONS.map((mode) => (
                  <SelectItem key={mode} value={mode}>
                    {WORK_MODE_LABELS[mode]}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="space-y-1">
            <Label className="text-xs">Status</Label>
            <Select
              value={filters.status ?? ALL_SENTINEL}
              onValueChange={(v: string) =>
                update({ status: v === ALL_SENTINEL ? undefined : v })
              }
            >
              <SelectTrigger aria-label="Status" className="w-full">
                <SelectValue placeholder="All statuses" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL_SENTINEL}>All statuses</SelectItem>
                {STATUS_OPTIONS.map((s) => (
                  <SelectItem key={s} value={s}>
                    {STATUS_LABELS[s]}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="space-y-1">
            <Label className="text-xs">Stage</Label>
            <Select
              value={filters.stage ?? ALL_SENTINEL}
              onValueChange={(v: string) =>
                update({ stage: v === ALL_SENTINEL ? undefined : v })
              }
            >
              <SelectTrigger aria-label="Stage" className="w-full">
                <SelectValue placeholder="All stages" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL_SENTINEL}>All stages</SelectItem>
                {stageOptions.map((s) => (
                  <SelectItem key={s} value={s}>
                    {s}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="space-y-1">
            <Label className="text-xs">Platform</Label>
            <Select
              value={
                filters.platform_id != null
                  ? String(filters.platform_id)
                  : ALL_SENTINEL
              }
              onValueChange={(v: string) =>
                update({
                  platform_id: v === ALL_SENTINEL ? undefined : parseInt(v),
                })
              }
            >
              <SelectTrigger aria-label="Platform" className="w-full">
                <SelectValue placeholder="All platforms" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL_SENTINEL}>All platforms</SelectItem>
                {platforms.map((p: JobPlatformResponse) => (
                  <SelectItem key={p.id} value={String(p.id)}>
                    {p.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          {companies.length > 0 && (
            <div className="space-y-1">
              <Label className="text-xs">Company</Label>
              <Select
                value={
                  filters.company_id != null
                    ? String(filters.company_id)
                    : ALL_SENTINEL
                }
                onValueChange={(v: string) =>
                  update({
                    company_id: v === ALL_SENTINEL ? undefined : parseInt(v),
                  })
                }
              >
                <SelectTrigger aria-label="Company" className="w-full">
                  <SelectValue placeholder="All companies" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={ALL_SENTINEL}>All companies</SelectItem>
                  {companies.map((c: CompanyResponse) => (
                    <SelectItem key={c.id} value={String(c.id)}>
                      {c.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          )}

          <div className="space-y-1">
            <Label className="text-xs">View</Label>
            <Select
              value={filters.archived ? "archived" : "active"}
              onValueChange={(v: string) =>
                update({ archived: v === "archived" })
              }
            >
              <SelectTrigger aria-label="View" className="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="active">Active</SelectItem>
                <SelectItem value="archived">Archived</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </div>
      )}
      {hasActiveFilters && (
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="text-primary"
          onClick={() => onChange({ archived: false })}
        >
          Clear filters
        </Button>
      )}
    </div>
  )
}
