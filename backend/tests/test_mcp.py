import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _stdio(db_path: Path) -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "app.mcp_server"],
        env={**os.environ, "DATABASE_URL": f"sqlite:///{db_path}"},
        cwd=str(BACKEND_DIR),
    )


def test_mcp_initializes_a_fresh_database(tmp_path):
    db_path = tmp_path / "first-run.db"
    assert not db_path.exists()

    async def scenario():
        async with Client(_stdio(db_path)) as client:
            found = await client.call_tool("search_applications", {})
            assert found.is_error is False, found.content
            assert found.structured_content["result"] == []

            platforms = await client.call_tool("list_platforms", {})
            names = {row["name"] for row in platforms.structured_content["result"]}
            assert "Direct" in names

    asyncio.run(scenario())
    assert db_path.exists()


def test_mcp_rejected_writes_create_nothing(sqlite_db: Path):
    import sqlite3

    async def scenario():
        async with Client(_stdio(sqlite_db)) as client:
            rejected_create = await client.call_tool(
                "create_application",
                {"role": "Developer", "company": "McpPartial", "salary": 100},
            )
            assert rejected_create.is_error is True

            created = await client.call_tool(
                "create_application", {"role": "Developer", "company": "Acme"}
            )
            application_id = json.loads(created.content[0].text)["id"]

            rejected_update = await client.call_tool(
                "update_application",
                {"application_id": application_id, "company": "McpEditPartial", "work_mode": "anywhere"},
            )
            assert rejected_update.is_error is True

    asyncio.run(scenario())
    with sqlite3.connect(sqlite_db) as connection:
        names = [row[0] for row in connection.execute("SELECT name FROM company")]
        apps = connection.execute("SELECT id, company, company_id FROM application").fetchall()
    assert "McpPartial" not in names
    assert "McpEditPartial" not in names
    assert "Acme" in names


def _mcp_payload(result):
    assert result.is_error is False, result.content
    return json.loads(result.content[0].text)


def _mcp_list(result):
    assert result.is_error is False, result.content
    return result.structured_content["result"]


def test_mcp_resource_tools(sqlite_db: Path):
    import base64

    from app.core.constants import MAX_RESUME_BASE64_CHARS

    async def scenario():
        async with Client(_stdio(sqlite_db)) as client:
            tools = {tool.name for tool in (await client.list_tools()).tools}
            assert {
                "list_companies", "create_company", "update_company", "delete_company",
                "create_platform", "update_platform", "delete_platform",
                "list_appointments", "create_appointment", "update_appointment", "delete_appointment",
                "list_application_history", "update_application_history", "delete_application_history",
                "list_resumes", "create_resume", "update_resume", "archive_resume", "restore_resume", "delete_resume",
            } <= tools

            blank_company = await client.call_tool("create_company", {"name": "   "})
            assert blank_company.is_error is True

            company = _mcp_payload(await client.call_tool("create_company", {"name": "Umbrella"}))
            company = _mcp_payload(
                await client.call_tool("update_company", {"company_id": company["id"], "name": "Umbrella Corp"})
            )
            assert company["name"] == "Umbrella Corp"

            platform = _mcp_payload(await client.call_tool("create_platform", {"name": "ExtraBoard"}))
            platform = _mcp_payload(
                await client.call_tool(
                    "update_platform",
                    {"platform_id": platform["id"], "name": "Extra", "manual_resume": True},
                )
            )
            assert platform["name"] == "Extra"
            platform = _mcp_payload(
                await client.call_tool(
                    "update_platform",
                    {"platform_id": platform["id"], "manual_resume": False, "base_url": ""},
                )
            )
            assert platform["manual_resume"] is False
            assert platform["base_url"] is None

            application = _mcp_payload(
                await client.call_tool("create_application", {"role": "Developer", "company": "Umbrella Corp"})
            )
            _mcp_payload(await client.call_tool("move_application", {"application_id": application["id"], "stage": "interview"}))
            history = _mcp_list(await client.call_tool("list_application_history", {"application_id": application["id"]}))
            assert [entry["stage"] for entry in history] == ["application", "interview"]
            updated_history = _mcp_payload(
                await client.call_tool(
                    "update_application_history",
                    {"application_id": application["id"], "history_id": history[0]["id"], "notes": "edited"},
                )
            )
            assert updated_history["notes"] == "edited"
            _mcp_payload(
                await client.call_tool(
                    "delete_application_history",
                    {"application_id": application["id"], "history_id": history[0]["id"], "confirm": True},
                )
            )
            assert len(_mcp_list(await client.call_tool("list_application_history", {"application_id": application["id"]}))) == 1

            appointment = _mcp_payload(
                await client.call_tool(
                    "create_appointment",
                    {
                        "title": "Technical interview",
                        "type": "interview",
                        "starts_at": "2026-12-20T10:00:00",
                        "application_id": application["id"],
                        "ends_at": "2026-12-20T11:00:00",
                    },
                )
            )
            assert appointment["application_id"] == application["id"]
            assert [row["title"] for row in _mcp_list(await client.call_tool("list_appointments", {}))] == [
                "Technical interview"
            ]
            appointment = _mcp_payload(
                await client.call_tool(
                    "update_appointment",
                    {
                        "appointment_id": appointment["id"],
                        "clear_application": True,
                        "ends_at": "",
                        "notes": "rescheduled",
                    },
                )
            )
            assert appointment["application_id"] is None
            assert appointment["ends_at"] is None

            oversized = await client.call_tool(
                "create_resume",
                {"name": "Huge CV", "content_base64": "!" * (MAX_RESUME_BASE64_CHARS + 1)},
            )
            assert oversized.is_error is True
            assert "exceeds 10 MB" in oversized.content[0].text

            resume = _mcp_payload(
                await client.call_tool(
                    "create_resume",
                    {"name": "Main CV", "content_base64": base64.b64encode(b"%PDF fictional").decode()},
                )
            )
            assert "file_path" not in resume
            assert [row["name"] for row in _mcp_list(await client.call_tool("list_resumes", {}))] == ["Main CV"]
            _mcp_payload(await client.call_tool("update_resume", {"resume_id": resume["id"], "description": "Updated"}))
            _mcp_payload(await client.call_tool("archive_resume", {"resume_id": resume["id"]}))
            assert _mcp_list(await client.call_tool("list_resumes", {"archived": True}))[0]["archived_at"] is not None
            _mcp_payload(await client.call_tool("restore_resume", {"resume_id": resume["id"]}))

            unconfirmed = await client.call_tool("delete_resume", {"resume_id": resume["id"]})
            assert unconfirmed.is_error is True
            _mcp_payload(await client.call_tool("delete_resume", {"resume_id": resume["id"], "confirm": True}))
            assert _mcp_list(await client.call_tool("list_resumes", {})) == []

            _mcp_payload(await client.call_tool("delete_appointment", {"appointment_id": appointment["id"], "confirm": True}))
            _mcp_payload(await client.call_tool("delete_company", {"company_id": company["id"], "confirm": True}))
            _mcp_payload(await client.call_tool("delete_platform", {"platform_id": platform["id"], "confirm": True}))
            assert _mcp_list(await client.call_tool("list_companies", {})) == []

    asyncio.run(scenario())


