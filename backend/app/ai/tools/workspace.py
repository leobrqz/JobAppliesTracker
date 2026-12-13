from datetime import datetime
from typing import Literal
from uuid import uuid4
from contextlib import suppress

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from pydantic import Field, PositiveInt, ValidationError

from app.ai.approvals.proposals import propose
from app.models.appointment import Appointment
from app.services import assistant as service
from app.services import knowledge, resume_library
from app.services.resume_draft import profile_text


class Empty(service.Input):
    pass


class Match(service.Input):
    job_id: PositiveInt
    resume_id: PositiveInt | None = None


class Schedule(service.Input):
    job_id: PositiveInt | None = None
    upcoming: bool = True


class CompareJobs(service.Input):
    cv_scope: Literal["profile", "resume"]
    resume_id: PositiveInt | None = None
    limit: int = Field(default=5, ge=1, le=5)


class Notes(service.Input):
    query: str = Field(min_length=1, max_length=300)


class Library(service.Input):
    query: str = Field(default="", max_length=150)


READS = {
    "metrics": (service.Metrics, "Funnel totals with optional date and resume filters."),
    "search": (service.Lookup, "Find saved jobs or applications by status and query. Use #id to read one posting."),
    "library": (Library, "List saved resume names and IDs. File contents are excluded."),
    "match_job": (Match, "Compare a job to the profile and optionally an explicitly attached resume."),
    "compare_jobs": (CompareJobs, "Rank up to five saved jobs with a short score summary. Choose cv_scope='profile' or use an explicitly attached resume_id with cv_scope='resume'."),
    "insights": (Empty, "Conversion, skills, source and resume comparisons."),
    "appointments": (Schedule, "List appointments by job. Excludes meeting links and notes."),
    "interviews": (Schedule, "Find previous practice sessions for a job."),
    "knowledge": (Notes, "Find relevant non-private notes about the user."),
    "profile_info": (Empty, "Read professional profile and skills, excluding contacts and compensation."),
}
WRITES = {
    "draft_resume": "Prepare a complete new CV or revision, optionally for a particular job.",
    "save_job": "Prepare to save a posting. Only include URLs provided by the user.",
    "profile": "Prepare a change to a profile field explicitly supplied by the user.",
    "skill": "Prepare a skill for a named group.",
    "remember": "Suggest a new fact. Use chat scope unless explicitly shared for resumes.",
    "revise": "Suggest a correction to an existing note by ID. Preserve scope.",
    "link_resume": "Propose a link between an existing job and resume, with optional submission date.",
}
CONTRACTS = {**READS, **{key: (model, WRITES[key]) for key, model in service.TOOLS.items()}}


