"use client"
import { Plus, Search } from "lucide-react"
import { PageHeader } from "../PageHeader"
import { Input } from "@workspace/ui/components/input"

import { useState } from "react"
import { Button } from "@workspace/ui/components/button"
import { Skeleton } from "@workspace/ui/components/skeleton"
import { useCompanies } from "@/hooks/useCompanies"
import type { CompanyResponse } from "@/types"
import { CompanyForm } from "./CompanyForm"
import { CompanyTable } from "./CompanyTable"

export default function CompaniesPage() {
  const { data, isLoading, error, refetch } = useCompanies()
  const [query, setQuery] = useState("")
  const [formOpen, setFormOpen] = useState(false)
  const [selected, setSelected] = useState<CompanyResponse | null>(null)

  function openCreate() {
    setSelected(null)
    setFormOpen(true)
  }

  function openEdit(company: CompanyResponse) {
    setSelected(company)
    setFormOpen(true)
  }

  return (
    <div className="flex flex-col gap-4">
      <PageHeader title="Companies">
        <Button onClick={openCreate}>
          <Plus />
          New Company
        </Button>
      </PageHeader>

      <div className="directory-search">
        <Search />
        <Input
          type="search"
          aria-label="Filter companies"
          placeholder="Find companies by name…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>
      {isLoading ? (
        <div className="flex flex-col gap-2">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-12 w-full" />
          ))}
        </div>
      ) : error ? (
        <p className="text-sm text-destructive">
          Failed to load companies: {error}
        </p>
      ) : (
        <CompanyTable
          query={query}
          data={data.filter((item) =>
            item.name.toLowerCase().includes(query.trim().toLowerCase())
          )}
          onEdit={openEdit}
          onRefresh={refetch}
        />
      )}

      <CompanyForm
        selectedCompany={selected}
        open={formOpen}
        onOpenChange={setFormOpen}
        onSuccess={refetch}
      />
    </div>
  )
}
