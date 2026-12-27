# Deploying AI Knowledge Radar (free: Render + MongoDB Atlas)

One free web service serves everything: the FastAPI backend **and** the built React app
(same origin, no CORS to configure). Data lives in a free MongoDB Atlas M0 cluster.
A GitHub Actions cron collects fresh items every hour.

```
 Testers' browser ──► Render free web service (Docker: FastAPI + React dist)
                              │  MONGODB_URI
                              ▼
                       MongoDB Atlas M0 (free, 512 MB)
 GitHub Actions cron ──► POST /api/v1/pipeline/run  (hourly, X-Pipeline-Token)
```

Everything below is free tier. No card is required for Atlas M0 or GitHub; Render's free
web service does not need a card either (a card may be requested for account verification).

## What you need (≈ 20 minutes, once)

| Account | Used for | Cost |
| --- | --- | --- |
| MongoDB Atlas | database | free (M0) |
| Render | hosts the app | free web service |
| GitHub | repo + scheduled collection | free |
| Groq (optional) | real LLM summaries and chat | free tier |

Without a Groq key the app still works end to end with the **mock LLM** (canned summaries).
That is enough for people to click around and test the flow.

## 1. MongoDB Atlas (M0)

1. Sign up at <https://www.mongodb.com/cloud/atlas/register> and create a project.
2. **Create a cluster** → choose **M0 (Free)**. Provider/region: pick one close to your
   Render region (e.g. Render *Oregon* → AWS `us-west-2`; Render *Frankfurt* → AWS
   `eu-central-1`). Create it.
3. **Database Access** → *Add New Database User* → authentication *Password*. Choose a
   username and a password (use letters and digits only, or URL-encode special characters
   later). Role: *Read and write to any database* (or restrict to `ai_knowledge_radar`).
4. **Network Access** → *Add IP Address* → **Allow access from anywhere** (`0.0.0.0/0`).
   Render's free tier has no fixed outbound IPs, so an allow-list is not possible.
   The user's password protects the database; do not reuse a password.
5. **Database** → *Connect* on your cluster → *Drivers* → copy the connection string:

   ```
   mongodb+srv://<user>:<password>@cluster0.xxxxx.mongodb.net/?retryWrites=true&w=majority
   ```

   Replace `<user>` and `<password>`. This is your `MONGODB_URI`. The database
   (`ai_knowledge_radar`) and its collections are created automatically on first start.

## 2. Render (web service)

The repo is private, so Render needs permission to read it: in Render go to
*Account Settings → GitHub* and install the Render GitHub App on this repository.

### Option A: Blueprint (recommended)

1. Render dashboard → **New → Blueprint** → pick this repo and the branch to deploy
   (`main` once merged).
2. Render reads [`render.yaml`](render.yaml) and asks for the secret values:

   | Variable | Value |
   | --- | --- |
   | `MONGODB_URI` | the Atlas connection string from step 1 |
   | `PIPELINE_TOKEN` | a long random secret, e.g. output of `openssl rand -hex 32` (keep a copy, you need it in step 3) |
   | `GROQ_API_KEY` | optional now, see step 4 |
   | `HF_TOKEN` | optional (HF router fallback; higher Hugging Face Hub limits) |
   | `GITHUB_TOKEN` | optional (raises GitHub search limits; read-only, no scopes) |

3. **Apply**. The first build takes a few minutes (it builds the frontend and the Python
   image). When the deploy is *Live*, open the `https://<name>.onrender.com` URL.

### Option B: manual Web Service

*New → Web Service* → pick the repo → **Language: Docker** → *Instance type: Free* →
*Health Check Path*: `/health` → add the same environment variables as in
[`render.yaml`](render.yaml) (at least `MONGODB_URI`, `PIPELINE_TOKEN`,
`TRUST_PROXY_HEADERS=true`).

### Check it

- `https://<name>.onrender.com/health` returns `{"status":"ok", ...}`.
- `https://<name>.onrender.com/` shows the app (empty feed until the first collection).
- `https://<name>.onrender.com/docs` is the API reference.

## 3. Scheduled collection (GitHub Actions)

A free Render service sleeps after ~15 minutes without traffic, so the in-process
scheduler (`SCHEDULER_ENABLED`) cannot be relied on. Instead
[`.github/workflows/collect.yml`](.github/workflows/collect.yml) calls the pipeline
endpoint hourly. It first wakes the service (cold start takes ~50-60 s), then collects.

In the GitHub repo: **Settings → Secrets and variables → Actions → New repository secret**

| Secret | Value |
| --- | --- |
| `APP_URL` | `https://<name>.onrender.com` (no trailing path) |
| `PIPELINE_TOKEN` | exactly the same value you set on Render |

Then **Actions → Collect sources → Run workflow** to fill the feed right away. Without
the secrets the workflow skips itself with a notice instead of failing.

### What a run does

