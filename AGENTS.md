# Agent Instructions

This file is the operational contract for AI agents configuring this project.

Before installing or changing MCP configuration, you MUST:

1. Read this file and `README.md`.
2. Ask the user which platforms to configure: Bilibili, X, Xiaohongshu, Reddit.
3. Treat existing local MCP config or installed OpenCLI as environment context only. It is not user consent to configure every platform.
4. Register only the platforms selected by the user.
5. Install or update OpenCLI automatically only when at least one selected platform is Class B.
6. After registration, call each selected MCP's `doctor()` and report the result.
7. Provide the clickable browser extension link (works on Chrome, Edge, and other Chromium browsers) when Class B platforms are selected:
   https://chromewebstore.google.com/detail/opencli/ildkmabpimmkaediidaifkhjpohdnifk

`doctor()` checks backend channel health, not full platform auth. For Class B servers,
`opencli: true` means the OpenCLI daemon and browser extension (Chrome/Edge/Chromium) are connected. It does
not prove X, Xiaohongshu, or Reddit login state. Platform auth failures are intentionally
handled by business-call errors and `_no_backend_hint()`, which instruct the model to
use search fallback and tell the user to refresh login state.

The `quadrant` field in `doctor()` is derived from `CLASS + CLEAN`:
A-1 and B-1 pass through clean-enough data, while A-2 and B-2 clean or extract
platform data before returning it.

Do not attempt ad hoc repairs when a tool returns an `_no_backend_hint()` style error.
Follow the hint and continue with search fallback.

When modifying or adding a platform MCP, preserve the shared code pattern:

1. Put shared protocol, doctor, OpenCLI, fallback, and dispatch behavior in
   `servers/easyagent_mcp.py`.
2. Keep each `servers/*_mcp.py` as a thin platform adapter with the same sections:
   Platform Metadata, Data Cleaning, Backend Checks, Tool Implementations,
   Tool Registry, MCP App.
3. Do not hand-roll a separate MCP loop, separate `doctor()` shape, or separate
   OpenCLI fallback wording in product files.
4. Start new platforms from `template/mcp_template.py` so other agents can learn one
   stable framework instead of four historical variants.
