# metabase-mcp
Remote MCP server (streamable HTTP, JSON responses) for Metabase, limited to one collection.
Env: METABASE_URL, METABASE_API_KEY, MCP_SECRET, METABASE_COLLECTION_ID (default 15).
Endpoint: POST /mcp/<MCP_SECRET>. Health: GET /health.
