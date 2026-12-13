"use client"

import { ExternalLink, Pencil, Trash2 } from "lucide-react"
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
import { Button } from "@workspace/ui/components/button"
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
import { formatDate } from "@/lib/display"
import { usePreference } from "@/hooks/usePreference"
import { deleteCompany } from "@/services/companies.service"
import type { CompanyResponse } from "@/types"

interface Props {
  query?: string
  data: CompanyResponse[]
  onEdit: (company: CompanyResponse) => void
  onRefresh: () => void
}

export function CompanyTable({ query, data, onEdit, onRefresh }: Props) {
  const [locale] = usePreference<string>("display.locale", "en-US")
  async function handleDelete(id: number) {
    const result = await deleteCompany(id)
    if (result.error) {
      toast.error(result.error)
    } else {
      toast.success("Company deleted")
      onRefresh()
    }
  }

  return (
    <TooltipProvider>
      <div className="directory-table rounded-lg border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Name</TableHead>
              <TableHead>Website</TableHead>
              <TableHead>Notes</TableHead>
              <TableHead>Added</TableHead>
              <TableHead className="text-right">Actions</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.length === 0 ? (
              <TableRow>
                <TableCell
                  colSpan={5}
                  className="py-8 text-center whitespace-normal text-muted-foreground"
                >
                  {query?.trim()
                    ? "No matching companies."
                    : "No companies yet."}
                </TableCell>
              </TableRow>
            ) : (
              data.map((company) => (
                <TableRow key={company.id}>
                  <TableCell className="font-medium">
                    <div className="flex items-center gap-3">
                      <span
                        className="monogram"
                        aria-hidden
                        data-tone={company.id % 4}
                      >
                        {company.name[0]}
                      </span>
                      {company.name}
                    </div>
                  </TableCell>
                  <TableCell>
                    {company.website ? (
                      <a
                        href={company.website}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="block max-w-40 truncate text-sm text-primary hover:underline"
                      >
                        {company.website}
                      </a>
                    ) : (
                      <span className="text-muted-foreground">—</span>
                    )}
                  </TableCell>
                  <TableCell>
                    {company.notes ? (
                      <span className="block max-w-48 truncate text-sm">
                        {company.notes}
                      </span>
                    ) : (
                      <span className="text-muted-foreground">—</span>
                    )}
                  </TableCell>
                  <TableCell className="text-sm text-muted-foreground">
                    {formatDate(company.created_at, locale)}
                  </TableCell>
                  <TableCell className="text-right">
                    <div className="flex items-center justify-end gap-1">
                      {company.website && (
                        <Tooltip>
                          <TooltipTrigger asChild>
                            <Button variant="ghost" size="sm" asChild>
                              <a
                                href={company.website}
                                target="_blank"
                                rel="noopener noreferrer"
                                aria-label={"Open " + company.name + " website"}
                              >
                                <ExternalLink data-icon="inline-start" />
                              </a>
                            </Button>
                          </TooltipTrigger>
                          <TooltipContent>Open website</TooltipContent>
                        </Tooltip>
                      )}
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <Button
                            variant="ghost"
                            size="sm"
                            aria-label={"Edit " + company.name}
                            onClick={() => onEdit(company)}
                          >
                            <Pencil data-icon="inline-start" />
                          </Button>
                        </TooltipTrigger>
                        <TooltipContent>Edit</TooltipContent>
                      </Tooltip>
                      <AlertDialog>
                        <Tooltip>
                          <TooltipTrigger asChild>
                            <AlertDialogTrigger asChild>
                              <Button
                                variant="ghost"
                                size="sm"
                                aria-label={"Delete " + company.name}
                                className="text-destructive hover:text-destructive"
                              >
                                <Trash2 data-icon="inline-start" />
                              </Button>
                            </AlertDialogTrigger>
                          </TooltipTrigger>
                          <TooltipContent>Delete</TooltipContent>
                        </Tooltip>
                        <AlertDialogContent>
                          <AlertDialogHeader>
                            <AlertDialogTitle>Delete company?</AlertDialogTitle>
                            <AlertDialogDescription>
                              &quot;{company.name}&quot; will be permanently
                              deleted. Applications linked to this company will
                              keep their company name as free text.
                            </AlertDialogDescription>
                          </AlertDialogHeader>
                          <AlertDialogFooter>
                            <AlertDialogCancel>Cancel</AlertDialogCancel>
                            <AlertDialogAction
                              onClick={() => handleDelete(company.id)}
                              className="text-destructive-foreground bg-destructive hover:bg-destructive/90"
                            >
                              Delete
                            </AlertDialogAction>
                          </AlertDialogFooter>
                        </AlertDialogContent>
                      </AlertDialog>
                    </div>
                  </TableCell>
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      </div>
    </TooltipProvider>
  )
}
