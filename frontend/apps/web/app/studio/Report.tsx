import { useState } from "react"
import { Check, Plus, SlidersHorizontal, X } from "lucide-react"
import { Button } from "@workspace/ui/components/button"
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@workspace/ui/components/dialog"
import type { Review, Term } from "@/services/studio.service"

const categories = [
  "Job keywords",
  "Measurable results",
  "Text readability",
  "Structure",
]
const weights = ["", "Preferred", "General", "Required"]
export function Report({
  report,
  original,
  update,
  add,
  working,
}: {
  report: Review
  original: Review
  update: (terms: Term[]) => void
  add: (text: string) => void
  working: boolean
}) {
  const [selected, setSelected] = useState("")
  const [proof, setProof] = useState("")
  const [editing, setEditing] = useState<Term[]>()
  const [newTerm, setNewTerm] = useState("")
  const term = report.terms.find((t) => t.label === selected)
  const missing = report.terms.filter((t) => !t.proof)
  const covered = report.terms.filter((t) => t.proof)
  const [tip, ...rest] = report.tips
  return (
    <aside
      className="studio-report"
      aria-label="Resume analysis"
      aria-busy={working}
    >
      <section>
        <div className="score-line">
          <div>
            <h2>Resume score</h2>
            <p>
              {report !== original
                ? "Original " + original.score + " / 100"
                : "Out of 100"}
            </p>
          </div>
          <strong>{report.score}</strong>
        </div>
        {report.scores.map((score, i) => (
          <div className="score-row" key={i}>
            <span>{categories[i]}</span>
            <span>{score} / 25</span>
            <progress aria-label={categories[i]} value={score} max={25} />
          </div>
        ))}
        <details>
          <summary>How scoring works</summary>
          <p>
            JobTracker uses four categories inspired by CvPorVaga. This is our
            own estimate. It cannot predict your ranking on Gupy or another
            hiring platform.
          </p>
          <p>
            Keywords use 3× weight for required skills, 2× for general terms and
            1× for preferred skills. Repetition earns no extra credit.
          </p>
          <p>
            Up to three distinct quantified contributions earn 10, 18 or 25
            points. Readability checks contact details, headings, dates and
            extracted lines. Structure checks summary, work or projects, skills
            and bullets.
          </p>
          {report.impact.map((i) => (
            <blockquote key={i}>{i}</blockquote>
          ))}
        </details>
      </section>
      <section>
        <div className="flex items-center justify-between gap-2">
          <h2>Keywords · {report.coverage}%</h2>
          <Button
            variant="ghost"
            size="sm"
            disabled={working}
            onClick={() =>
              setEditing(
                report.terms.map(({ label, weight, source }) => ({
                  label,
                  weight,
                  source,
                }))
              )
            }
          >
            <SlidersHorizontal />
            Edit
          </Button>
        </div>
        {[missing, covered].map(
          (group, i) =>
            group.length > 0 && (
              <div key={i}>
                <p>
                  {i ? "Found" : "Missing"} · {group.length}
                </p>
                <div className="term-list">
                  {group.map((t) => (
                    <button
                      key={t.label}
                      aria-pressed={term === t}
                      onClick={() => {
                        setSelected(term === t ? "" : t.label)
                        setProof("")
                      }}
                      data-found={!!i}
                    >
                      {i ? <Check size={13} /> : <Plus size={13} />}
                      {t.label}
                    </button>
                  ))}
                </div>
              </div>
            )
        )}
        {term && (
          <div className="evidence">
            <strong>
              {term.label} · {weights[term.weight]}
            </strong>
            {term.source && <blockquote>{term.source}</blockquote>}
            {term.proof && (
              <>
                <p>
                  {term.applied
                    ? "In experience or projects"
                    : "In your resume"}
                </p>
                <blockquote>{term.proof}</blockquote>
              </>
            )}
            {!term.applied && (
              <>
                <label>
                  {term.proof
                    ? `What did you change using ${term.label}?`
                    : `Where did you use ${term.label}?`}
                  <textarea
                    rows={3}
                    maxLength={1000}
                    placeholder={
                      term.proof
                        ? "What was going wrong? How did you fix it? What changed?"
                        : "Describe your contribution and its result"
                    }
                    value={proof}
                    onChange={(e) => setProof(e.target.value)}
                  />
                </label>
                <Button
                  disabled={working || !proof.trim()}
                  size="sm"
                  onClick={() => {
                    add(proof.trim())
                    setProof("")
                    setSelected("")
                  }}
                >
                  Add to draft
                </Button>
              </>
            )}
          </div>
        )}
      </section>
      {tip && (
        <section>
          <h2>Next edits</h2>
          <p>{tip.message}</p>
          {rest.length > 0 && (
            <details>
              <summary>{rest.length} more</summary>
              {rest.map((t) => (
                <p key={t.message}>{t.message}</p>
              ))}
            </details>
          )}
        </section>
      )}
      <Dialog
        open={!!editing}
        onOpenChange={(o) => {
          if (!o) setEditing(undefined)
        }}
      >
        <DialogContent className="studio max-h-[85dvh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>Job requirements</DialogTitle>
          </DialogHeader>
          {editing?.map((t, i) => (
            <div key={t.label} className="studio-row">
              <span className="min-w-0 flex-1 wrap-anywhere">{t.label}</span>
              <select
                style={{ flex: "none", width: "125px" }}
                aria-label={t.label + " priority"}
                value={t.weight}
                onChange={(e) =>
                  setEditing(
                    editing.map((item, n) =>
                      i === n
                        ? { ...item, weight: Number(e.target.value) }
                        : item
                    )
                  )
                }
              >
                {weights.slice(1).map((w, index) => (
                  <option key={w} value={index + 1}>
                    {w}
                  </option>
                ))}
              </select>
              <Button
                size="icon"
                variant="ghost"
                aria-label={"Remove " + t.label}
                onClick={() => setEditing(editing.filter((x) => x !== t))}
              >
                <X />
              </Button>
            </div>
          ))}
          {editing && (
            <form
              className="studio-row"
              onSubmit={(e) => {
                e.preventDefault()
                setEditing([
                  ...editing,
                  { label: newTerm.trim(), weight: 2, source: "" },
                ])
                setNewTerm("")
              }}
            >
              <input
                maxLength={90}
                value={newTerm}
                onChange={(e) => setNewTerm(e.target.value)}
                placeholder="Add a requirement"
                aria-label="New requirement"
              />
              <Button
                variant="outline"
                disabled={
                  !newTerm.trim() ||
                  editing.length >= 40 ||
                  editing.some(
                    (t) =>
                      t.label.toLowerCase() === newTerm.trim().toLowerCase()
                  )
                }
              >
                Add
              </Button>
            </form>
          )}
          <Button
            disabled={!editing?.length}
            onClick={() => {
              if (editing) update(editing)
              setEditing(undefined)
              setNewTerm("")
              setSelected("")
            }}
          >
            Recalculate both scores
          </Button>
        </DialogContent>
      </Dialog>
    </aside>
  )
}
