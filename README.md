# VISIONQUEST

VISIONQUEST is a local desktop AI assistant foundation with a holographic React HUD, a FastAPI core, streaming WebSocket chat, Groq and Ollama provider adapters, and a compact LangGraph routing workflow.

## Stage 1 status

The core app, local configuration, WebSocket protocol, provider routing, animated orb, chat, telemetry, and settings UI are implemented. The exact supplied-archive inventory and integration decisions are in [docs/REPOSITORY_INVENTORY.md](docs/REPOSITORY_INVENTORY.md).

The workspace provided six ZIPs. A React Native archive was not included. Mem0 memory persistence, Pipecat voice, vision, and Android are planned for later stages and are not represented as working features here.

## Requirements

- Python 3.11 or newer (the development environment used Python 3.12).
- Node.js 22 or newer and npm.
- Linux desktop with a modern WebGL-capable browser for the 3D orb. If WebGL initialization fails, the UI shows a CSS orb fallback.
- Optional: an Ollama installation and a pulled model.
- Optional: a Groq API key.

The server binds to `127.0.0.1` by default. It does not expose a remote control API and does not execute generated terminal commands.

## Install

```bash
cp -n .env.example .env
# Edit .env and add GROQ_API_KEY if you want Groq.
./scripts/install-backend.sh
./scripts/install-frontend.sh
```

For Ollama, install the runtime separately and pull the default small model:

```bash
ollama pull llama3.2:3b
```

The default cloud model is `openai/gpt-oss-20b`. Provider model IDs change over time; choose a current model in Settings if the default is unavailable for your account.

## Launch and shutdown

```bash
./scripts/start.sh
```

Open [http://127.0.0.1:5173](http://127.0.0.1:5173). To stop both app processes:

```bash
./scripts/stop.sh
```

Startup logs are written under `.runtime/`. The VISIONQUEST stop script only stops the two processes it launched; it does not stop Ollama.

## Configuration and privacy

- Keep `GROQ_API_KEY` in the root `.env` or backend process environment. Never place secrets in frontend files.
- When Groq is used, the prompt and conversation context go to Groq over HTTPS. Ollama requests go to the configured endpoint (HTTP is limited to loopback addresses).
- Provider selection, model tags, base URLs, temperature, token limit, and fallback preference are saved atomically to `data/settings.json`.
- `data/settings.json`, `.env`, logs, local virtual environments, and frontend dependencies are ignored by Git.
- Conversation history is held in memory for up to 20 sessions, 40 messages each. It is not written to disk and resets when the backend stops.
- The WebSocket accepts the local Vite/preview origins by default. Add any additional explicitly trusted local origin to `VISIONQUEST_ALLOWED_ORIGINS` as a comma-separated environment variable.
- Log entries record session IDs and request/provider events, not message content or API credentials.

## WebSocket protocol

Connect to `ws://127.0.0.1:8000/ws`. Messages are UTF-8 JSON objects with a `type` field. Client events:

| Event | Fields | Meaning |
| --- | --- | --- |
| `session.restore` | `session_id` | Request the in-memory history for one session. |
| `user.message` | `session_id`, `message` | Submit a text turn (up to 4,000 characters). |
| `assistant.cancel` | `session_id` | Cancel the active response for that session. |

Server events:

| Event | Fields | Meaning |
| --- | --- | --- |
| `system.status` | `backend`, `providers` | Initial core and provider status. |
| `session.history` | `session_id`, `messages` | Restored messages. |
| `user.accepted` | `request_id`, `message` | The user turn was accepted. |
| `assistant.thinking` | `request_id` | Generation started. |
| `assistant.model_changed` | `provider`, `model` | Chosen route for this response. |
| `assistant.delta` | `content` | A streaming text chunk. |
| `assistant.message` | `message` | Completed assistant response. |
| `assistant.error` | `code`, `message`, optional `retryable` | Validation, provider, or internal error. |
| `assistant.ready` | optional `cancelled` | The assistant is ready for another turn. |

Invalid JSON shapes, unknown event names, empty messages, invalid session identifiers, and overlong messages are rejected. WebSocket origins are checked against the local allow-list.

## Provider routing

`auto` chooses Groq first when `GROQ_API_KEY` exists, otherwise Ollama first. If fallback is enabled, the other provider is tried when the first request fails before it emits output. A failure after streaming begins is surfaced rather than replaying a partial answer. Explicit provider preferences are respected, with the same optional fallback behavior.

The backend probes the Groq models endpoint and Ollama tags endpoint for status. A running Ollama server with the configured model absent is shown as “model missing”. The frontend never receives provider credentials.

## Verification

Run the backend protocol, validation, configuration, and routing tests plus the optimized frontend build:

```bash
./scripts/verify.sh
```

Run the optional live generation checks to exercise whichever providers are configured and available. Groq is skipped when no key is configured; Ollama is skipped if its server or selected model is unavailable:

```bash
./.venv/bin/python scripts/check_live_providers.py
```

The provider health panel can also be inspected with `curl http://127.0.0.1:8000/api/status`.

## Troubleshooting

- **Backend health check fails:** inspect `.runtime/backend.log`; confirm port 8000 is free and the virtual environment was installed.
- **Frontend does not open:** inspect `.runtime/frontend.log`; confirm port 5173 is free and npm dependencies installed.
- **Groq is unavailable:** confirm the backend can read `GROQ_API_KEY` from `.env`; review the configured model ID and internet access.
- **Ollama is unavailable:** start Ollama, check `http://127.0.0.1:11434/api/tags`, and pull the configured model.
- **Browser shows reconnecting:** keep the backend on port 8000 and use the VISIONQUEST page on localhost; custom UI origins must be listed in `VISIONQUEST_ALLOWED_ORIGINS`.
- **Orb is missing:** enable WebGL in the browser or use a WebGL-capable browser; the CSS orb fallback is shown if Three.js initialization fails.

## Known limitations

- No voice capture or playback, Mem0 semantic memory, vision input, remote access, command execution, or Android app is included in Stage 1.
- Conversation history is intentionally volatile; only user settings persist.
- Provider status confirms connectivity/configuration but does not guarantee a selected model will remain available or permitted by a provider account.
- The interactive 3D effect depends on browser WebGL. The rest of the interface is DOM-based.
- The orb is code-split for startup performance (about 244 KB compressed for the hologram module in the current production build). Three.js currently emits a `THREE.Clock` deprecation warning through the R3F runtime; the verified page has no JavaScript errors.
- The listening orb animation is prepared for the voice stage; no microphone capture is wired in this milestone.

## Next stage plan

1. Add a privacy-controlled voice pipeline with push-to-talk, cancellation, and clear microphone status; evaluate Pipecat extras only when that pipeline is scheduled.
2. Add opt-in durable memory after defining retention, deletion, and local-versus-cloud storage controls; evaluate Mem0 then.
3. Add vision input as a separate permissioned capability.
4. Build an Android companion only after the desktop event protocol and authentication/transport requirements are settled; the missing React Native ZIP needs to be supplied or replaced with a chosen upstream reference.
