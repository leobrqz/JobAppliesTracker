"""Use the official Codex App Server over private stdio, one ephemeral turn per request."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import tomllib
from contextlib import contextmanager

from fastapi import HTTPException

from app.core.config import settings


def executable() -> str | None:
    if not settings.CODEX_ENABLED:
        return None
    override = settings.CODEX_EXECUTABLE.strip()
    if override:
        path = Path(override).expanduser()
        if not path.is_absolute() or (os.name == "nt" and path.suffix.lower() != ".exe"):
            return None
        return str(path) if path.is_file() and os.access(path, os.X_OK) else None
    if os.name != "nt":
        return shutil.which("codex")
    # npm exposes a .cmd shim on Windows. Launch the packaged native binary directly.
    found = shutil.which("codex.exe")
    if found:
        return found
    shim = shutil.which("codex.cmd")
    roots = [Path(shim).parent] if shim else []
    if os.getenv("APPDATA"):
        roots.append(Path(os.environ["APPDATA"]) / "npm")
    for root in roots:
        npm = root / "node_modules" / "@openai"
        for packages in (npm / "codex" / "node_modules" / "@openai", npm):
            for path in packages.glob("codex-win32-*/vendor/*-pc-windows-msvc/*/codex.exe"):
                if path.is_file():
                    return str(path)
    return None


def _environment() -> dict[str, str]:
    keep = {"APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME", "HOMEDRIVE", "HOMEPATH",
            "SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "COMSPEC", "TEMP", "TMP", "TMPDIR",
            "LANG", "LC_ALL", "CODEX_HOME", "XDG_RUNTIME_DIR", "USER", "USERNAME"}
    return {key: value for key, value in os.environ.items() if key.upper() in keep}


def _arguments(binary: str, cwd: str) -> list[str]:
    values = [
        'model_provider="openai"', 'approval_policy="never"', 'sandbox_mode="read-only"',
        'web_search="disabled"', 'history.persistence="none"', 'project_root_markers=[]',
        'agents.enabled=false', 'features.shell_tool=false', 'features.apps=false',
        'features.plugins=false', 'features.hooks=false', 'features.multi_agent=false',
        'features.multi_agent_v2=false', 'features.view_image=false',
        'log_dir=' + json.dumps(cwd),
    ]
    # Do not change the user's config or copy credentials. Suppress configured
    # integrations before startup and check the effective configuration below.
    config = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex") / "config.toml"
    if config.is_file():
        try:
            servers = tomllib.loads(config.read_text(encoding="utf-8-sig")).get("mcp_servers", {})
            for name in servers:
                if not re.fullmatch(r"[\w-]+", name, re.ASCII):
                    raise ValueError()
                values.append('mcp_servers.' + name + '={command="",enabled=false}')
        except (ValueError, OSError, TypeError):
            raise HTTPException(503, "Could not isolate Codex integrations. Check your Codex configuration.") from None
    return [binary, "app-server", "--listen", "stdio://", *[arg for value in values for arg in ("-c", value)]]


def _failure(detail) -> HTTPException:
    # Never return raw provider events, which can include the submitted document.
    message = str(detail).lower()
    if any(part in message for part in ("usage limit", "usagelimit", "rate limit", "quota", "429")):
        return HTTPException(429, "Codex usage limit reached. Try later or select another provider.")
    if any(part in message for part in ("unauthorized", "sign in", "authentication", "401")):
        return HTTPException(401, "Sign in with ChatGPT using codex login and try again.")
    if "model" in message and ("not supported" in message or "not available" in message):
        return HTTPException(422, "Check CODEX_MODEL and the models available to your ChatGPT account.")
    return HTTPException(502, "Codex could not complete this request. Check the CLI version, login and connection.")


def _stop_process(process):
    try:
        if process.poll() is None:
            process.kill()
    except (OSError, ProcessLookupError):
        pass


class _Session:
    def __init__(self, process):
        self.process = process
        self.sequence = 0

    def send(self, message):
        self.process.stdin.write((json.dumps(message, ensure_ascii=False) + "\n").encode())
        self.process.stdin.flush()

    def receive(self):
        line = self.process.stdout.readline(4_000_000)
        if not line:
            raise _failure("closed")
        event = json.loads(line)
        if "method" in event and "id" in event:
            raise HTTPException(502, "Codex requested an unavailable tool or permission.")
        if event.get("method") in ("item/started", "item/completed"):
            item = event["params"]["item"]
            if item["type"] in {"commandExecution", "fileChange", "mcpToolCall", "webSearch",
                                "dynamicToolCall", "imageView", "collabAgentToolCall"}:
                raise HTTPException(502, "Codex attempted an unexpected tool call.")
        return event

    def request(self, method, params):
        self.sequence += 1
        self.send({"id": self.sequence, "method": method, "params": params})
        while True:
            event = self.receive()
            if event.get("id") == self.sequence:
                if "error" in event:
                    raise _failure(event["error"])
                return event["result"]

    def initialize(self, cwd):
        self.request("initialize", {
            "clientInfo": {"name": "jobtracker_studio", "title": "JobTracker", "version": "0.3.2"},
            "capabilities": {"experimentalApi": True},
        })
        self.send({"method": "initialized", "params": {}})
        account = self.request("account/read", {"refreshToken": False}).get("account")
        if not account or account.get("type") != "chatgpt":
            raise HTTPException(401, "Sign in with ChatGPT using codex login and try again.")
        cfg = self.request("config/read", {"cwd": cwd})["config"]
        flags = cfg.get("features", {})
        if (cfg.get("model_provider") != "openai" or cfg.get("web_search") != "disabled"
                or any(flags.get(k) is not False for k in ("shell_tool", "apps", "hooks", "plugins", "multi_agent"))
                or any(s.get("enabled") is not False for s in cfg.get("mcp_servers", {}).values())):
            raise HTTPException(503, "Codex could not disable external tools for this document.")
        return cfg

    def models(self, cfg):
        models = []
        cursor = None
        configured = settings.CODEX_MODEL.strip() or cfg.get("model")
        while True:
            page = self.request("model/list", {"limit": 100, "includeHidden": False, "cursor": cursor})
            for item in page["data"]:
                model = item.get("model") or item["id"]
                if item.get("hidden"):
                    continue
                efforts = [e["reasoningEffort"] for e in item.get("supportedReasoningEfforts", [])]
                preferred = cfg.get("model_reasoning_effort") if model == configured else None
                models.append({
                    "id": model, "name": item.get("displayName") or model,
                    "efforts": efforts,
                    "defaultEffort": preferred if preferred in efforts else item.get("defaultReasoningEffort"),
                    "images": "image" in item.get("inputModalities", ["text", "image"]),
                    "default": bool(item.get("isDefault")),
                })
            cursor = page.get("nextCursor")
            if not cursor:
                break
        if not models:
            raise HTTPException(503, "No models available. Check your Codex login.")
        default = next((m["id"] for m in models if m["default"]), models[0]["id"])
        if any(m["id"] == configured for m in models):
            default = configured
        return {"models": models, "defaultModel": default}

    def start(self, cwd, system, model):
        params = {
            "cwd": cwd, "ephemeral": True, "approvalPolicy": "never", "sandbox": "read-only",
            "environments": [], "dynamicTools": [], "modelProvider": "openai",
            "baseInstructions": "Use only supplied data. Never call tools or read files.",
            "developerInstructions": system,
        }
        if model:
            params["model"] = model
        result = self.request("thread/start", params)
        return result["thread"]["id"]

    def run(self, thread, prompt, schema, images, model, effort, *, notify=None):
        content = [{"type": "image", "url": "data:image/jpeg;base64," + image} for image in images]
        content.append({"type": "text", "text": prompt, "text_elements": []})
        started = self.request("turn/start", {
            "threadId": thread, "input": content, "outputSchema": schema,
            **({"model": model} if model else {}),
            **({"effort": effort} if effort else {}),
            "approvalPolicy": "never", "environments": [],
            "sandboxPolicy": {"type": "readOnly", "networkAccess": False},
        })
        turn_id = started["turn"]["id"]
        text = ""
        while True:
            event = self.receive()
            params = event.get("params", {})
            if params.get("threadId") != thread:
                continue
            if notify and params.get("turnId") == turn_id:
                if event.get("method") == "item/agentMessage/delta":
                    notify("delta", params["delta"])
                elif event.get("method") == "thread/tokenUsage/updated":
                    notify("usage", params["tokenUsage"]["last"])
            if event.get("method") == "item/completed" and params.get("turnId") == turn_id:
                item = params["item"]
                if item["type"] == "agentMessage":
                    text = item["text"]
            if event.get("method") == "turn/completed" and params["turn"]["id"] == turn_id:
                turn = params["turn"]
                if turn["status"] != "completed":
                    raise _failure(turn.get("error"))
                for item in turn.get("items", []):
                    if item["type"] == "agentMessage":
                        text = item["text"]
                return text


@contextmanager
def _session(timeout: int, on_process=None):
    binary = executable()
    if not binary:
        raise HTTPException(503, "Install the Codex CLI or check CODEX_EXECUTABLE in backend/.env.")
    try:
        with tempfile.TemporaryDirectory(prefix="jt-resume-", ignore_cleanup_errors=True) as cwd:
            with subprocess.Popen(
                _arguments(binary, cwd), cwd=cwd, env=_environment(), shell=False,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ) as process:
                expired = threading.Event()

                def stop():
                    expired.set()
                    _stop_process(process)

                timer = threading.Timer(timeout, stop)
                timer.start()
                try:
                    if on_process:
                        on_process(process)
                    session = _Session(process)
                    yield session, cwd, session.initialize(cwd)
                finally:
                    timer.cancel()
                    _stop_process(process)
                    if expired.is_set():
                        raise HTTPException(504, "Codex timed out. No automatic retry was made.")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as error:
        raise _failure(error) from None


def models() -> dict:
    with _session(45) as (session, _, config):
        return session.models(config)


def run(system: str, prompt: str, schema: dict, images: tuple[str, ...],
        model: str | None = None, effort: str | None = None, *, notify=None, on_process=None) -> str:
    with _session(180, on_process) as (session, cwd, config):
        if model or effort:
            catalog = session.models(config)
            model = model or catalog["defaultModel"]
            choice = next((m for m in catalog["models"] if m["id"] == model), None)
            if not choice or (images and not choice["images"]) or (effort and effort not in choice["efforts"]):
                raise HTTPException(422, "This Codex selection is unavailable. Reopen the model picker.")
            effort = effort or choice["defaultEffort"]
        else:
            model = settings.CODEX_MODEL.strip()
        thread = session.start(cwd, system, model)
        callbacks = {"notify": notify} if notify else {}
        return session.run(thread, prompt, schema, images, model, effort, **callbacks)
