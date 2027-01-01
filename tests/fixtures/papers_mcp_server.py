"""A tiny MCP server used by tests/test_mcp.py.

With no arguments it speaks stdio. With ``--http PORT`` it serves streamable HTTP on
127.0.0.1 at ``/mcp`` and, when the ``FIXTURE_TOKEN`` environment variable is set,
rejects requests without ``Authorization: Bearer <token>``.
"""
import os
import sys

try:  # mcp 2.x
    from mcp.server.mcpserver import MCPServer as Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as Server

server = Server("papers")


@server.tool()
def search_papers(query: str) -> list[dict]:
    """Search papers by query."""
    return [{"title": f"Paper about {query}"}]


@server.tool()
def read_paper(id: str) -> str:
    """Read a paper."""
    return f"full text of {id}"


@server.tool()
def delete_library() -> str:
    """Not in allowTools, so agents never see it."""
    return "deleted"


def _http(port: int) -> None:
    import uvicorn

    app = server.streamable_http_app()
    token = os.environ.get("FIXTURE_TOKEN")

    async def guarded(scope, receive, send):
        if token and scope["type"] == "http":
            headers = dict(scope.get("headers") or [])
            if headers.get(b"authorization", b"").decode() != f"Bearer {token}":
                await send({"type": "http.response.start", "status": 401, "headers": [(b"content-type", b"text/plain")]})
                await send({"type": "http.response.body", "body": b"unauthorized"})
                return
        await app(scope, receive, send)

    uvicorn.run(guarded, host="127.0.0.1", port=port, log_level="warning", lifespan="on")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--http":
        _http(int(sys.argv[2]))
    else:
        server.run()
