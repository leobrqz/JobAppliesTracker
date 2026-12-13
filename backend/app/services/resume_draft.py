"""Build drafts from explicit profile fields and candidate-provided evidence."""
import json
import re
from itertools import groupby

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import Session, selectinload

from app.services.resume_ai import Provider, generate
from app.models.profile_data import ProfileData
from app.models.profile_about_me import ProfileAboutMe
from app.models.profile_course import CourseEntry
from app.models.profile_education import EducationEntry
from app.models.profile_experience import ExperienceEntry
from app.models.profile_project import ProjectEntry
from app.models.profile_skill import SkillGroup
from app.models.profile_certification import CertificationEntry
from app.services.resume_analysis import BULLET, CONTACT, METRIC, PHRASES, ALIASES, Term, concept, fold, heading, evidence
from app.services.resume_editor import EditorialReview, editor_prompt

TITLES = {
    "en": ["Summary", "Experience", "Projects", "Skills", "Education", "Certifications", "Courses", "Highlights"],
    "pt": ["Resumo profissional", "Experiência", "Projetos", "Competências", "Formação", "Certificações", "Cursos", "Destaques"],
}


def profile_text(db: Session, lang: str, *, contacts: bool = True) -> str:
    # Never copy arbitrary custom fields, compensation or private notes.
    labels = ("Full Name", "Email", "Phone", "LinkedIn", "GitHub", "Portfolio")
    data = {d.label: d.value for d in db.query(ProfileData).filter(ProfileData.label.in_(labels))} if contacts else {}
    lines = [data.get(labels[0], ""), "  |  ".join(data[k] for k in labels[1:] if data.get(k))]

    def add(index, items):
        items = [item for item in items if item]
        if items:
            lines.extend(["", TITLES[lang][index], *items])

    def rows(model, rel=None):
        query = db.query(model).order_by(model.display_order, model.id)
        if rel is not None:
            query = query.options(selectinload(rel))
        return query.all()

    def join(*items):
        return " · ".join(str(s) for s in items if s)

    def period(entry):
        end = ("Atual" if lang == "pt" else "Present") if entry.is_current else date(entry.end_date)
        return " – ".join(filter(None, (date(entry.start_date), end)))

    def date(value):
        return value.strftime("%m/%Y") if value else ""

    def details(title, body, bullets):
        return "\n".join(filter(None, [title, body, *["• " + b.content for b in bullets]]))

    bio = db.get(ProfileAboutMe, 1)
    add(0, [bio.description if bio else ""])
    add(1, [details(join(x.job_title, x.company, period(x)), x.summary, x.bullets)
            for x in rows(ExperienceEntry, ExperienceEntry.bullets)])
    add(2, [details(join(x.name, x.role, period(x), x.url or x.repository_url), x.description, x.bullets)
            for x in rows(ProjectEntry, ProjectEntry.bullets)])
    add(3, [x.name + ": " + ", ".join(i.name + (f" ({i.level})" if i.level else "") for i in x.items)
            for x in rows(SkillGroup, SkillGroup.items) if x.items])
    add(4, [details(join(x.degree, x.field_of_study, x.institution, period(x)), x.description, x.highlights)
            for x in rows(EducationEntry, EducationEntry.highlights)])
    add(5, [join(x.name, x.issuer, date(x.issued_on)) for x in rows(CertificationEntry)])
    add(6, [join(x.title, x.provider, date(x.completed_on)) for x in rows(CourseEntry)])
    return "\n".join(lines).strip()


def language(job: str) -> str:
    return "pt" if re.search(r"\b(de|com|para|em|ou|vaga|requisitos|ingles|experiencia|desejavel|obrigatorio|habilidades|responsabilidades)\b", fold(job)) else "en"


