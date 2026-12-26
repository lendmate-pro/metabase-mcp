# metabase-mcp
Remote MCP server (streamable HTTP, JSON responses) for Metabase, that exposes only the "Available Liquid" number (card 142).
Env: METABASE_URL, METABASE_API_KEY, MCP_SECRET.
Endpoint: POST /mcp/<MCP_SECRET>. Health: GET /health.
