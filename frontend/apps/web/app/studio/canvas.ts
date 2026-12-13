import { diffArrays } from "diff"
import type { Inputs } from "@/services/studio.service"

export type Section = {
  id: string
  title: string
  text: string
  origins: number[]
}

export type DocumentBody = { sections: Section[]; sources: string[] }

export type Snapshot = DocumentBody & {
  document_id: string
  template: "modern" | "classic"
  name: string
  original: Inputs
  letter: string
  job_id: number | null
}

export type Version = Pick<Snapshot, "document_id" | "name"> & {
  id: number
  created_at: string
}

export function plain(doc: DocumentBody) {
  return doc.sections.map((section) => section.text).join("\n")
}

const heading = /^(?:(?:professional|work|relevant|selected|career|academic|core|technical) )?(?:summary|profile|experience|employment(?: history)?|work history|history|skills|expertise|projects|education|certifications?|courses|languages|highlights|achievements|objective|contact|volunteering|volunteer experience|additional information|resumo|perfil|experiências?|histórico profissional|competências|habilidades|conhecimentos|tecnologias|projetos|formação|educação|certificações|cursos|idiomas|destaques|objetivo|contato|voluntariado|informações adicionais)(?: profissional| acadêmica| técnicas)?$/iu

export function isHeading(value: string) {
  return heading.test(value.trim().replace(/^[#*]+\s*|[:*]+$/g, ""))
}

function headingKey(value: string) {
  const title = value.trim().toLocaleLowerCase()
  if (/^(?:professional )?(?:summary|profile|resumo|perfil|objective|objetivo)/i.test(title)) return "summary"
  if (/^(?:(?:professional|work|relevant) )?(?:experience|employment|history|experiência|experiências)/i.test(title)) return "experience"
  if (/^(?:(?:technical|core) )?(?:skills|expertise|competências|habilidades|conhecimentos|tecnologias)/i.test(title)) return "skills"
  if (/^(?:selected )?(?:projects|projetos|highlights|achievements|destaques)/i.test(title)) return "projects"
  if (/^(?:education|academic|formação|educação)/i.test(title)) return "education"
  if (/^(?:certifications?|certificados?|cursos|courses)/i.test(title)) return "certifications"
  if (/^(?:languages|idiomas)/i.test(title)) return "languages"
  if (/^(?:contact|contato)/i.test(title)) return "contact"
  if (/^(?:volunteer|volunteering|voluntariado)/i.test(title)) return "volunteering"
  if (/^(?:additional information|informações adicionais)/i.test(title)) return "additional"
  return title
}

function lineOrigins(previous: Section, rows: string[], sourceIndex: number) {
  const origins = rows.map(() => sourceIndex)
  const changes = diffArrays(previous.text.split("\n"), rows, { maxEditLength: 2000 })
  if (!changes) return origins
  let before = 0
  let after = 0
  for (const part of changes) {
    if (!part.added && !part.removed) {
      for (let index = 0; index < part.count; index++) {
        origins[after + index] = previous.origins[before + index] ?? sourceIndex
      }
    }
    if (!part.added) before += part.count
    if (!part.removed) after += part.count
  }
  return origins
}

function overlap(a: string, b: string) {
  const words = (value: string) => new Set(value.toLocaleLowerCase().match(/[\p{L}\p{N}]{3,}/gu) ?? [])
  const left = words(a)
  const right = words(b)
  if (!left.size || !right.size) return 0
  let shared = 0
  for (const word of left) if (right.has(word)) shared++
  return shared / (left.size + right.size - shared)
}

// Preserve the whole text and line-level provenance while retaining IDs when sections move or change headings.
export function structure(value: string, source: string, previous?: DocumentBody): DocumentBody {
  const lines = value.replace(/\r\n?/g, "\n").split("\n")
  const starts: { title: string; line: number }[] = []
  lines.forEach((line, index) => {
    const title = line.trim().replace(/^[#*]+\s*|[:*]+$/g, "")
    if (isHeading(title)) starts.push({ title, line: index })
  })
  if (!starts.length || (starts[0]?.line ?? 0) > 0) starts.unshift({ title: "Introduction", line: 0 })

  const prior = previous?.sections ?? []
  const sources = [...(previous?.sources ?? [])]
  if (!sources.includes(source)) sources.push(source)
  const sourceIndex = sources.indexOf(source)
  const used = new Set<string>()
  const sections = starts.map(({ title, line }, index) => {
    const rows = lines.slice(line, starts[index + 1]?.line)
    const exact = prior.find((section) => section.title.toLocaleLowerCase() === title.toLocaleLowerCase() && !used.has(section.id))
    const sameKind = exact ?? prior.find((section) => headingKey(section.title) === headingKey(title) && !used.has(section.id))
    const candidate = sameKind ?? prior
      .map((section) => ({ section, score: overlap(section.text, rows.join("\n")) }))
      .filter(({ section, score }) => !used.has(section.id) && score >= 0.14)
      .sort((a, b) => b.score - a.score)[0]?.section
    const id = candidate?.id ?? crypto.randomUUID()
    if (candidate) used.add(id)
    return {
      id,
      title,
      text: rows.join("\n"),
      origins: candidate ? lineOrigins(candidate, rows, sourceIndex) : rows.map(() => sourceIndex),
    }
  })
  return { sections, sources }
}

export type Range = { start: number; end: number }

export function selectSection(doc: DocumentBody, id: string): Range | undefined {
  let start = 0
  for (const section of doc.sections) {
    if (section.id === id) return { start, end: start + section.text.trimEnd().length }
    start += section.text.length + 1
  }
}

export type Edit = { before: string[]; after: string[]; unchanged?: boolean }

export function differences(current: string, proposed: string) {
  const before = current.split("\n")
  const after = proposed.split("\n")
  const parts = diffArrays(before, after, { maxEditLength: 1000 })
  if (!parts) return [{ before, after }] as Edit[]
  const edits: Edit[] = []
  for (const part of parts) {
    if (!part.added && !part.removed) {
      edits.push({ before: part.value, after: part.value, unchanged: true })
      continue
    }
    const last = edits.at(-1)
    if (part.added && last && !last.unchanged && !last.after.length) {
      edits.pop()
      const size = Math.max(last.before.length, part.count)
      for (let index = 0; index < size; index++) {
        edits.push({ before: last.before.slice(index, index + 1), after: part.value.slice(index, index + 1) })
      }
    } else {
      edits.push({ before: part.removed ? part.value : [], after: part.added ? part.value : [] })
    }
  }
  return edits
}

export function resolve(edits: Edit[], decisions: Record<number, boolean>) {
  return edits.flatMap((item, index) => decisions[index] === false ? item.before : item.after).join("\n")
}

export function withSource<T extends DocumentBody>(doc: T, label: string) {
  const index = doc.sources.indexOf(label)
  if (index >= 0) return { doc, index }
  return { doc: { ...doc, sources: [...doc.sources, label] }, index: doc.sources.length }
}

// Keep unchanged lines linked to their original source; attribute new lines to the latest edit.
export function editSection(section: Section, text: string, sourceIndex: number): Section {
  const before = section.text.split("\n")
  const after = text.split("\n")
  const changes = diffArrays(before, after, { maxEditLength: 2000 })
  if (!changes) return { ...section, text, origins: after.map(() => sourceIndex) }
  const origins: number[] = []
  let index = 0
  for (const part of changes) {
    if (!part.added && !part.removed) {
      for (let offset = 0; offset < part.count; offset++) origins.push(section.origins[index + offset] ?? sourceIndex)
      index += part.count
    } else if (part.added) {
      for (let offset = 0; offset < part.count; offset++) origins.push(sourceIndex)
    } else {
      index += part.count
    }
  }
  return { ...section, text, origins }
}

export function sectionSources(section: Section, sources: string[]) {
  const labels: string[] = []
  for (const origin of section.origins) {
    const label = sources[origin]
    if (label && !labels.includes(label)) labels.push(label)
  }
  return labels
}

export function rewriteDocument(doc: Snapshot, text: string, source: string): Snapshot {
  const body = structure(text, source, doc)
  return { ...doc, sections: body.sections, sources: body.sources }
}

export function addToSection(doc: Snapshot, title: string, bullet: string, source: string): Snapshot {
  const { doc: sourced, index } = withSource(doc, source)
  const line = "• " + bullet.replace(/^[•*\-–▪]\s*/, "").trim()
  const found = sourced.sections.find((section) => headingKey(section.title) === headingKey(title))
  if (found) {
    return {
      ...sourced,
      sections: sourced.sections.map((section) => {
        if (section.id !== found.id) return section
        const text = section.text.trimEnd()
        const lines = text ? text.split("\n") : []
        return {
          ...section,
          text: text ? `${text}\n${line}` : line,
          origins: [...section.origins.slice(0, lines.length), index],
        }
      }),
    }
  }
  return {
    ...sourced,
    sections: [...sourced.sections, { id: crypto.randomUUID(), title, text: `${title}\n${line}`, origins: [index, index] }],
  }
}
