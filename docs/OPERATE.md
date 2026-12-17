# Run the research assistant

## GitHub evidence and PostgreSQL

For the local development database run `node ops/local-db.mjs` after `npm ci`. Data persists under `.cache/postgres`. Set the following in the terminals running the sync and API:

```powershell
$env:DATABASE_URL = "postgresql://postgres@127.0.0.1:55432/postgres?sslmode=disable"
```

After installing the Python dependencies and caching the encoder as described below, run `.venv\Scripts\python -m ops.sync_github`. It enumerates public repositories, reads commit-pinned top-level READMEs, supported build manifests and Markdown under docs, verifies Git blob hashes, and embeds changed evidence. A completed sync replaces the snapshot in one transaction. A failed fetch leaves the previous snapshot available. Re-run after source changes. The UI catalog remains a version-controlled editorial selection; live chat uses the database inventory when configured.

For hosted use provision PostgreSQL with pgvector. Use a private writer connection for the **Sync portfolio evidence** workflow (environment secret PORTFOLIO_SYNC_DATABASE_URL). Give the API a separate read-only database connection via its DATABASE_URL secret, with SELECT rights and a read policy for the two portfolio tables. Local PGlite is a development runtime. Restrict hosted access to the backend and sync identities. For an owner-approved LinkedIn import add reviewed sections to content/approved-profile.json as an array of objects with unique profile-prefixed IDs, titles and text. Keep raw exports outside the published repository.

## Local live model on Windows

The development site defaults to the API at `http://127.0.0.1:7860`. To run real inference without Cloudflare credentials, use the CPU build of llama.cpp and the Q4_K_M GGUF from the official Qwen2.5-1.5B-Instruct-GGUF repository. This checkout has the runtime and weights under the ignored `.cache` directory. The website build and published repository exclude both downloads.

In separate PowerShell terminals from the portfolio folder:

```powershell
.cache\llama\llama-server.exe -m .cache\qwen.gguf --alias Qwen2.5-1.5B-Instruct --host 127.0.0.1 --port 8089 -c 4096 -np 1 -t 4
```

```powershell
$env:PORTFOLIO_LOCAL_LLM = "1"
$env:SITE_ORIGINS = "http://127.0.0.1:4321,http://localhost:4321"
.venv\Scripts\python -m uvicorn assistant_app.api:app --host 127.0.0.1 --port 7860
```

Then run `npm.cmd run dev` and open `http://127.0.0.1:4321/portfolio/?chat=open`. Local mode retrieves evidence through MCP before requesting one structured model answer. The hosted deployment uses the Gemma agent loop. Local generations track token usage with zero provider charges. Configure `PUBLIC_CHAT_API_URL` for a deployed build.

## Local development

From the repository root, use Node 24+, Python 3.12 and uv. In PowerShell:

```powershell
npm.cmd ci
python -m uv sync --python 3.12 --frozen
python -m uv run python -m assistant_app.retrieval
```

The last command downloads a pinned MiniLM ONNX model and writes a content-versioned index under `.cache`. Run it again after editing `content/profile.json`. Each record has a unique ID matching its website anchor, a title and an approved public passage. Add an approved rÃ©sumÃ© at `public/resume.pdf` to enable its link. Add roles with dates and contributions as profile records once approved. Keep private notes outside the repository.

Set `CF_ACCOUNT_ID` and `CF_API_TOKEN` in the backend process environment. Create a token limited to the intended Cloudflare account and Workers AI inference. In a separate Langfuse Hobby project, create a project key pair. Set `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, and `LANGFUSE_BASE_URL` to the URL of that projectâ€™s region. Only the backend needs these values. The site uses a public origin string.

```powershell
$env:SITE_ORIGINS = "http://localhost:4321,http://127.0.0.1:4321"
python -m uv run uvicorn assistant_app.api:app --port 7860
```

In another terminal:

```powershell
$env:PUBLIC_CHAT_API_URL = "http://127.0.0.1:7860"
npm.cmd run dev
```

Visit `http://localhost:4321/portfolio/`. The static site works without credentials. API readiness requires the inference settings. A live synthetic question is the end-to-end provider check.

## Follow one request

1. Open chat from the login-page project and ask which tools were used. The browser passes the project ID and up to four recent messages. Closing the dialog clears its conversation.
2. In Langfuse open the chat trace. Expand the Gemma generation, its tool choice, the MCP tool and the retrieval operation. Match the returned source IDs to the website citations. Compare the input and output token counts across calls. Public traces contain the prompt hash, versioned source IDs and retrieval scores. The Git commit named on the trace contains the exact prompt template.
3. For a fully inspectable synthetic prompt, run `python -m uv run python -m evals.run`. This contacts the real provider twice per question (baseline and agent, with multiple generations possible). Budget for that before running. Each line includes the answer and an expected-source check. Read the actual claims against the cited passage, particularly for ownership, employment and metrics. The source check alone does not establish factual correctness.
4. Compare lexical, semantic and hybrid results locally with `Index().search(question, mode="keyword")`, `mode="semantic"` and `mode="hybrid"` from `assistant_app.retrieval`. Change a passage, rebuild, and observe when the correct source moves into the top three.
5. Rehearse provider failure using `CHAT_ENABLED=0` on the backend. Test a slow response, unavailable telemetry, invalid citation, and quota exhaustion before public launch.