1. **Wake**: polls `/health` (up to ~2 min) until the sleeping service answers.
2. **Collect**: `POST /api/v1/pipeline/run`. Fast sources (Hacker News, lab blogs, ...) are
   collected every run; slow ones (arXiv, HF daily papers, GitHub search, HF trending) only
   every 3 hours (`SOURCE_MIN_INTERVAL_MINUTES`). The run page shows a per-source table.
   *Run workflow → force* collects everything.
3. **Record**: the run is stored in MongoDB (kept 60 days). `/health` shows `last_ingest`
   (how long ago, how many new items) and `GET /api/v1/ops/runs` (header
   `X-Pipeline-Token`) lists recent runs with per-source results and errors.

Notes: scheduled workflows run from the default branch only. Each run uses 1-3 billed
minutes; hourly stays inside the 2,000 free minutes/month of a private repo. If you
want to be safer, change the cron to every 2-3 hours.

## 4. Real LLM summaries (optional, free)

1. Create a key at <https://console.groq.com/keys>.
2. In Render → *Environment*: set `GROQ_API_KEY`, and change `USE_MOCK_LLM` to `false`.
   (`render.yaml` already sets `LLM_PROVIDER=groq` and `LLM_FALLBACK_PROVIDER=hf_router`.)
3. Save; Render redeploys. `/health` now shows `llm_provider: groq`.

Why Groq first: free Hugging Face accounts have no Inference Providers credits, so the HF
router would fail. Add `HF_TOKEN` only if your HF account has credits. Spend guards stay
on: per-IP rate limits on chat and summaries (`CHAT_RATE_LIMIT_*`, `SUMMARY_RATE_LIMIT_PER_MINUTE`),
and `/api/v1/ops/usage` (needs `X-Pipeline-Token`) shows token counts and cost estimates.

## How testers use it

Share the Render URL. No install, no local setup. Expect:

- **First load after idle takes ~50-60 s** (free tier cold start). Later requests are fast.
  Open the URL a minute before a demo to wake it.
- Testers register or log in first. The feed, search, summaries and chat need that session.
- The feed shows the latest collected items; open one for the plain-language summary
  (generated on first open, then cached) and use the chat box to ask about the post.
- Rate limits apply per IP and per account, so one tester cannot burn the shared free LLM quota.

## Configuration reference (deployment-related)

| Variable | Default | Purpose |
| --- | --- | --- |
| `PORT` | `8000` | Port uvicorn listens on (Render sets it) |
| `MONGODB_URI` / `MONGODB_DB` | local mongo / `ai_knowledge_radar` | Database |
| `FRONTEND_DIST_DIR` | auto (`frontend/dist`) | Built frontend to serve; the Docker image sets it. No dist = API only |
| `CORS_ORIGINS` | localhost dev origins | Comma-separated origins. Only needed if the frontend is hosted on a different origin |
| `PIPELINE_TOKEN` | empty (open) | Protects `POST /api/v1/pipeline/run` and `GET /api/v1/ops/usage`. **Always set in production** |
| `APP_ENV` | `dev` | `production` on Render. Refuses the public JWT default and requires Secure cookies |
| `JWT_SECRET` | local placeholder | Long random value. Render generates it. Required in production |
| `SESSION_COOKIE_SECURE` | `false` | `true` on HTTPS (Render) so auth cookies are Secure |
| `TRUST_PROXY_HEADERS` | `false` | `true` behind Render's proxy so rate limits and Origin checks use the forwarded client IP / scheme |
| `USE_MOCK_LLM`, `LLM_PROVIDER`, `LLM_FALLBACK_PROVIDER` | `true`, `mock`, `groq` | LLM selection; first provider with a key wins, the other is the fallback |
| `VITE_API_URL` | unset | Build-time. Unset in production builds = same-origin API. Only set it to point the UI at a separately hosted API |

## Run the production image locally

```bash
docker compose up -d                      # local MongoDB
docker build -t ai-knowledge-radar .
docker run --rm -p 8000:8000 --add-host=host.docker.internal:host-gateway \
  -e MONGODB_URI=mongodb://host.docker.internal:27017 \
  -e PIPELINE_TOKEN=dev-token ai-knowledge-radar
# open http://localhost:8000
curl -X POST -H "X-Pipeline-Token: dev-token" http://localhost:8000/api/v1/pipeline/run
```

## Troubleshooting

- **Deploy fails at start / `ServerSelectionTimeoutError`**: wrong `MONGODB_URI`, password
  not URL-encoded, or Atlas *Network Access* does not allow `0.0.0.0/0`.
- **Collect workflow says 401**: `PIPELINE_TOKEN` differs between GitHub and Render.
- **Collect workflow says the service did not become healthy**: first check Render logs;
  a cold start normally finishes within a minute.
- **Summaries look canned ("mock")**: `USE_MOCK_LLM` is still `true` or no key is set;
  `/health` shows the active provider.
- **Free-tier limits**: Render free instances have 512 MB RAM and ~750 instance hours a
  month; Atlas M0 has 512 MB storage. Both are plenty for a demo-size feed.
