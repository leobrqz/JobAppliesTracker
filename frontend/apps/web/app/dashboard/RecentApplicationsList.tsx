"use client"

import { STATUS_LABELS } from "@/lib/application-options"
import Link from "next/link"
import { Badge } from "@workspace/ui/components/badge"
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@workspace/ui/components/card"
import { Skeleton } from "@workspace/ui/components/skeleton"
import { BriefcaseBusiness } from "lucide-react"
import { formatDate } from "@/lib/display"
import { usePreference } from "@/hooks/usePreference"
import { useRecentApplications } from "@/hooks/useRecentApplications"
import type { RecentApplicationItem } from "@/types"

export function RecentApplicationsList() {
  const [locale] = usePreference<string>("display.locale", "en-US")
  const { data, isLoading, error } = useRecentApplications()

  if (isLoading) {
    return (
      <Card>
        <CardHeader>
          <Skeleton className="h-5 w-48" />
        </CardHeader>
        <CardContent className="space-y-3">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-10 w-full" />
          ))}
        </CardContent>
      </Card>
    )
  }

  if (error) {
    return (
      <Card>
        <CardContent className="pt-6">
          <p className="text-sm text-destructive">
            Failed to load recent applications: {error}
          </p>
        </CardContent>
      </Card>
    )
  }

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between">
        <CardTitle>
          <BriefcaseBusiness /> Recent applications
        </CardTitle>
        <Link
          className="text-xs font-medium text-primary hover:underline"
          href="/applications"
        >
          View all →
        </Link>
      </CardHeader>
      <CardContent>
        {data.length === 0 ? (
          <div className="start-panel">
            <strong>No applications yet</strong>
          </div>
        ) : (
          <ul className="space-y-3">
            {data.map((item: RecentApplicationItem) => (
              <li
                key={item.id}
                className="flex flex-wrap items-center justify-between gap-2 border-b pb-3 last:border-none last:pb-0"
              >
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium">
                    {item.job_title}
                  </p>
                  {item.company && (
                    <p className="truncate text-xs text-muted-foreground">
                      {item.company}
                    </p>
                  )}
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  <Badge
                    variant="outline"
                    className="stage-tag text-xs"
                    data-stage={item.status}
                  >
                    {STATUS_LABELS[item.status] ?? item.status}
                  </Badge>
                  <span className="text-xs text-muted-foreground">
                    {formatDate(item.applied_at, locale)}
                  </span>
                </div>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}
