"use client"

import { useCallback, useMemo, useState } from "react"
import {
  createColumnHelper,
  flexRender,
  getCoreRowModel,
  getPaginationRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type SortingState,
} from "@tanstack/react-table"
import { Archive, CalendarDays, CheckCircle2, ExternalLink, History, ListTodo, Pencil, RotateCcw, Trash2 } from "lucide-react"
import { toast } from "sonner"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@workspace/ui/components/alert-dialog"
import { Badge } from "@workspace/ui/components/badge"
import { Button } from "@workspace/ui/components/button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@workspace/ui/components/select"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@workspace/ui/components/table"
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from "@workspace/ui/components/tooltip"
import { cn } from "@workspace/ui/lib/utils"
import { AppointmentListDialog } from "@/components/AppointmentListDialog"
import { JobWorkspaceDialog } from "@/components/JobWorkspaceDialog"
import { StageHistoryDialog } from "@/components/StageHistoryDialog"
import { formatCompensation } from "@/lib/compensation-display"
import { todayDateValue } from "@/lib/datetime-local"
import { formatDate } from "@/lib/display"
import { formatResumeColumn } from "@/lib/formatResumeColumn"
import {
  STATUS_LABELS,
  STATUS_OPTIONS,
  WORK_MODE_LABELS,
  WORK_MODE_OPTIONS,
  workModeLabel,
} from "@/lib/application-options"
import { useApplicationsTablePreferences } from "@/hooks/useApplicationsTablePreferences"
import { usePreference } from "@/hooks/usePreference"
import {
  archiveApplication,
  deleteApplication,
  getApplication,
  restoreApplication,
  updateApplication,
} from "@/services/applications.service"
import type {
  ApplicationResponse,
  CompanyResponse,
  ResumeResponse,
} from "@/types"
import { ApplicationDetailDialog } from "./ApplicationDetailDialog"

interface Props {
  data: ApplicationResponse[]
  platforms: Record<number, string>
  resumeMap: Record<number, ResumeResponse>
  companies: CompanyResponse[]
  archived: boolean
  hasActiveFilters?: boolean
  onClearFilters?: () => void
  onEdit: (application: ApplicationResponse) => void
  onRefresh: (updater?: (current: ApplicationResponse[]) => ApplicationResponse[]) => void
}

const columnHelper = createColumnHelper<ApplicationResponse>()