def test_mcp_stdio_tools(sqlite_db: Path):
    async def scenario():
        async with Client(_stdio(sqlite_db)) as client:
            tools = {tool.name for tool in (await client.list_tools()).tools}
            assert {
                "search_applications",
                "get_application",
                "create_application",
                "update_application",
                "move_application",
                "list_platforms",
                "list_stages",
                "application_stats",
                "archive_application",
                "restore_application",
                "delete_application",
            } <= tools

            created = await client.call_tool(
                "create_application",
                {
                    "role": "Backend Developer",
                    "company": "Acme",
                    "work_mode": "remoto",
                    "contract_type": "CLT",
                    "salary": 8500,
                    "salary_currency": "brl",
                    "pay_period": "monthly",
                },
            )
            assert created.is_error is False, created.content
            application = json.loads(created.content[0].text)
            assert application["work_mode"] == "remote"
            assert application["salary_currency"] == "BRL"
            assert application["company_id"] is not None

            platforms = await client.call_tool("list_platforms", {})
            assert "Direct" in {row["name"] for row in platforms.structured_content["result"]}

            found = await client.call_tool("search_applications", {"query": "acme"})
            assert found.is_error is False
            assert found.structured_content["result"][0]["id"] == application["id"]

            moved = await client.call_tool(
                "move_application",
                {"application_id": application["id"], "stage": "interview", "note": "scheduled"},
            )
            assert json.loads(moved.content[0].text)["stage"] == "interview"

            updated = await client.call_tool(
                "update_application",
                {"application_id": application["id"], "clear_salary": True},
            )
            assert updated.is_error is False, updated.content
            assert json.loads(updated.content[0].text)["salary"] is None

            detail = await client.call_tool("get_application", {"application_id": application["id"]})
            payload = json.loads(detail.content[0].text)
            assert [entry["stage"] for entry in payload["history"]] == ["application", "interview"]

            stages = await client.call_tool("list_stages", {})
            counts = {row["name"]: row["count"] for row in stages.structured_content["result"]}
            assert counts["interview"] == 1

            stats = await client.call_tool("application_stats", {})
            assert json.loads(stats.content[0].text)["active"] == 1

            # Tool errors are readable, not protocol crashes.
            missing = await client.call_tool("get_application", {"application_id": 999})
            assert missing.is_error is True
            assert "not found" in missing.content[0].text

            unconfirmed = await client.call_tool("delete_application", {"application_id": application["id"]})
            assert unconfirmed.is_error is True
            assert "confirm=true" in unconfirmed.content[0].text

    asyncio.run(scenario())


def test_mcp_rejects_invalid_stages_and_exposes_stage_tools(sqlite_db: Path):
    async def scenario():
        async with Client(_stdio(sqlite_db)) as client:
            tools = {tool.name for tool in (await client.list_tools()).tools}
            assert {"create_stage", "update_stage", "reorder_stages", "delete_stage"} <= tools

            invalid = await client.call_tool("create_application", {"role": "X", "stage": "teleport"})
            assert invalid.is_error is True
            assert "stage must be one of" in invalid.content[0].text

            created = await client.call_tool("create_application", {"role": "Backend"})
            application = _mcp_payload(created)
            invalid_move = await client.call_tool(
                "move_application", {"application_id": application["id"], "stage": "teleport"}
            )
            assert invalid_move.is_error is True

            custom = _mcp_payload(await client.call_tool("create_stage", {"name": "Team Fit"}))
            assert custom["name"] == "team fit"
            renamed = _mcp_payload(
                await client.call_tool(
                    "update_stage", {"stage_id": custom["id"], "name": "Culture Fit"}
                )
            )
            assert renamed["name"] == "culture fit"
            deleted = _mcp_payload(
                await client.call_tool(
                    "delete_stage", {"stage_id": custom["id"], "confirm": True}
                )
            )
            assert deleted["deleted"] is True

            invalid_appointment = await client.call_tool(
                "create_appointment",
                {
                    "title": "Interview",
                    "type": "interview",
                    "starts_at": "2026-12-20T11:00:00",
                    "ends_at": "2026-12-20T10:00:00",
                },
            )
            assert invalid_appointment.is_error is True
            assert "later than starts_at" in invalid_appointment.content[0].text

    asyncio.run(scenario())
