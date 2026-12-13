"use client"

import { useMemo, useState } from "react"
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"
import { ChartNoAxesCombined } from "lucide-react"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@workspace/ui/components/card"
import { Badge } from "@workspace/ui/components/badge"
import { Button } from "@workspace/ui/components/button"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@workspace/ui/components/table"
import type { CohortItem, OverviewFilters, OverviewResponse } from "./types"
import { formatDays, formatPercent } from "./format"

type Dimension = "resume" | "platform" | "seniority" | "technology"

interface CohortRow {
  id: string
  label: string
  cohort: CohortItem
  patch: OverviewFilters | null
}

const DIMENSIONS: { id: Dimension; label: string; caption: string }[] = [
  { id: "resume", label: "CV version", caption: "How each resume performs" },
  { id: "platform", label: "Channel", caption: "Where the application came from" },
  { id: "seniority", label: "Seniority", caption: "Outcomes by target level" },
  { id: "technology", label: "Technology", caption: "Outcomes by skill mentioned" },
]

const UNKNOWN_SENIORITY = "__unknown__"
const CHART_LIMIT = 8

function buildRows(
  dimension: Dimension,
  data: OverviewResponse
): CohortRow[] {
  if (dimension === "resume") {
    return data.by_resume.map((item) => ({
      id: `resume-${item.resume_id ?? "none"}`,
      label: item.name || (item.has_resume ? "Resume" : "No resume attached"),
      cohort: item,
      patch: item.resume_id != null ? { resume_id: item.resume_id } : null,
    }))
  }
  if (dimension === "platform") {
    return data.by_platform.map((item) => ({
      id: `platform-${item.platform_id ?? "none"}`,
      label: item.name,
      cohort: item,
      patch: item.platform_id != null ? { platform_id: item.platform_id } : null,
    }))
  }
  if (dimension === "seniority") {
    return data.by_seniority.map((item) => ({
      id: `seniority-${item.seniority}`,
      label: item.seniority,
      cohort: item,
      patch: {
        seniority:
          item.seniority === "Unknown" ? UNKNOWN_SENIORITY : item.seniority,
      },
    }))
  }
  return data.by_technology.map((item) => ({
    id: `technology-${item.technology}`,
    label: item.technology,
    cohort: item,
    patch: { technology: item.technology },
  }))
}

function isActive(row: CohortRow, filters: OverviewFilters): boolean {
  if (!row.patch) return false
  return Object.entries(row.patch).every(([key, value]) => {
    const current = filters[key as keyof OverviewFilters]
    return current != null && String(current) === String(value)
  })
}

interface Props {
  data: OverviewResponse
  filters: OverviewFilters
  onDrill: (patch: OverviewFilters) => void
}

