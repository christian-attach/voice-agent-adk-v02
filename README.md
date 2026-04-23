# Voice Agent

Real-time bidirectional voice conversational agent powered by **Google ADK** + **Gemini Live API**, deployed on **Google Cloud Run**.

---

## Architecture overview

```
Browser (mic) ──PCM16 chunks──► WebSocket /ws ──► ADK Runner
                                                        │
                                                  Gemini Live API
                                                        │
Browser (speaker) ◄──PCM16 stream──────────────────────┘
```

Full details → [tech_docs.md](tech_docs.md)

---

## Prerequisites

| Tool                                                         | Min version |
| ------------------------------------------------------------ | ----------- |
| Python                                                       | 3.12        |
| Docker                                                       | 24          |
| Google Cloud SDK (`gcloud`)                                  | latest      |
| A Gemini API key **or** a GCP project with Vertex AI enabled | —           |

---

## Local setup

### 1. Clone & create virtual environment

```bash
# Linux / macOS
git clone <repo-url> voice-agent
cd voice-agent
python -m venv .venv
source .venv/bin/activate

# Windows (PowerShell)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure environment variables

```bash
cp .env.example .env
# Edit .env — set GOOGLE_API_KEY (simplest) or Vertex AI vars
```

### 4. Run the server

```bash
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8080 --reload
```

Open **http://localhost:8080** in Chrome or Edge (required for AudioWorklet + `getUserMedia`).

---

## Environment variables

| Variable                | Required | Default                     | Description                                     |
| ----------------------- | -------- | --------------------------- | ----------------------------------------------- |
| `GOOGLE_API_KEY`        | Yes\*    | —                           | Gemini API key. Not needed when using Vertex AI |
| `GOOGLE_CLOUD_PROJECT`  | Yes\*    | —                           | GCP project ID (Vertex AI only)                 |
| `GOOGLE_CLOUD_LOCATION` | No       | `us-central1`               | Vertex AI region                                |
| `ADK_BACKEND`           | No       | `gemini`                    | `gemini` or `vertex`                            |
| `AGENT_MODEL`           | No       | `gemini-2.0-flash-live-001` | Gemini model ID                                 |
| `DEFAULT_SYSTEM_PROMPT` | No       | built-in                    | Initial agent persona                           |
| `HOST`                  | No       | `0.0.0.0`                   | Bind address                                    |
| `PORT`                  | No       | `8080`                      | Bind port                                       |
| `LOG_LEVEL`             | No       | `info`                      | `debug` / `info` / `warning` / `error`          |
| `ALLOWED_ORIGINS`       | No       | `["*"]`                     | JSON array of allowed CORS origins              |

\*One of the two credential methods is required.

---

## Running with Docker

```bash
# Build
docker build -t voice-agent:local .

# Run (passing .env file)
docker run --rm -p 8080:8080 --env-file .env voice-agent:local
```

### docker-compose (development)

```bash
docker compose up voice-agent
```

### Run tests in Docker

```bash
docker compose --profile test up tests
```

---

## Running tests locally

```bash
pytest tests/ -v
```

---

## Deploying to Google Cloud Run

### 1. Authenticate

```bash
gcloud auth login
gcloud config set project YOUR_PROJECT_ID
```

### 2. Enable required APIs

```bash
gcloud services enable \
  run.googleapis.com \
  artifactregistry.googleapis.com \
  aiplatform.googleapis.com
```

### 3. Create Artifact Registry repository

```bash
gcloud artifacts repositories create voice-agent \
  --repository-format=docker \
  --location=us-central1
```

### 4. Build & push container

```bash
export REGION=us-central1
export PROJECT_ID=$(gcloud config get-value project)
export IMAGE="$REGION-docker.pkg.dev/$PROJECT_ID/voice-agent/voice-agent:latest"

gcloud builds submit --tag "$IMAGE"
```

### 5. Create a Service Account

```bash
gcloud iam service-accounts create voice-agent-sa \
  --display-name="Voice Agent Service Account"

# Grant Vertex AI / Gemini access
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:voice-agent-sa@$PROJECT_ID.iam.gserviceaccount.com" \
  --role="roles/aiplatform.user"
```

### 6. Deploy to Cloud Run

```bash
gcloud run deploy voice-agent \
  --image "$IMAGE" \
  --region "$REGION" \
  --platform managed \
  --allow-unauthenticated \
  --service-account "voice-agent-sa@$PROJECT_ID.iam.gserviceaccount.com" \
  --set-env-vars "ADK_BACKEND=vertex,GOOGLE_CLOUD_PROJECT=$PROJECT_ID,GOOGLE_CLOUD_LOCATION=$REGION" \
  --min-instances 1 \
  --max-instances 10 \
  --cpu 2 \
  --memory 2Gi \
  --timeout 3600 \
  --session-affinity
```

> **`--timeout 3600`** — Cloud Run terminates requests after 60 s by default.  
> **`--session-affinity`** — Keeps WebSocket connections on the same instance.  
> **`--min-instances 1`** — Eliminates cold-start latency for the first user.

### 7. Set the GOOGLE_API_KEY secret (alternative to Vertex AI)

```bash
# Create secret
echo -n "YOUR_API_KEY" | gcloud secrets create GOOGLE_API_KEY --data-file=-

# Grant access
gcloud secrets add-iam-policy-binding GOOGLE_API_KEY \
  --member="serviceAccount:voice-agent-sa@$PROJECT_ID.iam.gserviceaccount.com" \
  --role="roles/secretmanager.secretAccessor"

# Reference in deploy command:
# --set-secrets "GOOGLE_API_KEY=GOOGLE_API_KEY:latest"
```

---

## Project structure

```
voice-agent/
├── backend/
│   ├── agent/
│   │   ├── prompts.py          # Dynamic prompt management
│   │   └── voice_agent.py      # ADK Agent factory
│   ├── audio/
│   │   └── pipeline.py         # PCM utilities + AudioChunker
│   ├── transport/
│   │   └── websocket_handler.py # Per-session WebSocket pipeline
│   ├── config.py               # Pydantic-settings config
│   └── main.py                 # FastAPI app + routes
├── frontend/
│   ├── css/styles.css
│   ├── js/
│   │   ├── app.js              # Main orchestrator
│   │   ├── audio-capture.js    # Mic → PCM16 chunks
│   │   ├── audio-player.js     # PCM16 → speaker
│   │   ├── capture-processor.js # AudioWorklet (capture thread)
│   │   └── player-processor.js  # AudioWorklet (playback thread)
│   └── index.html
├── tests/
│   ├── test_audio_pipeline.py
│   ├── test_prompts.py
│   └── test_websocket.py
├── .env.example
├── .gitignore
├── docker-compose.yml
├── Dockerfile
├── functional_docs.md
├── README.md
├── requirements.txt
└── tech_docs.md
```
