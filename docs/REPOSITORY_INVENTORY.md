# Supplied repository inventory

The six ZIP files in the workspace were inspected by archive listing, top-level README, license, and package metadata. No upstream repository was unpacked into the application.

| Archive | License | Compatibility notes from supplied tree | Stage 1 decision |
| --- | --- | --- | --- |
| `fastapi-master.zip` | MIT | Upstream tree targets Python 3.11+ and Pydantic 2. | Use the FastAPI package as the HTTP/WebSocket server; do not vendor its source. |
| `langgraph-main.zip` | MIT | Python orchestration library; integrates with Python 3.11+ application. | Use a small StateGraph to choose a provider order for each request. |
| `mem0-main.zip` | Apache-2.0 | Python package lists optional model/vector-store integrations and a broad dependency graph. | Defer semantic memory. Stage 1 keeps a bounded in-memory active session and persistent settings only. |
| `ollama-main.zip` | MIT | Includes the Ollama runtime project and documents its local HTTP interface. | Do not embed/build the runtime; use the installed/local Ollama HTTP API. The ZIP is source code, not a Linux binary installer. |
| `pipecat-main.zip` | BSD-2-Clause | Python 3.11+ and voice/audio dependencies including ONNX Runtime. | Defer voice pipelines to a later stage so the desktop milestone stays light and has no unused audio stack. |
| `react-three-fiber-master.zip` | MIT | Current source package pairs Fiber 9 with React 19; source tree is a monorepo. | Install the published React Three Fiber package and Drei; the archive is reference material, not copied into the app. |

No React Native archive was supplied. Android work is out of scope for Stage 1. There were no duplicate archives in the provided set. The archives are retained untouched in the workspace.

## Integration boundary

- FastAPI, Pydantic, Uvicorn, and LangGraph are Python dependencies in `backend/requirements.txt`.
- Groq and Ollama are called over their supported HTTP APIs, using asynchronous `httpx`; provider keys remain in the backend process environment.
- The desktop UI uses React, TypeScript, Vite, Three.js, React Three Fiber, Drei, Framer Motion, and Lucide. No upstream source tree is vendored.
- Mem0, Pipecat, and Android are deferred until their product requirements are scheduled; adding their dependencies now would add weight without enabling Stage 1 functionality.