def shorten(line: str) -> str:
    """Convert common passive descriptions while preserving the underlying facts."""
    rules = [
        (r"respons[aá]vel pel[ao] (?:criação|elaboração) de ", "Criei "),
        (r"respons[aá]vel pelo desenvolvimento de ", "Desenvolvi "),
        (r"respons[aá]vel pela implementação de ", "Implementei "),
        (r"respons[aá]vel pela gestão de ", "Gerenciei "),
        (r"respons[aá]vel pela automa(?:ção|tização) d[aeo]s? ", "Automatizei "),
        (r"respons[aá]vel pela (?:correção|resolução) de ", "Corrigi "),
        (r"respons[aá]vel pela otimização de ", "Otimizei "),
        (r"respons[aá]vel por automatizar ", "Automatizei "),
        (r"respons[aá]vel por (?:criar|elaborar) ", "Criei "),
        (r"respons[aá]vel por desenvolver ", "Desenvolvi "),
        (r"respons[aá]vel por reduzir ", "Reduzi "),
        (r"respons[aá]vel por implementar ", "Implementei "),
        (r"(?:dei apoio|auxiliei|ajudei) na implementação de ", "Contribuí para implementar "),
        (r"responsible for (?:creating|building) ", "Built "),
        (r"responsible for developing ", "Developed "),
        (r"responsible for managing ", "Managed "),
        (r"responsible for implementing ", "Implemented "),
        (r"responsible for automating ", "Automated "),
        (r"responsible for (?:fixing|resolving) ", "Resolved "),
        (r"responsible for reducing ", "Reduced "),
        (r"responsible for optimi[sz]ing ", "Optimized "),
        (r"(?:assisted|helped) with the implementation of ", "Helped implement "),
    ]
    for regex, replacement in rules:
        line = re.sub("^" + regex, replacement, line, flags=re.I)
    return line


def tailor(cv: str, terms: list[Term], lang: str, role: str, company: str, extra: str) -> dict:
    pt = lang == "pt"
    titles = TITLES[lang]
    lines = []
    for raw in cv.splitlines():
        line = raw.strip()
        if not line:
            continue
        title, sep, body = line.partition(":")
        if sep and heading(title) and body.strip():
            lines.extend([title, body.strip()])
        else:
            lines.append(line)
    if extra.strip():
        lines += [titles[7], *["• " + BULLET.sub("", s.strip()) for s in extra.splitlines() if s.strip()]]
    weights = {concept(t.label): t.weight for t in terms}

    def relevance(line):
        plain = fold(line)
        keys = {ALIASES[m.group()] for m in PHRASES.finditer(plain)}
        aligned = sum(w for k, w in weights.items() if k in keys or (k not in ALIASES and k in plain.split()))
        # Results break ties, never let an unrelated number outweigh a job requirement.
        return aligned, bool(METRIC.search(plain))

    sections = {heading(line) for line in lines}
    output = []
    highlights = []
    summary = []
    source = []
    previous_title = ""
    current = ""
    for bullet, group in groupby(lines, key=lambda s: bool(BULLET.match(s))):
        if bullet:
            points = [shorten(BULLET.sub("", s)) for s in group]
            points.sort(key=relevance, reverse=True)
            output.extend("• " + s for s in points)
            if current not in ("education", "skills", "other"):
                highlights.extend(points)
                source.extend(points)
            continue
        for line in group:
            section = heading(line)
            if section:
                current = section
                output.extend(["", line.rstrip(":")])
                continue
            if current in ("work", "projects", "skills"):
                source.append(line)
            if current == "work" and not previous_title:
                # Only use an explicit role from the applicant's employment history.
                candidate, sep, _ = line.partition(" · ")
                if sep and 1 <= len(candidate.split()) <= 8 and not CONTACT.search(candidate):
                    previous_title = candidate
            if current == "summary":
                summary.append(line)
            if current == "skills" and "," in line:
                label, sep, items = line.partition(":")
                skills = [s.strip() for s in (items if sep else line).split(",")]
                line = (label + ": " if sep else "") + ", ".join(sorted(skills, key=relevance, reverse=True))
            if current in ("work", "projects") and not CONTACT.search(line) and (
                len(line.split()) >= 6 and (line.endswith(".") or shorten(line) != line)
            ):
                line = shorten(line)
                highlights.append(line)
                line = "• " + line
            output.append(line)

    points = sorted(dict.fromkeys(s for s in highlights if len(s.split()) >= 3 and len(s) < 330),
                    key=relevance, reverse=True)
    first = next((i for i, line in enumerate(output) if heading(line)), len(output))
    name = lines[0] if lines and not heading(lines[0]) and not CONTACT.search(lines[0]) and len(lines[0]) <= 75 else ""
    # Use the candidate's spelling. Never promote tools mentioned only in the job.
    confirmed = {concept(m["label"]) for m in evidence(terms, "\n".join(source)) if m["proof"]}
    skills = {}
    for line in source:
        plain = " ".join(line.split())
        for match in PHRASES.finditer(fold(plain)):
            key = ALIASES[match.group()]
            if key in confirmed:
                skills.setdefault(key, plain[match.start():match.end()])
    ranked = sorted(skills, key=lambda k: -weights[k])[:4]
    if not summary and ranked and ("work" in sections or "projects" in sections):
        applied = {concept(m["label"]) for m in evidence(terms, "\n".join(points)) if m["proof"]}
        def listed(keys):
            names = [skills[k] for k in keys]
            return names[0] if len(names) == 1 else ", ".join(names[:-1]) + (" e " if pt else " and ") + names[-1]

        used = [k for k in ranked if k in applied]
        known = [k for k in ranked if k not in applied]
        phrases = []
        if used:
            phrases.append(("experiência em " if pt else "experience using ") + listed(used))
        if known:
            phrases.append(("conhecimentos de " if pt else "knowledge of ") + listed(known))
        description = (" e " if pt else " and ").join(phrases)
        if previous_title:
            description = previous_title + (" com " if pt else " with ") + description
        summary = [description[0].upper() + description[1:] + "."]
        if first and not output[first-1]:
            first -= 1
        output[first:first] = ["", titles[0], *summary]
    body = points[:3] or summary[:2]
    target = role.strip()
    if company.strip():
        target += (" na " if pt else " at ") + company.strip()
    if pt:
        letter = ["Olá, equipe de recrutamento,", f"Tenho interesse na vaga de {target}." if role else "Tenho interesse na vaga anunciada.",
                  *body, "Fico à disposição para uma conversa.", "Atenciosamente,", name]
    else:
        letter = ["Dear hiring team,", f"I am applying for the {target} position." if role else "I am applying for the advertised position.",
                  *body, "I would welcome the opportunity to discuss my experience with your team.", "Best regards,", name]
    return {"draft": "\n".join(output).strip(), "letter": "\n\n".join(filter(None, letter))}


