"use client"
import { Plus, Search } from "lucide-react"
import { PageHeader } from "../PageHeader"
import { Input } from "@workspace/ui/components/input"

import { useState } from "react"
import { Button } from "@workspace/ui/components/button"
import { Skeleton } from "@workspace/ui/components/skeleton"
import { usePlatforms } from "@/hooks/usePlatforms"
import type { JobPlatformResponse } from "@/types"
import { PlatformForm } from "./PlatformForm"
import { PlatformTable } from "./PlatformTable"

export default function PlatformsPage() {
  const { data, isLoading, error, refetch } = usePlatforms()
  const [query, setQuery] = useState("")
  const [formOpen, setFormOpen] = useState(false)
  const [selected, setSelected] = useState<JobPlatformResponse | null>(null)

  function openCreate() {
    setSelected(null)
    setFormOpen(true)
  }

  function openEdit(platform: JobPlatformResponse) {
    setSelected(platform)
    setFormOpen(true)
  }

  return (
    <div className="space-y-4">
      <PageHeader title="Platforms">
        <Button onClick={openCreate}>
          <Plus />
          New Platform
        </Button>
      </PageHeader>

      <div className="directory-search">
        <Search />
        <Input
          type="search"
          aria-label="Filter platforms"
          placeholder="Find platforms by name…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>
      {isLoading ? (
        <div className="space-y-2">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-12 w-full" />
          ))}
        </div>
      ) : error ? (
        <p className="text-sm text-destructive">
          Failed to load platforms: {error}
        </p>
      ) : (
        <PlatformTable
          query={query}
          data={data.filter((item) =>
            item.name.toLowerCase().includes(query.trim().toLowerCase())
          )}
          onEdit={openEdit}
          onRefresh={refetch}
        />
      )}

      <PlatformForm
        selectedPlatform={selected}
        open={formOpen}
        onOpenChange={setFormOpen}
        onSuccess={refetch}
      />
    </div>
  )
}
