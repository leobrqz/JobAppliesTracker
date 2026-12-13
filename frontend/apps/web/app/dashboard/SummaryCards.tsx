"use client"

import {
  BriefcaseBusiness,
  Send,
  Trophy,
  Clock3,
  ChevronDown,
} from "lucide-react"
import { Skeleton } from "@workspace/ui/components/skeleton"
import type { useDashboardSummary } from "@/hooks/useDashboardSummary"

export function SummaryCards({
  data,
  isLoading,
  error,
}: ReturnType<typeof useDashboardSummary>) {
  if (isLoading)
    return <Skeleton className="h-36" aria-label="Loading summary" />
  if (error || !data)
    return (
      <p role="alert" className="text-destructive">
        Could not load the summary. {error}
      </p>
    )
  const summary = data as typeof data & {
    total_saved?: number
    conversion_rate?: number
    total_no_response?: number
    avg_days_to_response?: number | null
  }
  const stats = [
    [
      "Applications",
      summary.total_applications,
      (summary.total_saved ?? 0) + " saved to apply",
      BriefcaseBusiness,
    ],
    [
      "Response rate",
      summary.response_rate + "%",
      (summary.total_no_response ?? 0) + " awaiting reply",
      Send,
    ],
    [
      "Offers",
      summary.total_offers,
      (summary.conversion_rate ?? 0) + "% conversion",
      Trophy,
    ],
    [
      "Avg. time to first reply",
      summary.avg_days_to_response == null
        ? "—"
        : summary.avg_days_to_response + "d",
      null,
      Clock3,
    ],
  ] as const
  return (
    <div className="summary">
      <div className="metrics">
        {stats.map(([label, value, detail, Icon]) => (
          <div key={label}>
            <span>
              <Icon />
              {label}
            </span>
            <strong>{value}</strong>
            {detail && <small>{detail}</small>}
          </div>
        ))}
      </div>
      {(!!summary.total_applications || !!summary.total_rejections) && (
        <details>
          <summary>
            Stage timing & outcomes <ChevronDown className="size-4" />
          </summary>
          <div className="flex flex-wrap gap-5">
            <p>Rejections · {summary.total_rejections}</p>
            {summary.avg_days_per_stage.map((item) => (
              <p key={item.stage} className="capitalize">
                {item.stage.replaceAll("_", " ")} · {item.avg_days}d avg.
              </p>
            ))}
          </div>
        </details>
      )}
    </div>
  )
}
