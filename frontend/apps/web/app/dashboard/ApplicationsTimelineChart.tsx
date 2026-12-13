"use client"

import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@workspace/ui/components/card"
import { Skeleton } from "@workspace/ui/components/skeleton"
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"
import { ChartNoAxesCombined } from "lucide-react"
import { useHeatmap } from "@/hooks/useHeatmap"
import type { HeatmapItem } from "@/types"

function buildMonths(
  items: HeatmapItem[]
): { label: string; applications: number }[] {
  const now = new Date()
  const months: { key: string; label: string; applications: number }[] = []
  const index = new Map<string, number>()
  for (let offset = 5; offset >= 0; offset -= 1) {
    const date = new Date(now.getFullYear(), now.getMonth() - offset, 1)
    const key = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`
    index.set(key, months.length)
    months.push({
      key,
      label: date.toLocaleDateString(undefined, { month: "short" }),
      applications: 0,
    })
  }
  for (const item of items) {
    const slot = index.get(item.date.slice(0, 7))
    if (slot !== undefined) {
      const month = months[slot]
      if (month) month.applications += item.count
    }
  }
  return months.map(({ label, applications }) => ({ label, applications }))
}

export function ApplicationsTimelineChart() {
  const { data, isLoading, error } = useHeatmap()

  if (isLoading) {
    return (
      <Card>
        <CardHeader>
          <Skeleton className="h-5 w-40" />
        </CardHeader>
        <CardContent>
          <Skeleton className="h-64 w-full" />
        </CardContent>
      </Card>
    )
  }

  if (error) {
    return (
      <Card>
        <CardContent className="pt-6">
          <p className="text-sm text-destructive">
            Failed to load application history: {error}
          </p>
        </CardContent>
      </Card>
    )
  }

  const months = buildMonths(data)
  const total = months.reduce((sum, month) => sum + month.applications, 0)

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <ChartNoAxesCombined /> Applications by month
        </CardTitle>
      </CardHeader>
      <CardContent>
        {total === 0 ? (
          <div className="space-y-1">
            <p className="text-sm text-muted-foreground">
              No applications in the last six months.
            </p>
          </div>
        ) : (
          <ResponsiveContainer width="100%" height={205}>
            <BarChart data={months} margin={{ top: 8, right: 16 }}>
              <CartesianGrid
                stroke="var(--border)"
                strokeDasharray="3 3"
                vertical={false}
              />
              <XAxis dataKey="label" tickLine={false} axisLine={false} />
              <YAxis
                allowDecimals={false}
                tickLine={false}
                axisLine={false}
                width={28}
              />
              <Tooltip
                contentStyle={{
                  background: "var(--popover)",
                  borderColor: "var(--border)",
                  borderRadius: 8,
                }}
                cursor={{ fill: "var(--muted)" }}
                formatter={(value) => [`${value}`, "Applications"]}
              />
              <Bar
                dataKey="applications"
                fill="var(--primary)"
                radius={[4, 4, 0, 0]}
                maxBarSize={48}
              />
            </BarChart>
          </ResponsiveContainer>
        )}
      </CardContent>
    </Card>
  )
}
