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
