"use client"

import Link from "next/link"
import { Card, CardContent, CardHeader, CardTitle } from "@workspace/ui/components/card"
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
import { useDashboardWidgets } from "@/hooks/useDashboardWidgets"
import { useStatusDistribution } from "@/hooks/useStatusDistribution"
import type { StatusDistributionItem } from "@/types"

export function StatusDistributionChart() {
  const [widgets] = useDashboardWidgets()
  if (!widgets.showStatusDistribution) return null

  const { data, isLoading, error } = useStatusDistribution()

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
          <p className="text-sm text-destructive">Failed to load stage distribution: {error}</p>
        </CardContent>
      </Card>
    )
  }

  if (data.length === 0) {
    return (
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Pipeline by Stage</CardTitle>
        </CardHeader>
        <CardContent className="space-y-1">
          <p className="text-sm text-muted-foreground">No active applications yet.</p>
          <p className="text-xs text-muted-foreground">
            Saved jobs stay out of this chart until you mark them as applied.{" "}
            <Link href="/applications" className="underline underline-offset-4">
              Go to applications
            </Link>
          </p>
        </CardContent>
      </Card>
    )
  }

  const chartData = data.map((item: StatusDistributionItem) => ({
    name: item.stage,
    applications: item.count,
  }))

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Pipeline by Stage</CardTitle>
      </CardHeader>
      <CardContent>
        <ResponsiveContainer width="100%" height={260}>
          <BarChart data={chartData} layout="vertical" margin={{ left: 8, right: 24 }}>
            <CartesianGrid strokeDasharray="3 3" horizontal={false} />
            <XAxis type="number" allowDecimals={false} tickLine={false} axisLine={false} />
            <YAxis
              type="category"
              dataKey="name"
              width={96}
              tickLine={false}
              axisLine={false}
              tickFormatter={(value: string) => value.replace(/_/g, " ")}
            />
            <Tooltip formatter={(value) => [`${value}`, "Applications"]} />
            <Bar dataKey="applications" fill="#6366f1" radius={[0, 4, 4, 0]} maxBarSize={28} />
          </BarChart>
        </ResponsiveContainer>
      </CardContent>
    </Card>
  )
}
