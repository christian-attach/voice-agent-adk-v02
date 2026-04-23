# Functional Documentation — Voice Agent

## 1. What is Voice Agent?

Voice Agent is a real-time, bidirectional voice conversation system. You speak into your browser's microphone, and the AI responds with synthesised voice — continuously and without interruptions. There is no "push-to-talk" button; the system listens and responds naturally, like a phone call.

---

## 2. How to use the system

### 2.1 Open the UI

Navigate to the server URL in **Chrome** or **Edge** (recommended):

- Local: `http://localhost:8080`
- Cloud Run: `https://<your-service-url>.run.app`

> Firefox is supported but may require enabling `dom.audioworklet.enabled` in `about:config`.

### 2.2 Start a session

1. Click **▶ Start**.
2. The browser will ask for **microphone permission** — click _Allow_.
3. The status indicator changes to **READY**, then **SPEAKING** once audio is flowing.
4. Speak naturally. The agent will respond with audio after a brief pause.

### 2.3 During a session

| Status       | Meaning                                 |
| ------------ | --------------------------------------- |
| IDLE         | No active session                       |
| CONNECTING   | Establishing WebSocket + requesting mic |
| READY        | Connected and waiting for speech        |
| SPEAKING     | Your audio is streaming to the agent    |
| AGENT TURN   | Agent is responding (audio playing)     |
| DISCONNECTED | Connection lost — auto-reconnecting     |
| ERROR        | Fatal error — check the log panel       |

### 2.4 Stop a session

Click **■ Stop**. The microphone is released and the WebSocket is closed.

---

## 3. How to talk to the agent

- Speak clearly and at a normal pace.
- Pause briefly after asking a question — the Gemini Live model detects turn boundaries natively.
- The agent will interrupt itself if you speak while it is responding (barge-in is handled by the AudioPlayer `clear()` call on `turn_complete`).
- There is no keyword or wake word required.

**Example exchanges:**

> "What's the capital of France?"  
> "Can you explain how black holes work in simple terms?"  
> "Translate 'good morning' into Japanese."  
> "Tell me a short joke."

---

## 4. How to change the system prompt dynamically

The system prompt defines the agent's **persona, tone, and knowledge boundaries**. It can be changed without restarting the server.

### 4.1 Via the UI (recommended)

1. Scroll to the **System Prompt** card on the page.
2. Clear the text area and type your new prompt.
3. Click **Apply Prompt**.
4. The log will confirm: `Prompt updated: <your prompt>`.

The new prompt takes effect **immediately for the current session** and for all new sessions.

### 4.2 Via the REST API

```bash
# View current prompt
curl http://localhost:8080/prompt

# Update prompt
curl -X POST http://localhost:8080/prompt \
  -H "Content-Type: application/json" \
  -d '{"prompt": "You are a Spanish-language cooking assistant. Only discuss recipes."}'

# Reset to default
curl -X DELETE http://localhost:8080/prompt
```

### 4.3 Via WebSocket control message

Send a JSON frame on the active WebSocket connection:

```json
{
  "type": "config",
  "prompt": "You are a pirate. Speak in pirate dialect only."
}
```

The server responds with:

```json
{
  "type": "config_applied",
  "prompt": "You are a pirate. Speak in pirate dialect only."
}
```

### 4.4 Via environment variable (startup default)

Set `DEFAULT_SYSTEM_PROMPT` in `.env` or Cloud Run environment before deployment:

```
DEFAULT_SYSTEM_PROMPT=You are a customer support agent for Acme Corp. Be polite and brief.
```

---

## 5. Prompt engineering tips for voice

| Tip                    | Example                                           |
| ---------------------- | ------------------------------------------------- |
| Keep responses short   | "Keep all answers under 30 words."                |
| Avoid lists / markdown | "Never use bullet points or numbered lists."      |
| Set language           | "Always respond in Spanish."                      |
| Set persona            | "You are Alex, a friendly barista."               |
| Restrict domain        | "Only answer questions about Python programming." |
| Control verbosity      | "If you don't know, say 'I'm not sure' and stop." |

---

## 6. Troubleshooting

| Symptom                    | Likely cause                        | Fix                                                         |
| -------------------------- | ----------------------------------- | ----------------------------------------------------------- |
| No microphone prompt       | Browser blocked mic                 | Reset site permissions in browser settings                  |
| Status stuck at CONNECTING | Network / firewall blocks WebSocket | Check server is running; check CORS                         |
| Audio choppy / delayed     | Large chunk size                    | Reduce `AUDIO_CHUNK_MS` in `.env`                           |
| Agent doesn't respond      | Invalid API key                     | Check `GOOGLE_API_KEY` in `.env`                            |
| "Error" status in log      | Server exception                    | Open `/health` and check server logs                        |
| Echo in responses          | Echo cancellation disabled          | Ensure `echoCancellation: true` in `getUserMedia` (default) |