class Workspace:
    def __init__(self, db, data, emit):
        self.db, self.data, self.emit = db, data, emit
        self.thread, self.last, self.references, self.context = service.conversation(db, data)
        self.context.update(profile="", notes=[])
        self.proposals, self.versions = [], {}
        self.about = service.contact(db, "About me")[1]
        self.extra = {"sources": [], "tools": [], "files": [{"name": f.name} for f in data.files],
                      "mentions": []}
        for ref in self.references:
            self.source("resume", ref["id"], ref["name"])
        for ref in self.context.get("references", []):
            source = self.source(ref["kind"], ref["id"], ref["title"])
            if ref["kind"] != "file":
                self.extra["mentions"].append(source)
        db.rollback()

    def source(self, kind, key, title):
        source = {"kind": kind, "id": key, "title": title}
        if source not in self.extra["sources"] and len(self.extra["sources"]) < 40:
            self.extra["sources"].append(source)
            self.emit("source", source)
        return source

    def _notes(self, query):
        notes = knowledge.relevant(self.db, query, resume=False)[:8]
        items = []
        for note in notes:
            if note.scope == "private":
                continue
            self.versions[note.id] = note.version
            item = dict(id=note.id, **knowledge.Note.model_validate(note).model_dump())
            items.append(item)
            self.source("knowledge", note.id, note.text[:80])
        self.context["notes"] = list({n["id"]: n for n in self.context["notes"] + items}.values())
        return {"notes": items}

    def execute(self, name, args):
        db = self.db
        schema, _ = CONTRACTS[name]
        item = schema.model_validate(args)
        if name in WRITES:
            if name == "draft_resume" and not self.context["profile"]:
                self.context["profile"] = profile_text(db, "en", contacts=False)[:14000]
            return propose(self, name, item.model_dump())
        if name == "search":
            result = service.jobs(db, item)
            self.extra["jobs"] = {**result, "items": [
                {k: v for k, v in row.items() if k != "posting"} for row in result["items"]]}
            self.emit("jobs", self.extra["jobs"])
            for row in result["items"]:
                self.source("job", row["id"], row["role"])
            return result
        if name == "metrics":
            result = service.metrics(db, item)
            self.extra["metrics"] = result
            self.emit("metrics", result)
            return result
        if name == "knowledge":
            return self._notes(item.query)
        if name == "profile_info":
            self.context["profile"] = profile_text(db, "en", contacts=False)[:14000]
            self.source("profile", 1, "Professional profile")
            return {"profile": self.context["profile"]}
        if name == "library":
            rows = [r for r in resume_library.catalog(db) if item.query.casefold() in r["name"].casefold()]
            return {"total": len(rows), "resumes": rows[:60]}
        if name == "appointments":
            query = db.query(Appointment)
            if item.job_id:
                query = query.filter_by(application_id=item.job_id)
            if item.upcoming:
                query = query.filter(Appointment.starts_at >= datetime.now())
            return {"appointments": [dict(id=a.id, title=a.title, starts_at=a.starts_at,
                                          job_id=a.application_id) for a in query.order_by(Appointment.starts_at).limit(25)]}
        if name == "interviews":
            from app.services.interviews import history
            return {"sessions": history(db, item.job_id)[:10]}
        from app.services import insights
        if name == "match_job":
            if item.resume_id and item.resume_id not in self.data.resume_ids:
                raise ValueError("Attach the resume before comparing it.")
            return insights.match_job(db, item.job_id, item.resume_id)
        if name == "compare_jobs":
            if item.cv_scope == "resume":
                if item.resume_id is None or item.resume_id not in self.data.resume_ids:
                    raise ValueError("Attach the resume and pass its ID to compare saved jobs.")
            elif item.resume_id is not None:
                raise ValueError("Omit resume_id when using cv_scope='profile'.")
            result = insights.compare_jobs(db, resume_id=item.resume_id, limit=item.limit)
            for job in result["jobs"]:
                self.source("job", job["id"], job["job_title"])
            return result
        return insights.overview(db)

    async def invoke(self, name, args):
        import asyncio
        if name not in CONTRACTS or len(self.extra["tools"]) >= 24:
            return {"error": "Tool unavailable or call budget exhausted."}
        step = {"id": uuid4().hex, "name": name, "status": "running"}
        self.emit("tool", step.copy())
        try:
            # All tools run sequentially; no concurrent access to the same ORM session.
            work = asyncio.create_task(asyncio.to_thread(self.execute, name, args))
            try:
                result = await asyncio.shield(work)
            except asyncio.CancelledError:
                # A thread cannot be cancelled; wait for its DB work to finish
                # before the request closes its session.
                with suppress(Exception, asyncio.CancelledError):
                    await asyncio.shield(work)
                raise
            step["status"] = "done"
            return jsonable_encoder(result)
        except (ValueError, KeyError, HTTPException, ValidationError, TypeError) as exc:
            step["status"] = "error"
            return {"error": exc.detail if isinstance(exc, HTTPException) else "Check the fields and referenced IDs."}
        finally:
            self.db.rollback()
            self.extra["tools"].append(step)
            self.emit("tool", step)
