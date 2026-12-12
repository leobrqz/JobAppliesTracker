"use client"

import { useRef, useState } from "react"
import { Download, FileText, Loader2, Trash2, Upload } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@workspace/ui/components/button"
import { Input } from "@workspace/ui/components/input"
import { Label } from "@workspace/ui/components/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@workspace/ui/components/select"
import { useApplicationDocuments } from "@/hooks/useApplicationDocuments"
import {
  deleteApplicationDocument,
  getApplicationDocumentDownloadUrl,
  uploadApplicationDocument,
} from "@/services/application-documents.service"
import type { DocumentType } from "@/types"

const DOCUMENT_TYPE_LABELS: Record<DocumentType, string> = {
  resume: "Resume",
  cover_letter: "Cover letter",
  portfolio: "Portfolio",
  other: "Other",
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function ApplicationDocumentsSection({ applicationId }: { applicationId: number }) {
  const { data: documents, isLoading, error, refetch } = useApplicationDocuments(applicationId)
  const fileInput = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [name, setName] = useState("")
  const [documentType, setDocumentType] = useState<DocumentType>("resume")
  const [isUploading, setIsUploading] = useState(false)
  const [deletingId, setDeletingId] = useState<number | null>(null)

  async function handleUpload() {
    if (!file) {
      toast.error("Choose a file first")
      return
    }
    setIsUploading(true)
    const result = await uploadApplicationDocument(applicationId, {
      file,
      name: name.trim() || undefined,
      document_type: documentType,
    })
    setIsUploading(false)
    if (result.error !== null) {
      toast.error(result.error)
      return
    }
    setFile(null)
    setName("")
    if (fileInput.current) fileInput.current.value = ""
    toast.success("Document attached")
    refetch()
  }

  async function handleDelete(documentId: number) {
    setDeletingId(documentId)
    const result = await deleteApplicationDocument(documentId)
    setDeletingId(null)
    if (result.error !== null) {
      toast.error(result.error)
      return
    }
    toast.success("Document removed")
    refetch()
  }

  return (
    <div className="space-y-2">
      <Label>Documents</Label>
      {isLoading ? (
        <p className="text-sm text-muted-foreground">Loading documents…</p>
      ) : error ? (
        <p className="text-sm text-destructive">{error}</p>
      ) : documents.length === 0 ? (
        <p className="text-sm text-muted-foreground">No documents attached yet.</p>
      ) : (
        <ul className="space-y-1">
          {documents.map((document) => (
            <li
              key={document.id}
              className="flex items-center gap-2 rounded-md border px-2 py-1.5 text-sm"
            >
              <FileText className="size-4 shrink-0 text-muted-foreground" />
              <div className="min-w-0 flex-1">
                <p className="truncate font-medium">{document.name}</p>
                <p className="text-xs text-muted-foreground">
                  {DOCUMENT_TYPE_LABELS[document.document_type as DocumentType] ??
                    document.document_type}{" "}
                  · {formatSize(document.size_bytes)}
                </p>
              </div>
              <Button variant="ghost" size="icon" asChild>
                <a
                  href={getApplicationDocumentDownloadUrl(document.id)}
                  target="_blank"
                  rel="noopener noreferrer"
                  aria-label={`Download ${document.name}`}
                >
                  <Download />
                </a>
              </Button>
              <Button
                variant="ghost"
                size="icon"
                onClick={() => handleDelete(document.id)}
                disabled={deletingId === document.id}
                aria-label={`Remove ${document.name}`}
              >
                {deletingId === document.id ? <Loader2 className="animate-spin" /> : <Trash2 />}
              </Button>
            </li>
          ))}
        </ul>
      )}

      <div className="space-y-2 rounded-md border p-2">
        <div className="grid gap-2 sm:grid-cols-2">
          <div className="space-y-1">
            <Label htmlFor={`document-file-${applicationId}`} className="text-xs">
              File
            </Label>
            <Input
              id={`document-file-${applicationId}`}
              ref={fileInput}
              type="file"
              onChange={(event) => setFile(event.target.files?.[0] ?? null)}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor={`document-name-${applicationId}`} className="text-xs">
              Name (optional)
            </Label>
            <Input
              id={`document-name-${applicationId}`}
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="e.g. Resume for Acme"
            />
          </div>
          <div className="space-y-1">
            <Label className="text-xs">Type</Label>
            <Select value={documentType} onValueChange={(value) => setDocumentType(value as DocumentType)}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {(Object.keys(DOCUMENT_TYPE_LABELS) as DocumentType[]).map((type) => (
                  <SelectItem key={type} value={type}>
                    {DOCUMENT_TYPE_LABELS[type]}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </div>
        <Button type="button" size="sm" onClick={handleUpload} disabled={isUploading}>
          {isUploading ? <Loader2 className="animate-spin" data-icon="inline-start" /> : <Upload data-icon="inline-start" />}
          {isUploading ? "Uploading…" : "Attach document"}
        </Button>
        <p className="text-xs text-muted-foreground">Up to 10 MB. Stored locally with a random file name.</p>
      </div>
    </div>
  )
}
