"""Exercise the standalone MCP server over stdio.

Spawns `run_mcp.py` as a subprocess (stdio transport), lists tools, then calls
each tool against the live Core. Run: python scripts/mcp_client_test.py
"""

from __future__ import annotations

import asyncio
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main() -> None:
    params = StdioServerParameters(command=sys.executable, args=["run_mcp.py"])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            tools = await session.list_tools()
            print("TOOLS:", [t.name for t in tools.tools])

            # 1) send_system_notification
            send = await session.call_tool(
                "send_system_notification",
                {
                    "user_id": "1789785190",
                    "message": "Live test #3 via MCP tool (send_system_notification).",
                    "choices": ["Ack"],
                },
            )
            print("SEND RESULT:", send.content[0].text if send.content else send)

            import json

            tracking_id = None
            if send.content:
                try:
                    tracking_id = json.loads(send.content[0].text).get("tracking_id")
                except Exception:
                    pass
            print("tracking_id:", tracking_id)

            # 2) poll_user_feedback
            if tracking_id:
                poll = await session.call_tool("poll_user_feedback", {"tracking_id": tracking_id})
                print("POLL RESULT:", poll.content[0].text if poll.content else poll)

            # 3) retrieve_alert_logs
            logs = await session.call_tool(
                "retrieve_alert_logs", {"user_id": "1789785190", "limit": 5}
            )
            print("LOGS RESULT:", logs.content[0].text if logs.content else logs)


if __name__ == "__main__":
    asyncio.run(main())