export function CohortBreakdown({ data, filters, onDrill }: Props) {
  const [dimension, setDimension] = useState<Dimension>("resume")
  const active = DIMENSIONS.find((item) => item.id === dimension) ?? {
    id: dimension,
    label: dimension,
    caption: "Application outcomes by cohort",
  }
  const rows = useMemo(() => buildRows(dimension, data), [dimension, data])
  const chartRows = rows.slice(0, CHART_LIMIT)
  const chartHeight = Math.max(210, chartRows.length * 46 + 40)
  const drillToChartRow = (_entry: unknown, index: number) => {
    const patch = chartRows[index]?.patch
    if (patch) onDrill(patch)
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <ChartNoAxesCombined />
          Rates by cohort
        </CardTitle>
        <CardDescription>
          Select a cohort to filter the pipeline.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <div className="cohort-tabs" role="group" aria-label="Cohort dimension">
          {DIMENSIONS.map((item) => (
            <button
              key={item.id}
              type="button"
              aria-pressed={dimension === item.id}
              onClick={() => setDimension(item.id)}
            >
              {item.label}
            </button>
          ))}
        </div>
        <p className="cohort-caption">
          {active.caption}
          {rows.length > CHART_LIMIT
            ? ` · showing the ${CHART_LIMIT} largest of ${rows.length} cohorts`
            : ""}
        </p>

        {rows.length === 0 ? (
          <p className="cohort-empty" role="status">
            No applications match these filters.
          </p>
        ) : (
          <>
            <div
              className="cohort-chart"
              role="img"
              aria-label={`Response, interview and offer rates by ${active.label.toLowerCase()}`}
            >
              <ResponsiveContainer width="100%" height={chartHeight}>
                <BarChart
                  data={chartRows}
                  layout="vertical"
                  margin={{ top: 4, right: 18, bottom: 4, left: 4 }}
                >
                  <CartesianGrid
                    stroke="var(--border)"
                    strokeDasharray="3 3"
                    horizontal={false}
                  />
                  <XAxis
                    type="number"
                    domain={[0, 100]}
                    tickFormatter={(value: number) => `${value}%`}
                    tickLine={false}
                    axisLine={false}
                    tick={{ fontSize: 11 }}
                  />
                  <YAxis
                    type="category"
                    dataKey="label"
                    width={122}
                    tickLine={false}
                    axisLine={false}
                    tick={{ fontSize: 11 }}
                  />
                  <Tooltip
                    contentStyle={{
                      background: "var(--popover)",
                      borderColor: "var(--border)",
                      borderRadius: 8,
                      fontSize: 12,
                    }}
                    cursor={{ fill: "var(--muted)" }}
                    content={({ active: tooltipActive, payload }) => {
                      const row = payload?.[0]?.payload as CohortRow | undefined
                      if (!tooltipActive || !row) return null
                      return (
                        <div className="grid gap-1 rounded-md border bg-popover p-2 text-xs text-popover-foreground shadow-md">
                          <strong>{row.label}</strong>
                          <span>Sample: {row.cohort.sample_size}</span>
                          <span>Response: {formatPercent(row.cohort.response_rate)}</span>
                          <span>Interview: {formatPercent(row.cohort.interview_rate)}</span>
                          <span>Offer: {formatPercent(row.cohort.offer_rate)}</span>
                        </div>
                      )
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Bar
                    dataKey="cohort.response_rate"
                    name="Response"
                    fill="var(--chart-1)"
                    radius={[0, 4, 4, 0]}
                    maxBarSize={11}
                    onClick={drillToChartRow}
                  />
                  <Bar
                    dataKey="cohort.interview_rate"
                    name="Interview"
                    fill="var(--chart-2)"
                    radius={[0, 4, 4, 0]}
                    maxBarSize={11}
                    onClick={drillToChartRow}
                  />
                  <Bar
                    dataKey="cohort.offer_rate"
                    name="Offer"
                    fill="var(--chart-3)"
                    radius={[0, 4, 4, 0]}
                    maxBarSize={11}
                    onClick={drillToChartRow}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>

            <div className="cohort-table">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{active.label}</TableHead>
                    <TableHead className="text-right">Sample</TableHead>
                    <TableHead className="text-right">Response</TableHead>
                    <TableHead className="text-right">Interview</TableHead>
                    <TableHead className="text-right">Offer</TableHead>
                    <TableHead className="text-right">
                      Avg. first reply
                    </TableHead>
                    <TableHead className="text-right">
                      <span className="sr-only">Drill down</span>
                    </TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.map((row) => {
                    const selected = isActive(row, filters)
                    return (
                      <TableRow key={row.id}>
                        <TableCell>
                          <div className="cohort-name">
                            <span>{row.label}</span>
                            {selected && (
                              <Badge variant="secondary">Filtered</Badge>
                            )}
                          </div>
                        </TableCell>
                        <TableCell className="text-right tabular-nums">
                          {row.cohort.sample_size}
                        </TableCell>
                        <TableCell className="text-right tabular-nums">
                          {formatPercent(row.cohort.response_rate)}
                        </TableCell>
                        <TableCell className="text-right tabular-nums">
                          {formatPercent(row.cohort.interview_rate)}
                        </TableCell>
                        <TableCell className="text-right tabular-nums">
                          {formatPercent(row.cohort.offer_rate)}
                        </TableCell>
                        <TableCell className="text-right tabular-nums">
                          {"avg_days_to_response" in row.cohort
                            ? formatDays(
                                (row.cohort as { avg_days_to_response?: number | null })
                                  .avg_days_to_response
                              )
                            : "—"}
                        </TableCell>
                        <TableCell className="text-right">
                          {row.patch ? (
                            <Button
                              variant="link"
                              size="sm"
                              onClick={() => onDrill(row.patch as OverviewFilters)}
                            >
                              {selected ? "Applied" : "Drill in"}
                            </Button>
                          ) : (
                            <span className="text-muted-foreground">—</span>
                          )}
                        </TableCell>
                      </TableRow>
                    )
                  })}
                </TableBody>
              </Table>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  )
}
