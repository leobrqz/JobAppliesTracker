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
import { ChartNoAxesColumn } from "lucide-react"
import { useStatusDistribution } from "@/hooks/useStatusDistribution"
import type { StatusDistributionItem } from "@/types"

export function StatusDistributionChart() {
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
          <p className="text-sm text-destructive">
            Failed to load stage distribution: {error}
          </p>
        </CardContent>
      </Card>
    )
  }

  if (data.length === 0) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>
            <ChartNoAxesColumn /> Pipeline by stage
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-1">
          <p className="text-sm text-muted-foreground">
            No active applications.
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
        <CardTitle>
          <ChartNoAxesColumn /> Pipeline by stage
        </CardTitle>
      </CardHeader>
      <CardContent>
        <ResponsiveContainer width="100%" height={205}>
          <BarChart
            data={chartData}
            layout="vertical"
            margin={{ left: 8, right: 24 }}
          >
            <CartesianGrid
              stroke="var(--border)"
              strokeDasharray="3 3"
              horizontal={false}
            />
            <XAxis
              type="number"
              allowDecimals={false}
              tickLine={false}
              axisLine={false}
            />
            <YAxis
              type="category"
              dataKey="name"
              width={96}
              tickLine={false}
              axisLine={false}
              tickFormatter={(value: string) => value.replace(/_/g, " ")}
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
              fill="var(--chart-2)"
              radius={[0, 4, 4, 0]}
              maxBarSize={28}
            />
          </BarChart>
        </ResponsiveContainer>
      </CardContent>
    </Card>
  )
}
