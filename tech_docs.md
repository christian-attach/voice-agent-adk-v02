# Technical Documentation — Voice Agent

## 1. Architecture

### 1.1 Component diagram

```
┌──────────────────────────────────────────────────────────────┐
│                         Browser                              │
│                                                              │
│  Microphone                                                  │
│      │                                                       │
│  MediaStream API (16 kHz, mono, PCM)                         │
│      │                                                       │
│  AudioContext (16 kHz)                                       │
│      │                                                       │
│  [AudioWorklet: capture-processor]  ← Float32 render quanta  │
│      │ Int16 ArrayBuffer (transferable, zero-copy)           │
│  WsClient.sendAudio()                                        │
│      │                         ▲                             │
│      │  WebSocket (Binary)     │ WebSocket (Binary)          │
│      │  PCM16 chunks →         │ ← PCM16 chunks              │
└──────┼─────────────────────────┼────────────────────────────-┘
       │                         │
       ▼ WS /ws                  │
┌──────────────────────────────────────────────────────────────┐
│                      FastAPI Backend                         │
│                                                              │
│  VoiceWebSocketHandler                                       │
│  ┌────────────────────┐  ┌──────────────────────────────┐    │
│  │   _input_loop      │  │   _output_loop               │    │
│  │                    │  │                              │    │
│  │  receive WS frame  │  │  async for event in          │    │
│  │      │             │  │  runner.run_live(...)         │    │
│  │  AudioChunker      │  │      │                       │    │
│  │      │             │  │  inline_data.data (PCM16)    │    │
│  │  LiveRequestQueue  │  │      │                       │    │
│  │  .send_realtime()  │  │  ws.send_bytes()             │    │
│  └────────────────────┘  └──────────────────────────────┘    │
│                │                    ▲                         │
└────────────────┼────────────────────┼─────────────────────────┘
                 │                    │
                 ▼                    │
       ┌─────────────────────────────────────┐
       │          Google ADK Runner          │
       │                                     │
       │  InMemorySessionService             │
       │  (per-session conversation history) │
       │                                     │
       │  Agent (Gemini Live API)            │
       │  ┌──────────────────────────┐       │
       │  │  model: gemini-2.0-flash │       │
       │  │  -live-001               │       │
       │  │  response_modality: AUDIO│       │
       │  └──────────────────────────┘       │
       │           │          ▲              │
       └───────────┼──────────┼──────────────┘
                   │          │
                   ▼          │
          ┌─────────────────────────┐
          │  Gemini Live API        │
          │  (Google AI / Vertex AI)│
          │                         │
          │  • Native STT           │
          │  • LLM (Flash)          │
          │  • Native TTS           │
          └─────────────────────────┘
```

### 1.2 Protocol choice: WebSockets vs WebRTC

| Criterion               | WebSockets                             | WebRTC                            |
| ----------------------- | -------------------------------------- | --------------------------------- |
| Latency                 | ~30–80 ms                              | ~10–40 ms                         |
| Complexity              | Low                                    | High (signalling, STUN/TURN, ICE) |
| Server involvement      | Full duplex HTTP upgrade               | Peer-to-peer optional             |
| Cloud Run compatibility | Native                                 | Requires TURN relay               |
| Browser support         | Universal                              | Universal but config-heavy        |
| Echo cancellation       | App-layer (`getUserMedia` constraints) | Built-in                          |

**Decision: WebSockets.** The marginal latency advantage of WebRTC (~30 ms) is erased by the end-to-end Gemini API round-trip (~100–250 ms). WebSockets are simpler, fully supported on Cloud Run (HTTP/2 with `--timeout` override), and avoid the operational overhead of a STUN/TURN infrastructure.

---

## 2. Detailed audio flow

```
Mic → getUserMedia (echoCancellation, noiseSuppression)
    → AudioContext (16 000 Hz, mono)
    → CaptureProcessor (AudioWorklet)
       • 128-sample render quanta accumulated into 4000-sample buffers (250 ms)
       • Float32 → Int16 (PCM16) in-place conversion
       • Transferable ArrayBuffer posted to main thread (zero-copy)
    → WsClient.sendAudio()
       • Binary WebSocket frame
    → VoiceWebSocketHandler._handle_audio_in()
       • AudioChunker validates & buffers to exactly INPUT_CHUNK_BYTES
       • LiveRequestQueue.send_realtime(Blob mime="audio/pcm;rate=16000")
    → Gemini Live API (bidirectional gRPC stream inside ADK)
       • STT (native, streaming, partial transcripts internal)
       • LLM (Flash, low-latency, streaming generation)
       • TTS (native, AUDIO modality, 24 kHz PCM output)
    → ADK event: server_content.model_turn.parts[].inline_data.data
    → VoiceWebSocketHandler._handle_adk_event()
       • ws.send_bytes(pcm16_bytes) — raw binary frame
    → WsClient 'audio' event
    → AudioPlayer.enqueue(ArrayBuffer)
       • Transferable copy posted to PlayerProcessor (AudioWorklet)
    → PlayerProcessor
       • PCM16 → Float32 in-place
       • Drains queue into output channel on each render quantum
    → AudioContext (24 000 Hz) → speakers
```

