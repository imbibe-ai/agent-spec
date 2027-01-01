"""A tiny MCP server used by tests/test_mcp.py (stdio transport)."""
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


if __name__ == "__main__":
    server.run()