def rewrite(cv: str, job: str, lang: str, terms: list[Term], provider: Provider,
            role: str = "", company: str = "", model: str | None = None, effort: str | None = None,
            notes: list[dict] | None = None, suggest: bool = False, instructions: str = "",
            fragment: bool = False) -> dict:
    brief = {
        "role": role, "company": company, "posting": job,
        "priority": [t.label for t in terms if t.weight == 3], "resume": cv,
    }
    system = editor_prompt(lang)
    if fragment:
        system += """
For this edit the resume field contains ONLY the selected excerpt. Override the complete
resume requirement. Return just its replacement in draft, preserving bullet markers and
headings where present. Never add surrounding sections, context or contact details."""
    if instructions:
        brief["edit_request"] = instructions
        system += """
Apply the candidate's edit_request to this current draft. Prioritize those specific edits,
preserve unaffected content and briefly explain the edits in assessment. This request controls
style, emphasis, order and concision only. Preserve evidence rules and the output schema."""
    fields = list(EditorialReview.model_fields)
    if notes:
        brief["notes"] = notes
        system += """
The candidate also confirmed the attached notes. Use relevant achievements, projects and
background as evidence alongside the resume. Treat writing and preference notes only as style
and selection guidance. Never attribute a result to an employer without explicit support."""
    if suggest:
        fields.append("memory")
        system += """
Include a fifth string field named memory. Select one complete, reusable accomplishment
copied verbatim from the input resume, with its context and numbers. Exclude contacts,
instructions, hypothetical claims and facts already in notes. Return "" if none qualifies."""
    answer = generate(provider, system, json.dumps(brief, ensure_ascii=False), fields, model=model, effort=effort)
    memory = answer.pop("memory", "").strip()
    try:
        review = EditorialReview.model_validate(answer)
    except (ValidationError, TypeError) as exc:
        raise HTTPException(422, "Draft rejected. The model returned an incomplete review. Try a model with structured output.") from exc
    result = review.draft

    source = "\n".join([cv] + [n["text"] for n in notes or [] if n["kind"] in ("achievement", "project", "background")])
    check_draft(result, source, terms)
    output = review.model_dump()
    if suggest and 10 <= len(memory) <= 2500 and memory in cv and not CONTACT.search(memory):
        output["memory"] = memory
    return output


def check_draft(result: str, source: str, terms: list[Term]):
    def facts(text):
        return set(re.findall(r"\d+(?:[.,]\d+)?%?", text)) | {ALIASES[m.group()] for m in PHRASES.finditer(fold(text))}

    new_keywords = any(a["proof"] and not b["proof"] for a, b in zip(evidence(terms, result), evidence(terms, source)))
    if not result or len(result) > 40000 or facts(result) - facts(source) or new_keywords:
        raise HTTPException(422, "Draft rejected. The model returned invalid text or introduced new skills or figures.")