**End-to-end perceptual latency breakdown (target < 300 ms):**

| Segment                  | Typical              |
| ------------------------ | -------------------- |
| Mic → AudioWorklet chunk | ~250 ms (chunk size) |
| WS transmit (LAN)        | ~1 ms                |
| ADK → Gemini (TTFT)      | ~100–200 ms          |
| First audio frame back   | ~10 ms               |
| AudioWorklet → speaker   | ~5–10 ms             |
| **Total (first word)**   | **~366–461 ms raw**  |

> The 250 ms capture chunk is the largest single contributor. Reducing `AUDIO_CHUNK_MS` to 100 ms drops the total to ≈ 220 ms at the cost of slightly higher CPU and network overhead — tune per deployment.

---

## 3. Encoding

| Direction       | Format   | Sample rate | Bit depth | Channels |
| --------------- | -------- | ----------- | --------- | -------- |
| Client → Server | PCM16 LE | 16 000 Hz   | 16-bit    | Mono     |
| Server → Client | PCM16 LE | 24 000 Hz   | 16-bit    | Mono     |

No codec (Opus, etc.) is applied. The Gemini Live API natively accepts and produces raw PCM, avoiding a transcoding layer and its associated latency.

---

## 4. Backpressure & buffering

- **`AudioChunker`** buffers partial PCM frames server-side and only forwards complete chunks. This prevents ADK from receiving torn frames.
- **`PlayerProcessor`** drains its queue on every 128-sample render quantum. An empty queue outputs silence rather than repeating the last sample (no "frozen" artefact).
- **WebSocket flow control**: The browser's WebSocket API provides implicit TCP-level backpressure. For production workloads with slow clients, consider checking `ws.bufferedAmount` before every `sendAudio()` call.

---

## 5. Reconnection strategy

`WsClient` implements exponential backoff with jitter:

```
delay = min(baseDelay × 2^retryCount, maxDelay)
default: 500ms → 1s → 2s → 4s → 8s → 16s (capped)
maxRetries: 10
```

On reconnection the frontend re-establishes the audio pipeline transparently. A new ADK session is created server-side (conversation context resets). For persistent context across reconnects, replace `InMemorySessionService` with `VertexAiSessionService` (Cloud Spanner-backed).

---

## 6. Google ADK integration

### Runner lifecycle

```python
runner = Runner(
    agent=Agent(model="gemini-2.0-flash-live-001", ...),
    app_name="voice_agent",
    session_service=InMemorySessionService(),
)
```

The `Runner` is a module-level singleton — it is shared across all WebSocket sessions. Each session gets its own `InMemorySessionService` session object, which holds the conversation history for that user.

### Live streaming

`runner.run_live(session, live_request_queue)` returns an async generator that:

1. Opens a bidirectional gRPC stream to the Gemini Live API.
2. Forwards audio blobs from `live_request_queue` to the model.
3. Yields `LiveServerMessage` events back to the caller.

The session's conversation history is automatically managed by ADK.

### Event handling

```python
# Relevant fields on each event:
event.server_content.model_turn.parts[i].inline_data.data  # PCM16 bytes
event.server_content.turn_complete                          # bool
```

---

## 7. Security

- API credentials are **never** embedded in source code. They are injected at runtime via environment variables or Secret Manager.
- The container runs as **non-root** (UID 10001).
- CORS is restricted in production (`ALLOWED_ORIGINS` env var).
- Cloud Run service accounts follow the **least-privilege** principle — only `roles/aiplatform.user` is granted.
- WebSocket messages from clients are validated (binary = audio only, text = JSON control only). Unknown control message types are logged and discarded.

---

## 8. Scalability

Cloud Run auto-scales from 1 to N instances based on concurrent WebSocket connections. Each instance handles many concurrent sessions via Python `asyncio`. Persistent conversation state is stored in `InMemorySessionService` per instance — for stateful horizontal scaling, migrate to `VertexAiSessionService`.

Key Cloud Run flags:

- `--min-instances 1` — eliminates cold-start penalty
- `--session-affinity` — pins a WebSocket client to the same instance
- `--timeout 3600` — allows long-lived connections
- `--cpu 2 --memory 2Gi` — adequate for ~50 concurrent sessions per instance
