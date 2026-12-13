"""Keep database imports lazy so jat --db selects the right workspace."""
import json
import sys

def run(args):
    from fastapi.encoders import jsonable_encoder
    from app.core.database import SessionLocal
    from app.services import assistant, knowledge
    from app.services.resume_draft import profile_text

    with SessionLocal() as db:
        if args.command == "profile":
            result = {"profile": profile_text(db, args.lang, contacts=args.contacts)}
            display = result["profile"]
        elif args.command == "memory":
            if args.operation == "list":
                result = knowledge.all_notes(db, args.q)
                display = "\n".join(f"#{r.id} v{r.version} [{r.kind} · {r.scope}] {r.text}" for r in result)
            elif args.operation == "delete":
                knowledge.remove(db, knowledge.Revision(id=args.id, version=args.version))
                result = {"deleted": args.id}
                display = f"Deleted #{args.id}"
            else:
                ref = None
                note = {}
                if args.operation == "edit":
                    ref = knowledge.Revision(id=args.id, version=args.version)
                    row = knowledge.check_version(db, ref)
                    note = knowledge.Note.model_validate(row).model_dump()
                for key in ("text", "kind", "scope"):
                    value = getattr(args, key)
                    if value is not None:
                        note[key] = value
                result = knowledge.write(db, knowledge.Note(**note), "cli", ref)
                display = f"#{result.id} v{result.version} [{result.scope}] {result.text}"
            db.commit()
        else:
            if args.command == "ask":
                result = assistant.ask(db, assistant.Question(
                    question=sys.stdin.read() if args.question == "-" else args.question, provider=args.provider,
                    model=args.model, effort=args.effort, thread=args.thread, resume_ids=args.resume))
            else:
                result = assistant.decide(db, args.id, args.command == "apply")
            display = f"{result.answer}\nThread {result.thread}"
            if result.proposal:
                display += f"\n#{result.id} {result.state}\n" + json.dumps(result.proposal, ensure_ascii=False, indent=2)
        print(json.dumps(jsonable_encoder(result)) if args.json else display)


def register(sub, common):
    profile = common(sub.add_parser("profile", help="show structured profile as resume text"))
    profile.add_argument("--lang", choices=("en", "pt"), default="en")
    profile.add_argument("--contacts", action="store_true")
    profile.set_defaults(func=run)

    memory = common(sub.add_parser("memory", help="manage profile knowledge"))
    ops = memory.add_subparsers(dest="operation", required=True)
    for op in ("list", "add", "edit", "delete"):
        p = common(ops.add_parser(op))
        p.set_defaults(func=run)
        if op == "list":
            p.add_argument("--q", default="")
        if op in ("edit", "delete"):
            p.add_argument("id", type=int)
            p.add_argument("--version", required=True, type=int)
        if op in ("add", "edit"):
            p.add_argument("--text", required=op == "add")
            p.add_argument("--kind", choices=("achievement", "project", "background", "preference", "writing"))
            p.add_argument("--scope", choices=("resume", "chat", "private"))

    ask = common(sub.add_parser("ask", help="ask about jobs and profile, use - for stdin"))
    ask.add_argument("question")
    ask.add_argument("--thread")
    ask.add_argument("--resume", action="append", type=int, default=[], help="share saved resume text by id, up to two")
    ask.add_argument("--provider", choices=("codex", "openai", "anthropic"), default="codex")
    ask.add_argument("--model")
    ask.add_argument("--effort")
    ask.set_defaults(func=run)
    for name in ("apply", "dismiss"):
        p = common(sub.add_parser(name, help=f"{name} an assistant suggestion"))
        p.add_argument("id", type=int)
        p.set_defaults(func=run)
