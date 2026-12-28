"""Run one installed MCP client against the compiled Conductor command."""
import asyncio
import json
import os
import sys
from importlib.metadata import version
from pathlib import Path


def launch():
    # Only synthetic fixture material passes through the isolated job.
    grant = json.loads(os.environ.pop("FIXTURE_GRANT"))
    reader, writer = os.pipe()
    with os.fdopen(writer, "wb") as pipe:
        pipe.write(json.dumps(grant).encode())
    if reader != 3:
        os.dup2(reader, 3)
        os.close(reader)
    os.set_inheritable(3, True)
    os.execl("./conductor", "conductor", "squad-mcp", "endpoints.json")


async def run():
    from mcp import ClientSession, StdioServerParameters, stdio_client
    case = json.load(sys.stdin)
    grant = case["grant"]
    server = StdioServerParameters(command=sys.executable, args=[str(Path(__file__).resolve()), "launch"],
        env={"FIXTURE_GRANT": json.dumps(grant), "SSL_CERT_FILE": str(Path("cert.pem").resolve()),
             "CONDUCTOR_AIUDITOR_TOKEN": "x" * 40, "CONDUCTOR_AIUDITOR_TENANT_ID": grant["tenant_id"]})
    for attempt in range(2):
        async with stdio_client(server) as streams, ClientSession(*streams) as client:
            hello = await client.initialize()
            protocol = hello.model_dump(by_alias=True)["protocolVersion"]
            assert protocol in ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
            assert hello.capabilities.tools is not None
            tools = (await client.list_tools()).tools
            assert [t.name for t in tools] == ["readSquadTaskStatus"]
            if attempt:
                continue  # reconnect and list without replay
            print(f"mcp={version('mcp')} protocol={protocol} tools=true", flush=True)
            args = {"source_task_id": grant["request"]["source_task_id"]}
            invalid = await client.call_tool(tools[0].name, dict(args, action="pause"))
            check_error(invalid, "invalid_request")
            for _ in range(2):
                result = await client.call_tool(tools[0].name, args)
                data = result.model_dump(by_alias=True)
                if case["denied"]:
                    check_error(result, "squad_task_unavailable")
                else:
                    assert not data.get("isError") and data["structuredContent"] == case["expected"]
            if not case["denied"]:
                check_error(await client.call_tool(tools[0].name, args), "unavailable")


def check_error(result, code):
    data = result.model_dump(by_alias=True)
    assert data["isError"] and len(result.content) == 1
    assert result.content[0].text == code and data.get("structuredContent") is None


if __name__ == "__main__":
    if len(sys.argv) > 1:
        launch()
    else:
        asyncio.run(asyncio.wait_for(run(), timeout=40))