## Understand measurements

The client attempts to record elapsed time after a successful response. Browser timing includes network and wake-up delay. Backend `first_after_start` labels the first chat seen by a process. It is a proxy for cold starts. Unsuccessful requests that never reach the process cannot appear in backend traces. Model latency is the duration of the complete provider call. Tool calls remain internal to the server. POST /api/chat/stream delivers answer text and progress using server-sent events. POST /api/chat returns one JSON response. Hosted Gemma calls disable thinking mode for short evidence-based answers, allow up to 45 seconds per provider call, and have a 75-second total agent deadline. The browser allows 180 seconds so a sleeping backend can wake before generation completes. These are upper bounds; use traces to measure actual latency.

The Langfuse generation includes the exact model, input and output counts if supplied, and estimated dollar value. For Gemma 4 the configured rates are $0.10/M input and $0.30/M output. A call using 3,000 input and 400 output tokens represents $0.00042 of inference. The request span totals all metered calls and separately counts attempted calls. When those counts differ, the total is partial. Billing and free-neuron usage come from the Cloudflare dashboard. Refresh rates against the model card when changing providers or pricing. No automatic retries are configured.

Structured JSON logs provide a second view and work without Langfuse. Export your Render runtime logs to a file, then generate a private HTML report:

```powershell
Get-Content runtime.jsonl | python ops/report.py | Set-Content -Encoding utf8 operations.html
```

The report groups latency, cost, tool calls, citations and outcomes by request ID. Investigate `operations_alert` events for provider quota errors or three provider/assistant failures within five minutes. Route those events through your log monitoring service for external notifications if desired. Failed browser-to-host connections and exporter failures require separate operator attention. Langfuse quota and hosting limits apply. Release checks should include viewing an actual remote trace.

## Publish and roll back

1. Enable GitHub Pages with GitHub Actions as the build source. In Render, create a Web Service from the portfolio repository. Select Docker, the release branch for the first verification, Frankfurt (near the Supabase database), Free compute, and /health as the health-check path. The repository's render.yaml records these settings. After merging the release, change the service's linked branch to main. Set Auto-Deploy to Off so GitHub Actions controls subsequent releases.
2. Add the database reader URI as DATABASE_URL in Render. Configure CF_ACCOUNT_ID, CF_API_TOKEN, LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY, and LANGFUSE_BASE_URL. Use SITE_ORIGINS=https://nihadk117.github.io. Set PORT=7860 to match the Docker command. Render supplies RENDER_GIT_COMMIT, which identifies the running release in readiness responses and traces. Leave PORTFOLIO_LOCAL_LLM unset for Gemma.
3. Set the GitHub repository variable PUBLIC_CHAT_API_URL to the Render HTTPS origin. Copy Render's secret Deploy Hook URL into the GitHub Actions secret RENDER_DEPLOY_HOOK_URL. The release workflow passes the tested commit to this hook, checks the running revision, and verifies a streamed and cited SQLite answer before publishing Pages. With the API URL empty, the workflow supports a static-only release. A configured API URL requires a successful backend job before Pages is published.
4. Keep the writer URI in the portfolio-knowledge GitHub environment secret PORTFOLIO_SYNC_DATABASE_URL. The sync workflow runs after successful main releases and daily at 6:17 a.m. India time. It can also be started manually after README merges. Reader and writer credentials stay out of browser builds and Git. Configure Langfuse before public launch and inspect a real remote trace.
5. Evaluate warm latency, wake-up behavior, actual memory consumption, citation support, complete inventory, mobile access, and rate limiting through Render's proxy. The Free service sleeps after 15 minutes of inactivity and takes about a minute to wake. Keep the embedding model cached in the built image. Measure Linux container memory against the selected plan before calling capacity verified.
6. For an incident set CHAT_ENABLED=0 in Render and inspect the request reference in logs. Revert the failing commit and release the revert, or use Render's available rollback controls to restore a known-good backend. A failed backend smoke test holds back Pages, although the backend may already have changed. Readiness checks configuration; a cited answer verifies more of the running system. Test database restore separately.

For routine checks run `python -m uv run python -m pytest -q`, `npm.cmd run build`, and, after `npx.cmd playwright install chromium`, `npm.cmd run test:browser`.