export function ApplicationTable({
  data,
  platforms,
  resumeMap,
  companies,
  archived,
  hasActiveFilters = false,
  onClearFilters,
  onEdit,
  onRefresh,
}: Props) {
  const [locale] = usePreference<string>("display.locale", "en-US")
  const [tablePrefs] = useApplicationsTablePreferences()
  const [sorting, setSorting] = useState<SortingState>([])
  const [historyAppId, setHistoryAppId] = useState<number | null>(null)
  const [appointmentsApp, setAppointmentsApp] = useState<ApplicationResponse | null>(null)
  const [workspaceApp, setWorkspaceApp] = useState<ApplicationResponse | null>(null)
  const [detailApp, setDetailApp] = useState<ApplicationResponse | null>(null)
  const openDetail = useCallback(async (application: ApplicationResponse) => {
    const result = await getApplication(application.id)
    if (result.error) toast.error(result.error)
    setDetailApp(result.data ?? application)
  }, [])
  const [editingCell, setEditingCell] = useState<{ id: number; field: "work_mode" | "status" } | null>(
    null,
  )

  const patchCell = useCallback(
    async (
      application: ApplicationResponse,
      patch: { work_mode?: "remote" | "hybrid" | "onsite" | null; status?: string },
    ) => {
      setEditingCell(null)
      onRefresh((current) =>
        current.map((item) => (item.id === application.id ? { ...item, ...patch } : item)),
      )
      const result = await updateApplication(application.id, patch)
      if (result.error) {
        toast.error(result.error)
        onRefresh()
      } else {
        toast.success("Application updated")
        onRefresh((current) =>
          current.map((item) => (item.id === application.id ? result.data ?? item : item)),
        )
      }
    },
    [onRefresh],
  )

  const handleArchive = useCallback(
    async (id: number) => {
      onRefresh((current) =>
        current.map((app) => (app.id === id ? { ...app, archived_at: new Date().toISOString() } : app)),
      )
      const result = await archiveApplication(id)
      if (result.error) {
        toast.error(result.error)
        onRefresh((current) => current.map((app) => (app.id === id ? { ...app, archived_at: null } : app)))
      } else {
        toast.success("Application archived")
        onRefresh()
      }
    },
    [onRefresh],
  )

  const handleRestore = useCallback(
    async (id: number) => {
      onRefresh((current) =>
        current.map((app) => (app.id === id ? { ...app, archived_at: null } : app)),
      )
      const result = await restoreApplication(id)
      if (result.error) {
        toast.error(result.error)
        onRefresh()
      } else {
        toast.success("Application restored")
        onRefresh()
      }
    },
    [onRefresh],
  )

  const handleDelete = useCallback(
    async (id: number) => {
      onRefresh((current) => current.filter((app) => app.id !== id))
      const result = await deleteApplication(id)
      if (result.error) {
        toast.error(result.error)
        onRefresh()
      } else {
        toast.success("Application deleted")
        onRefresh()
      }
    },
    [onRefresh],
  )

  const handleMarkApplied = useCallback(
    async (application: ApplicationResponse) => {
      const appliedAt = todayDateValue()
      onRefresh((current) =>
        current.map((item) =>
          item.id === application.id ? { ...item, status: "active", applied_at: appliedAt } : item,
        ),
      )
      const result = await updateApplication(application.id, {
        status: "active",
        applied_at: appliedAt as unknown as string,
      })
      if (result.error) {
        toast.error(result.error)
        onRefresh()
      } else {
        toast.success("Marked as applied today")
        onRefresh((current) =>
          current.map((item) => (item.id === application.id ? result.data ?? item : item)),
        )
      }
    },
    [onRefresh],
  )

  const columns = useMemo((): ColumnDef<ApplicationResponse, any>[] => {
    const out: ColumnDef<ApplicationResponse, any>[] = [
      columnHelper.display({
        id: "row_number",
        header: () => <span className="block text-right tabular-nums">#</span>,
        cell: ({ row, table }) => (
          <span className="block text-right text-xs tabular-nums text-muted-foreground">
            {(table.getState().pagination.pageIndex * table.getState().pagination.pageSize +
              row.index +
              1)
              .toString()
              .padStart(2, "0")}
          </span>
        ),
      }),
      columnHelper.accessor("company", {
        header: "Company",
        cell: (info) =>
          info.getValue() ? (
            <span className="block max-w-[14rem] truncate font-medium" title={info.getValue() ?? ""}>
              {info.getValue()}
            </span>
          ) : (
            <span className="text-muted-foreground">—</span>
          ),
      }),
      columnHelper.accessor("job_title", {
        header: "Role",
        cell: ({ row, getValue }) => (
          <Button
            type="button"
            variant="link"
            className="h-auto max-w-[min(100%,16rem)] cursor-pointer justify-start truncate p-0 font-medium"
            onClick={() => void openDetail(row.original)}
          >
            {getValue()}
          </Button>
        ),
      }),
      columnHelper.accessor((row) => workModeLabel(row.work_mode), {
        id: "work_mode",
        header: "Work mode",
        cell: ({ row, getValue }) => {
          const application = row.original
          const editing = editingCell?.id === application.id && editingCell.field === "work_mode"
          if (editing) {
            return (
              <Select
                defaultOpen
                value={application.work_mode ?? "__none__"}
                onValueChange={(value) =>
                  patchCell(application, {
                    work_mode: value === "__none__" ? null : (value as "remote" | "hybrid" | "onsite"),
                  })
                }
                onOpenChange={(open) => {
                  if (!open) setEditingCell(null)
                }}
              >
                <SelectTrigger className="h-7 w-32" aria-label="Work mode">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__none__">Not set</SelectItem>
                  {WORK_MODE_OPTIONS.map((mode) => (
                    <SelectItem key={mode} value={mode}>
                      {WORK_MODE_LABELS[mode]}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )
          }
          return (
            <button
              type="button"
              className="w-full cursor-pointer rounded px-1 py-0.5 text-left text-sm hover:bg-accent"
              onClick={() => setEditingCell({ id: application.id, field: "work_mode" })}
              aria-label={`Edit work mode for ${application.job_title}`}
            >
              {getValue() ?? <span className="text-muted-foreground">—</span>}
            </button>
          )
        },
      }),
      columnHelper.accessor("contract_type", {
        header: "Regime",
        cell: (info) => info.getValue() ?? <span className="text-muted-foreground">—</span>,
      }),
      columnHelper.accessor("platform_id", {
        header: "Platform",
        cell: (info) => platforms[info.getValue()] ?? info.getValue(),
      }),
    ]

    if (tablePrefs.showSeniorityColumn) {
      out.push(
        columnHelper.accessor((row) => row.seniority ?? "", {
          id: "seniority",
          header: "Seniority",
          cell: (info) =>
            info.row.original.seniority ? (
              info.getValue()
            ) : (
              <span className="text-muted-foreground">—</span>
            ),
        }) as ColumnDef<ApplicationResponse, any>,
      )
    }

    if (tablePrefs.showSalaryColumn) {
      out.push(
        columnHelper.accessor(
          (row) => {
            const s = row.salary
            if (s == null || s === "") return null
            const n = Number(s)
            return Number.isNaN(n) ? null : n
          },
          {
            id: "salary",
            header: "Salary",
            cell: ({ row }) => {
              const formatted = formatCompensation({
                salary: row.original.salary,
                salary_currency: row.original.salary_currency,
                pay_period: row.original.pay_period,
                locale,
              })
              if (formatted == null) {
                return <span className="text-muted-foreground">—</span>
              }
              return <span className="max-w-[14rem] truncate" title={formatted}>{formatted}</span>
            },
            sortingFn: (a, b, columnId) => {
              const av = a.getValue(columnId) as number | null
              const bv = b.getValue(columnId) as number | null
              if (av == null && bv == null) return 0
              if (av == null) return 1
              if (bv == null) return -1
              return av === bv ? 0 : av < bv ? -1 : 1
            },
          },
        ) as ColumnDef<ApplicationResponse, any>,
      )
    }

    if (tablePrefs.showResumeColumn) {
      out.push(
        columnHelper.accessor((row) => formatResumeColumn(row.resume_id, resumeMap), {
          id: "resume",
          header: "Resume",
          cell: ({ row }) => {
            const id = row.original.resume_id
            if (id == null) {
              return <span className="text-muted-foreground">—</span>
            }
            return (
              <span className="max-w-[14rem] truncate" title={formatResumeColumn(id, resumeMap)}>
                {formatResumeColumn(id, resumeMap)}
              </span>
            )
          },
          sortingFn: "alphanumeric",
        }) as ColumnDef<ApplicationResponse, any>,
      )
    }

    out.push(
      columnHelper.accessor("current_stage", {
        header: "Stage",
        cell: ({ row, getValue }) => (
          <button
            type="button"
            className="cursor-pointer rounded px-1 py-0.5 text-left hover:bg-accent"
            onClick={() => setHistoryAppId(row.original.id)}
            aria-label={`Change stage for ${row.original.job_title}`}
          >
            <Badge className="stage-tag" data-stage={getValue()} variant="secondary">{getValue()}</Badge>
          </button>
        ),
      }),
      columnHelper.accessor("status", {
        header: "Status",
        cell: ({ row, getValue }) => {
          const application = row.original
          const editing = editingCell?.id === application.id && editingCell.field === "status"
          if (editing) {
            return (
              <Select
                defaultOpen
                value={application.status}
                onValueChange={(value) => patchCell(application, { status: value })}
                onOpenChange={(open) => {
                  if (!open) setEditingCell(null)
                }}
              >
                <SelectTrigger className="h-7 w-36" aria-label="Status">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {STATUS_OPTIONS.map((status) => (
                    <SelectItem key={status} value={status}>
                      {STATUS_LABELS[status]}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )
          }
          return (
            <button
              type="button"
              className="cursor-pointer rounded px-1 py-0.5 text-left hover:bg-accent"
              onClick={() => setEditingCell({ id: application.id, field: "status" })}
              aria-label={`Edit status for ${application.job_title}`}
            >
              <Badge variant={getValue() === "saved" ? "secondary" : "outline"}>
                {STATUS_LABELS[getValue()] ?? getValue()}
              </Badge>
            </button>
          )
        },
      }),
      columnHelper.accessor("applied_at", {
        header: "Applied",
        cell: (info) => (
          <span className="tabular-nums">{formatDate(info.getValue(), locale)}</span>
        ),
      }),
    )

    if (tablePrefs.showCreatedAtColumn) {
      out.push(
        columnHelper.accessor("created_at", {
          id: "created_at",
          header: "Created",
          cell: (info) => formatDate(info.getValue(), locale),
        }) as ColumnDef<ApplicationResponse>,
      )
    }

    const actions = columnHelper.display({
      id: "actions",
      header: () => <span className="block text-right">Actions</span>,
      cell: ({ row }) => {
        const app = row.original
        return (
          <div className="row-actions flex items-center justify-end gap-1">
            {!archived && (
              <>
                {app.status === "saved" && (
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <Button
                        variant="ghost"
                        size="sm"
                        className="text-primary hover:text-primary"
                        onClick={() => handleMarkApplied(app)}
                        aria-label={`Mark ${app.job_title} as applied`}
                      >
                        <CheckCircle2 data-icon="inline-start" />
                      </Button>
                    </TooltipTrigger>
                    <TooltipContent>Mark as applied today</TooltipContent>
                  </Tooltip>
                )}
                <Tooltip>
                  <TooltipTrigger asChild>
                    <Button
                      variant="ghost"
                      size="sm"
                      aria-label={`Actions and contacts for ${app.job_title}`}
                      onClick={() => setWorkspaceApp(app)}
                    >
                      <ListTodo data-icon="inline-start" />
                    </Button>
                  </TooltipTrigger>
                  <TooltipContent>Actions &amp; contacts</TooltipContent>
                </Tooltip>
                <Tooltip>
                  <TooltipTrigger asChild>
                    <Button
                      variant="ghost"
                      size="sm"
                      aria-label={`Appointments for ${app.job_title}`}
                      onClick={() => setAppointmentsApp(app)}
                    >
                      <CalendarDays data-icon="inline-start" />
                    </Button>
                  </TooltipTrigger>
                  <TooltipContent>Appointments</TooltipContent>
                </Tooltip>
                <Tooltip>
                  <TooltipTrigger asChild>
                    <Button
                      variant="ghost"
                      size="sm"
                      aria-label={`Stage history for ${app.job_title}`}
                      onClick={() => setHistoryAppId(app.id)}
                    >
                      <History data-icon="inline-start" />
                    </Button>
                  </TooltipTrigger>
                  <TooltipContent>History</TooltipContent>
                </Tooltip>
                <Tooltip>
                  <TooltipTrigger asChild>
                    <Button
                      variant="ghost"
                      size="sm"
                      aria-label={`Edit ${app.job_title}`}
                      onClick={() => onEdit(app)}
                    >
                      <Pencil data-icon="inline-start" />
                    </Button>
                  </TooltipTrigger>
                  <TooltipContent>Edit</TooltipContent>
                </Tooltip>
                {app.application_url && (
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <Button variant="ghost" size="sm" asChild>
                        <a
                          href={app.application_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          aria-label={`Open posting for ${app.job_title}`}
                        >
                          <ExternalLink data-icon="inline-start" />
                        </a>
                      </Button>
                    </TooltipTrigger>
                    <TooltipContent>Open link</TooltipContent>
                  </Tooltip>
                )}
                <AlertDialog>
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <AlertDialogTrigger asChild>
                        <Button variant="ghost" size="sm" aria-label={`Archive ${app.job_title}`}>
                          <Archive data-icon="inline-start" />
                        </Button>
                      </AlertDialogTrigger>
                    </TooltipTrigger>
                    <TooltipContent>Archive</TooltipContent>
                  </Tooltip>
                  <AlertDialogContent>
                    <AlertDialogHeader>
                      <AlertDialogTitle>Archive application?</AlertDialogTitle>
                      <AlertDialogDescription>
                        The application will be moved to the archived view.
                      </AlertDialogDescription>
                    </AlertDialogHeader>
                    <AlertDialogFooter>
                      <AlertDialogCancel>Cancel</AlertDialogCancel>
                      <AlertDialogAction onClick={() => handleArchive(app.id)}>Archive</AlertDialogAction>
                    </AlertDialogFooter>
                  </AlertDialogContent>
                </AlertDialog>
              </>
            )}
            {archived && (
              <AlertDialog>
                <Tooltip>
                  <TooltipTrigger asChild>
                    <AlertDialogTrigger asChild>
                      <Button variant="ghost" size="sm" aria-label={`Restore ${app.job_title}`}>
                        <RotateCcw data-icon="inline-start" />
                      </Button>
                    </AlertDialogTrigger>
                  </TooltipTrigger>
                  <TooltipContent>Restore</TooltipContent>
                </Tooltip>
                <AlertDialogContent>
                  <AlertDialogHeader>
                    <AlertDialogTitle>Restore application?</AlertDialogTitle>
                    <AlertDialogDescription>
                      The application will be moved back to active.
                    </AlertDialogDescription>
                  </AlertDialogHeader>
                  <AlertDialogFooter>
                    <AlertDialogCancel>Cancel</AlertDialogCancel>
                    <AlertDialogAction onClick={() => handleRestore(app.id)}>Restore</AlertDialogAction>
                  </AlertDialogFooter>
                </AlertDialogContent>
              </AlertDialog>
            )}
            <AlertDialog>
              <Tooltip>
                <TooltipTrigger asChild>
                  <AlertDialogTrigger asChild>
                    <Button
                      variant="ghost"
                      size="sm"
                      className="text-destructive hover:text-destructive"
                      aria-label={`Delete ${app.job_title}`}
                    >
                      <Trash2 data-icon="inline-start" />
                    </Button>
                  </AlertDialogTrigger>
                </TooltipTrigger>
                <TooltipContent>Delete</TooltipContent>
              </Tooltip>
              <AlertDialogContent>
                <AlertDialogHeader>
                  <AlertDialogTitle>Delete application?</AlertDialogTitle>
                  <AlertDialogDescription>
                    This action cannot be undone. The application and its history will be permanently deleted.
                  </AlertDialogDescription>
                </AlertDialogHeader>
                <AlertDialogFooter>
                  <AlertDialogCancel>Cancel</AlertDialogCancel>
                  <AlertDialogAction
                    onClick={() => handleDelete(app.id)}
                    className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
                  >
                    Delete
                  </AlertDialogAction>
                </AlertDialogFooter>
              </AlertDialogContent>
            </AlertDialog>
          </div>
        )
      },
    }) as ColumnDef<ApplicationResponse, any>

    out.push(actions)
    return out
  }, [
    tablePrefs,
    platforms,
    resumeMap,
    locale,
    archived,
    onEdit,
    handleArchive,
    handleRestore,
    handleDelete,
    handleMarkApplied,
    editingCell,
    patchCell,
  ])

  const table = useReactTable({
    data,
    columns,
    state: { sorting },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
    initialState: { pagination: { pageSize: 20 } },
  })

  return (
    <TooltipProvider>
      <select aria-label="Sort applications" className="rounded-md border bg-card p-2 text-sm md:hidden" value={sorting[0]?sorting[0].id+":"+sorting[0].desc:""} onChange={e=>{const [id,desc]=e.target.value.split(":");setSorting(id?[{id,desc:desc==="true"}]:[])}}>
        <option value="">Default order</option>
        {table.getAllLeafColumns().filter(column=>column.getCanSort()).flatMap(column=>[false,true].map(desc=><option key={column.id+desc} value={column.id+":"+desc}>{String(column.columnDef.header)} {desc?"↓":"↑"}</option>))}
      </select>
      <div
        className={cn(
          "application-table max-h-[max(19rem,calc(100dvh-19rem))] overflow-auto rounded-md border bg-card",
          tablePrefs.compactDensity
            ? "compact [&_[data-slot=table-head]]:h-8 [&_[data-slot=table-head]]:px-1.5 [&_[data-slot=table-head]]:text-xs [&_[data-slot=table-cell]]:p-1.5 [&_[data-slot=table-cell]]:text-xs"
            : "[&_[data-slot=table-head]]:h-9 [&_[data-slot=table-head]]:px-2 [&_[data-slot=table-head]]:text-xs [&_[data-slot=table-head]]:uppercase [&_[data-slot=table-head]]:tracking-wide [&_[data-slot=table-head]]:text-muted-foreground [&_[data-slot=table-cell]]:px-2 [&_[data-slot=table-cell]]:py-1.5",
        )}
      >
        <Table>
          <TableHeader className="sticky top-0 z-10 bg-muted/80 backdrop-blur">
            {table.getHeaderGroups().map((headerGroup) => (
              <TableRow key={headerGroup.id}>
                {headerGroup.headers.map((header) => (
                  <TableHead
                    key={header.id}
                    className={header.column.getCanSort() ? "cursor-pointer select-none" : ""}
                    aria-sort={header.column.getIsSorted()==="asc"?"ascending":header.column.getIsSorted()==="desc"?"descending":undefined}
                  >
                    {header.column.getCanSort()?<button type="button" className="uppercase tracking-wide" onClick={header.column.getToggleSortingHandler()}>{flexRender(header.column.columnDef.header,header.getContext())}</button>:flexRender(header.column.columnDef.header,header.getContext())}
                    {header.column.getIsSorted() === "asc" ? " ↑" : header.column.getIsSorted() === "desc" ? " ↓" : ""}
                  </TableHead>
                ))}
              </TableRow>
            ))}
          </TableHeader>
          <TableBody>
            {table.getRowModel().rows.length === 0 ? (
              <TableRow>
                <TableCell colSpan={columns.length} className="whitespace-normal py-8 text-center text-muted-foreground">
                  {hasActiveFilters ? (
                    <span className="inline-flex flex-wrap items-center justify-center gap-2">
                      No applications match these filters.
                      {onClearFilters && (
                        <Button variant="link" size="sm" className="h-auto p-0" onClick={onClearFilters}>
                          Clear filters
                        </Button>
                      )}
                    </span>
                  ) : archived ? (
                    "No archived applications."
                  ) : (
                    "No applications."
                  )}
                </TableCell>
              </TableRow>
            ) : (
              table.getRowModel().rows.map((row) => (
                <TableRow
                  key={row.id}
                  className={cn(
                    "group hover:bg-muted/40",
                    row.original.archived_at && "text-muted-foreground",
                  )}
                >
                  {row.getVisibleCells().map((cell) => (
                    <TableCell key={cell.id} data-column={cell.column.id} data-label={typeof cell.column.columnDef.header==="string"?cell.column.columnDef.header:undefined}>
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </TableCell>
                  ))}
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      </div>

      {table.getPageCount() > 1 && (
        <div className="flex items-center justify-end gap-2 pt-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => table.previousPage()}
            disabled={!table.getCanPreviousPage()}
          >
            Previous
          </Button>
          <span className="text-sm text-muted-foreground">
            Page {table.getState().pagination.pageIndex + 1} of {table.getPageCount()}
          </span>
          <Button
            variant="outline"
            size="sm"
            onClick={() => table.nextPage()}
            disabled={!table.getCanNextPage()}
          >
            Next
          </Button>
        </div>
      )}

      {detailApp !== null && (
        <ApplicationDetailDialog
          application={detailApp}
          open
          onOpenChange={(open) => {
            if (!open) setDetailApp(null)
          }}
          platforms={platforms}
          resumeMap={resumeMap}
          companies={companies}
          archived={archived}
          locale={locale}
          onEdit={onEdit}
          onOpenHistory={(id) => setHistoryAppId(id)}
          onOpenAppointments={(app) => setAppointmentsApp(app)}
          onOpenWorkspace={(app) => setWorkspaceApp(app)}
        />
      )}

      {workspaceApp !== null && (
        <JobWorkspaceDialog
          applicationId={workspaceApp.id}
          applicationLabel={
            workspaceApp.company
              ? `${workspaceApp.job_title} — ${workspaceApp.company}`
              : workspaceApp.job_title
          }
          open={workspaceApp !== null}
          onOpenChange={(open) => {
            if (!open) setWorkspaceApp(null)
          }}
        />
      )}

      {historyAppId !== null && (
        <StageHistoryDialog
          applicationId={historyAppId}
          open={historyAppId !== null}
          onOpenChange={(open) => {
            if (!open) setHistoryAppId(null)
          }}
          onStageChanged={onRefresh}
        />
      )}

      {appointmentsApp !== null && (
        <AppointmentListDialog
          applicationId={appointmentsApp.id}
          applicationLabel={
            appointmentsApp.company
              ? `${appointmentsApp.job_title} — ${appointmentsApp.company}`
              : appointmentsApp.job_title
          }
          open={appointmentsApp !== null}
          onOpenChange={(open) => {
            if (!open) setAppointmentsApp(null)
          }}
          onRefresh={onRefresh}
        />
      )}
    </TooltipProvider>
  )
}
