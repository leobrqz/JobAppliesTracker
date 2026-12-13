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
import { Badge } from "@workspace/ui/components/badge"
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
import { deleteJobPlatform } from "@/services/platforms.service"
import type { JobPlatformResponse } from "@/types"

interface Props {
  query?: string
  data: JobPlatformResponse[]
  onEdit: (platform: JobPlatformResponse) => void
  onRefresh: () => void
}

export function PlatformTable({ query, data, onEdit, onRefresh }: Props) {
  async function handleDelete(id: number) {
    const result = await deleteJobPlatform(id)
    if (result.error) {
      toast.error(result.error)
    } else {
      toast.success("Platform deleted")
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
              <TableHead>Base URL</TableHead>
              <TableHead>Applications URL</TableHead>
              <TableHead>Manual Resume</TableHead>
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
                    ? "No matching platforms."
                    : "No platforms yet."}
                </TableCell>
              </TableRow>
            ) : (
              data.map((platform) => (
                <TableRow key={platform.id}>
                  <TableCell className="font-medium">
                    <div className="flex items-center gap-3">
                      {platform.icon ? (
                        platform.icon.startsWith("http") ? (
                          <img
                            src={platform.icon}
                            alt={platform.name}
                            className="h-5 w-5 object-contain"
                          />
                        ) : (
                          <span className="text-sm">{platform.icon}</span>
                        )
                      ) : (
                        <span
                          className="monogram"
                          aria-hidden
                          data-tone={platform.id % 4}
                        >
                          {platform.name[0]}
                        </span>
                      )}
                      {platform.name}
                    </div>
                  </TableCell>
                  <TableCell>
                    {platform.base_url ? (
                      <a
                        href={platform.base_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="block max-w-40 truncate text-sm text-primary hover:underline"
                      >
                        {platform.base_url
                          .replace(/^https?:\/\//, "")
                          .replace(/\/$/, "")}
                      </a>
                    ) : (
                      <span className="text-muted-foreground">—</span>
                    )}
                  </TableCell>
                  <TableCell>
                    {platform.applications_url ? (
                      <a
                        href={platform.applications_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="block max-w-40 truncate text-sm text-primary hover:underline"
                      >
                        My applications ↗
                      </a>
                    ) : (
                      <span className="text-muted-foreground">—</span>
                    )}
                  </TableCell>
                  <TableCell>
                    {platform.manual_resume ? (
                      <Badge variant="secondary">Required</Badge>
                    ) : (
                      <Badge
                        variant="outline"
                        className="text-muted-foreground"
                      >
                        Auto filled
                      </Badge>
                    )}
                  </TableCell>
                  <TableCell className="text-right">
                    <div className="flex items-center justify-end gap-1">
                      {platform.base_url && (
                        <Tooltip>
                          <TooltipTrigger asChild>
                            <Button variant="ghost" size="sm" asChild>
                              <a
                                href={platform.base_url}
                                target="_blank"
                                rel="noopener noreferrer"
                                aria-label={
                                  "Open " + platform.name + " website"
                                }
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
                            aria-label={"Edit " + platform.name}
                            onClick={() => onEdit(platform)}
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
                                aria-label={"Delete " + platform.name}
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
                            <AlertDialogTitle>
                              Delete platform?
                            </AlertDialogTitle>
                            <AlertDialogDescription>
                              This will permanently delete &quot;{platform.name}
                              &quot;. Platforms with existing applications
                              cannot be deleted.
                            </AlertDialogDescription>
                          </AlertDialogHeader>
                          <AlertDialogFooter>
                            <AlertDialogCancel>Cancel</AlertDialogCancel>
                            <AlertDialogAction
                              onClick={() => handleDelete(platform.id)}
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
