"use client"

import { usePreference } from "@/hooks/usePreference"

export type DashboardWidgets = {
  showSummary: boolean
  showCalendarStrip: boolean
  showStatusDistribution: boolean
  showTimeline: boolean
  showRecentApplications: boolean
  showPlatformRanking: boolean
  showWeeklyHeatmap: boolean
}

export const defaultDashboardWidgets: DashboardWidgets = {
  showSummary: true,
  showCalendarStrip: true,
  showStatusDistribution: true,
  showTimeline: true,
  showRecentApplications: true,
  showPlatformRanking: true,
  showWeeklyHeatmap: true,
}

export function useDashboardWidgets() {
  const [stored, setStored] = usePreference<Partial<DashboardWidgets>>("dashboard.widgets", {})
  const widgets = { ...defaultDashboardWidgets, ...stored }
  return [widgets, setStored] as const
}

