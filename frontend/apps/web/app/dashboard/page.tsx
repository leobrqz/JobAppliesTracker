"use client"

import Link from "next/link"
import { BookmarkPlus, Plus, SlidersHorizontal } from "lucide-react"
import { Button } from "@workspace/ui/components/button"
import { useDashboardSummary } from "@/hooks/useDashboardSummary"
import { useDashboardWidgets } from "@/hooks/useDashboardWidgets"
import { PageHeader } from "../PageHeader"
import { CalendarStrip } from "./CalendarStrip"
import { ApplicationsTimelineChart } from "./ApplicationsTimelineChart"
import { PlatformRankingTable } from "./PlatformRankingTable"
import { RecentApplicationsList } from "./RecentApplicationsList"
import { StatusDistributionChart } from "./StatusDistributionChart"
import { SummaryCards } from "./SummaryCards"
import { WeeklyHeatmap } from "./WeeklyHeatmap"
import "./dashboard.css"

export default function DashboardPage() {
  const [widgets] = useDashboardWidgets()
  const summary = useDashboardSummary()
  const empty = summary.data?.total_applications === 0
  const hasCharts =
    widgets.showTimeline ||
    widgets.showStatusDistribution ||
    widgets.showPlatformRanking ||
    widgets.showWeeklyHeatmap
  const showCharts = !summary.isLoading && !empty
  return (
    <div className="dashboard">
      <PageHeader title="Dashboard">
        <Button variant="outline" asChild>
          <Link href="/settings#dashboard">
            <SlidersHorizontal />
            Customize
          </Link>
        </Button>
        <Button variant="outline" asChild>
          <Link href="/applications#save">
            <BookmarkPlus />
            Save job
          </Link>
        </Button>
        <Button asChild>
          <Link href="/applications#new">
            <Plus />
            New Application
          </Link>
        </Button>
      </PageHeader>
      {widgets.showSummary && <SummaryCards {...summary} />}
      {(widgets.showRecentApplications || widgets.showCalendarStrip) && (
        <div className="widget-row">
          {widgets.showRecentApplications && <RecentApplicationsList />}
          {widgets.showCalendarStrip && <CalendarStrip />}
        </div>
      )}
      {empty && hasCharts && !widgets.showRecentApplications && (
        <p className="text-sm text-muted-foreground">No applications yet.</p>
      )}
      {showCharts &&
        (widgets.showTimeline || widgets.showStatusDistribution) && (
          <div className="widget-row">
            {widgets.showTimeline && <ApplicationsTimelineChart />}
            {widgets.showStatusDistribution && <StatusDistributionChart />}
          </div>
        )}
      {showCharts && widgets.showPlatformRanking && <PlatformRankingTable />}
      {showCharts && widgets.showWeeklyHeatmap && <WeeklyHeatmap />}
      {!Object.values(widgets).some(Boolean) && <p>All widgets are hidden.</p>}
    </div>
  )
}
