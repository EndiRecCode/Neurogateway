# NeuroGateway

A self-hosted text chat gateway for AI VTubers, virtual characters and other interactive applications. Serve a React console and an OpenAI-compatible Chat Completions API from a single FastAPI process. Use Ollama locally or route to Groq, Fireworks AI and OpenRouter.

**v0.1.0** · MIT · Single-operator deployment · Python 3.12 · React / TypeScript / Tailwind CSS · SQLite

## Run locally for free

Install Docker with Compose v2, Git and Python 3. Python is only needed on the host to generate secrets. Allow several GB for the Ollama image and model download.

```sh
git clone https://github.com/EndiRecCode/Neurogateway.git
cd Neurogateway
python3 setup_env.py
docker compose --profile local up -d --build
docker compose exec ollama ollama pull qwen2.5:0.5b
curl http://127.0.0.1:3000/health
```

Open [the console](http://127.0.0.1:3000). Copy **NG_ADMIN** from the local .env file into the token field. In **Playground**, select Ollama and send a message. The console keeps the token in memory until reload or sign-out. Use **New chat** for a fresh conversation. The health endpoint only confirms the gateway process is ready.

- **Providers** sets a model ID, priority, optional input/output rates in USD per million tokens, and a write-only API key for each cloud service. Check the current model ID in your provider account before enabling it. Lower priorities run first. Ties use provider name in alphabetical order. Only Ollama starts enabled.
- **Characters** stores a name, personality, system instructions and fixed memories. Set a recent exchange count from 1 to 20 for session memory. The UI shows the numeric character ID for API calls.
- **Dashboard** shows activity in hourly buckets including the current hour, the last 20 routed requests in the period, retries, errors, mean end-to-end generation latency and estimated cost. Refresh to fetch new data. One row represents one completion including retries, attributed to the last provider. Only reported usage counts. Missing counts are flagged. Rates default to zero and apply to new requests only. Failed attempts, caching discounts and provider fees can make your invoice differ.

For cloud-only use, run `docker compose up -d --build` without the local profile, disable Ollama in Providers and configure at least one cloud provider. Cloud usage may incur charges. To use an existing server, set OLLAMA_URL in .env to a trusted OpenAI-compatible Ollama base URL reachable **from the container**, including /v1. The default inside Compose is http://ollama:11434/v1.

Stop with `docker compose --profile local down`. Named volumes retain models and SQLite across restarts. Back up the store volume and NG_MASTER separately. Deleting the volumes destroys the data.

## OpenAI-compatible text API

The following shell examples assume the generated .env file in the project root. Only source a file you trust.

```sh
set -a
. ./.env
set +a
BASE=http://127.0.0.1:3000/v1
curl "$BASE/models" -H "Authorization: Bearer $NG_TOKEN"
curl -N "$BASE/chat/completions" \
  -H "Authorization: Bearer $NG_TOKEN" -H 'Content-Type: application/json' \
  -d '{"model":"auto","messages":[{"role":"user","content":"Welcome the audience!"}],"stream":true,"stream_options":{"include_usage":true}}'
```

Python example with `pip install openai` and the exported NG_TOKEN from above:

```python
import os
from openai import OpenAI

client = OpenAI(
    base_url="http://127.0.0.1:3000/v1", api_key=os.environ["NG_TOKEN"], max_retries=0
)
response = client.chat.completions.create(
    model="ollama",
    messages=[{"role": "user", "content": "Introduce yourself in one line."}],
    temperature=0.7,
    max_tokens=80,
)
print(response.choices[0].message.content)
```

To add a character, create one in the console, enable recent memory and use its ID. Pass the same session ID with each new user message. Use a unique random ID per conversation and serialize messages within each session.

```python
from uuid import uuid4

session = uuid4().hex
for line in ["My nickname is Pixel.", "What is my nickname?"]:
    reply = client.chat.completions.create(
        model="auto",
        messages=[{"role": "user", "content": line}],
        extra_body={"character": 1, "session": session},
    )
    print(reply.choices[0].message.content)
```

Without a session, supply the conversation yourself. Fixed character context is still prepended. Session memory accepts one user message at a time and stores only finished exchanges. Changing characters or leaving Playground starts a new UI conversation. Old sessions stay on disk until cleared. Reducing the turn limit trims saved history. Setting it to zero or choosing **Clear sessions** clears all sessions for that character.

### Routing and limits

- GET /v1/models lists **auto** and enabled provider aliases. POST /v1/chat/completions accepts auto, a provider alias (ollama, fireworks, groq, openrouter) or a configured model ID. A direct selection pins one provider, choosing the first matching priority for duplicate IDs.
- **Privacy:** auto can send the full prompt, character and history to **any enabled provider**. Pin ollama for local-only requests. The gateway retries the next candidate on connection errors, timeouts, upstream HTTP errors including 429, and malformed or empty initial streams. Connections time out after 6 seconds, idle reads after 60 seconds and initial generation after 90 seconds per candidate. A slow provider can delay failover.
- Responses include X-Neuro-Provider and X-Neuro-Attempts. SSE ends with `data: [DONE]`. After content starts, interruption produces an SSE error and ends the stream without switching models. Check for error events even after HTTP 200. Disable proxy buffering.
- Supported fields are model, messages (system/user/assistant text), temperature, max_tokens, stream, stream_options.include_usage, character and session. No tools, multimodal content, embeddings or Responses API. Unknown fields return 422. Send JSON with Content-Length up to 512 KiB. Chat is limited to 120 requests per rolling minute per process. Other errors include 401 (token), 404 (model/character), 429 (gateway limit), 502 (upstream failure) and 503 (no enabled provider).
- If generation fails, verify the selected model, account access, credits and network. Check `docker compose exec ollama ollama list` and `docker compose logs gateway`. Upstream error bodies are suppressed.

## Security and operations

- setup_env.py creates three independent secrets and refuses to overwrite .env. Keep **NG_ADMIN** for the operator. **NG_TOKEN** can use all enabled models and characters. Both grant generation access. Rotate either token by replacing it with a new random URL-safe token of at least 32 characters and recreating the gateway container.
- **NG_MASTER** is the unpadded URL-safe encoding of 32 random bytes. It encrypts provider keys with Fernet. Keep it unchanged or remove saved keys before replacing it. The service validates saved keys on startup. Never commit .env or send gateway tokens to untrusted clients.
- SQLite contains plaintext character settings, retained conversations and request metadata. Protect the volume and backups. Removing records is logical deletion. There is no automatic expiration. Do not put secrets in prompts.
- This is a trusted, single-operator service. Session IDs are not access controls. Use one worker. Bind to loopback as shipped. Before remote use add HTTPS, access controls and resource limits. Do not expose Ollama directly.

## Architecture and development

```text
React console ── /admin/* ──┐
OpenAI client ── /v1/* ─────┴─ FastAPI ── context + routing ── HTTPX ── providers
                                  └────── SQLite (WAL) + Fernet
```

- gateway/main.py handles authentication, limits, admin CRUD and static files. GET /admin/state?hours=24 returns sanitized settings and metrics. PUT /admin/providers/{name} accepts model, enabled, priority, input_price, output_price and key. Omit key to preserve it or disable and send an empty key to remove it. POST /admin/characters creates a character. PUT and DELETE /admin/characters/{id} edit and remove it. DELETE /admin/characters/{id}/memory clears history.
- gateway/schema.py validates input. gateway/store.py owns persistence and aggregation. gateway/router.py implements priority order, prefetch before SSE commitment and usage recording. To add a bearer-authenticated OpenAI-compatible backend, add its trusted base URL and model to registry(), a display label in web/src/api.ts and a transport test. New providers are seeded disabled on startup. Nonstandard services need custom request or stream translation.
- web/src contains the React console. Vite builds static assets served on the same origin. There are no runtime mock providers.

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt pytest ruff==0.17.7
ruff check && ruff format --check && pytest -q
(cd web && npm ci && npm run lint && npm run build)
# With generated environment variables exported and Compose stopped:
uvicorn gateway.main:app --port 3000 --no-access-log
```

Outside Compose the defaults are data/gateway.db and http://127.0.0.1:11434/v1. Override NG_DB or OLLAMA_URL as needed. Use Node 24 for the frontend. The browser smoke test expects a clean test instance on port 3000 and the generated .env. Install Playwright and Chromium, then run `python tests/browser.py`. GitHub Actions also builds and boots the container. Offline integration tests use HTTPX MockTransport. Live cloud checks require separate credentials.

Licensed under the [MIT License](LICENSE).
