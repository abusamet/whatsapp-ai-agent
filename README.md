# whatsapp-ai-agent

An open-source WhatsApp AI customer-support agent. It automatically
answers customer messages and handles their queries — text and voice
notes — in the style of an ElevenLabs conversational agent.

- **Text replies** from a FAQ knowledge base first, then an optional LLM
  (any OpenAI-compatible chat API). FAQ answers work with no LLM key.
- **Voice notes**: incoming voice notes are transcribed with ElevenLabs
  Scribe, and replies are sent back as voice notes with ElevenLabs
  text-to-speech.
- **Human handoff**: a customer who asks for an agent/human (English or
  Bangla) pauses auto-replies for that chat until a human takes over or
  the customer types `resume`.
- **Business hours + greeting**, per-customer conversation memory,
  rate limiting, structured logging, and webhook signature verification.
- **Two channels**: WhatsApp Cloud API (Meta, default) or Twilio
  WhatsApp (`CHANNEL=twilio`).

This is an original project. It is **not** ElevenLabs — it works *with*
ElevenLabs' public APIs (TTS + Scribe, and optionally Conversational
AI). No ElevenLabs text, branding, or trademarks are copied here.

## How it works

```
Customer ──WhatsApp──> Meta Cloud API ──webhook──> FastAPI app
                                                    │
                                        ┌───────────┼────────────┐
                                        │ FAQ match │ LLM answer │
                                        │ (no key)  │ (optional) │
                                        └───────────┴────────────┘
                                                    │
                              text reply ◄── WhatsApp Cloud API
                              voice reply ◄── ElevenLabs TTS (+ ffmpeg)
```

Incoming voice note flow: WhatsApp audio → download → ElevenLabs Scribe
→ text → same answering pipeline → text reply + voice-note reply.

## Quick start

### 1. Get the keys

| Key | Where to get it |
| --- | --- |
| `WHATSAPP_TOKEN` + `WHATSAPP_PHONE_NUMBER_ID` | Meta App Dashboard → WhatsApp → API Setup (use the test number first, then your own business number) |
| `WHATSAPP_APP_SECRET` | Meta App Dashboard → Settings → Basic → App Secret |
| `VERIFY_TOKEN` | Any random string you invent — you type the same one into the Meta dashboard |
| `ELEVENLABS_API_KEY` | [elevenlabs.io](https://elevenlabs.io) → Profile → API Keys |
| `OPENAI_API_KEY` (optional) | Your LLM provider (OpenAI, Groq, OpenRouter, …) — skip it and FAQ answers still work |

### 2. Configure

```bash
cp .env.example .env
# edit .env and fill in your keys
```

### 3. Run

```bash
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Or with Docker (ffmpeg is included in the image, so voice-note
conversion works out of the box):

```bash
docker compose up --build
```

### 4. Connect the webhook

Your server needs a public HTTPS URL (Railway/Render give you one, or
use `ngrok` locally). In the Meta App Dashboard → WhatsApp →
Configuration:

1. **Callback URL**: `https://<your-domain>/webhook`
2. **Verify token**: the same `VERIFY_TOKEN` from your `.env`
3. Click **Verify and save** — Meta sends a `GET` with `hub.challenge`;
   this app echoes it back.
4. Subscribe to the **`messages`** webhook field — verification alone
   delivers nothing.

Then message your WhatsApp business number. The first message gets the
greeting; FAQ questions are answered from `data/faq.json`.

## Deploy to Railway / Render

1. Push this repo to GitHub and import it in Railway (or Render).
2. Set the environment variables from `.env.example` in the service
   settings. Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   (Railway/Render set `$PORT` for you — add `--port $PORT`).
3. Copy the public URL Railway/Render gives you and register it as the
   webhook callback URL in Meta (step 4 above).
4. Done — no database, no extra services. Conversation memory is a local
   JSON file (`data/conversations.json`); on Railway/Render it resets on
   redeploy unless you attach a volume.

## Make it yours

### Add FAQs

Edit `data/faq.json` — one entry per question:

```json
{
  "id": "delivery",
  "question": "How long does delivery take?",
  "keywords": ["delivery", "shipping", "ডেলিভারি"],
  "answer": "Delivery inside Dhaka takes 1-2 days..."
}
```

`keywords` help the matcher; include Bangla spellings for Bangla
customers. Restart the server after editing (or set `FAQ_MATCH_THRESHOLD`
in `.env` to tune how strict matching is).

### Change the business details

`BUSINESS_NAME`, `BUSINESS_DESCRIPTION`, `GREETING_MESSAGE`,
`BUSINESS_HOURS_*` in `.env`. Outside business hours the agent sends
the `OUTSIDE_HOURS_MESSAGE` instead of answering.

### Pick a voice

Set `ELEVENLABS_VOICE_ID` to any voice id from your ElevenLabs account
(clone your own, or pick one from the Voice Library). The default is
ElevenLabs' public sample voice "Rachel"
(`21m00Tcm4TlvDq8ikWAM`). `ELEVENLABS_TTS_MODEL` defaults to
`eleven_flash_v2_5` (low latency).

### Connect your own ElevenLabs Conversational AI agent (optional)

This repo uses ElevenLabs' TTS + Scribe REST APIs directly, which is
enough for text and voice-note replies. If you want a full ElevenLabs
Conversational AI agent (real-time voice, built-in LLM, tools):

1. Create the agent at [elevenlabs.io](https://elevenlabs.io) → Agents →
   Create Agent, and copy its Agent ID.
2. Set `ELEVENLABS_AGENT_ID` in `.env`.
3. The live voice path is documented in `docs/API_REFERENCE.md`:
   get a signed URL with
   `GET /v1/convai/conversation/get-signed-url?agent_id=<id>`, then open
   `wss://api.elevenlabs.io/v1/convai/conversation?agent_id=<id>`.
   Wiring a real-time WebSocket session into the WhatsApp flow is an
   open extension — the REST pieces in this repo are the foundation.

### Use Twilio instead of the Cloud API

Set `CHANNEL=twilio` and fill in `TWILIO_ACCOUNT_SID`,
`TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_FROM`. Point your Twilio WhatsApp
number's incoming-message webhook at `https://<your-domain>/webhook/twilio`.
Note: Twilio fetches media from a public URL, so voice-note replies
need a publicly hosted audio file — the Cloud API path (upload by media
id) is the default for a reason.

## Admin endpoints

Set `ADMIN_TOKEN` in `.env`, then:

```bash
# Resume auto-replies for a paused chat
curl -X POST https://<your-domain>/admin/resume \
  -H "X-Admin-Token: $ADMIN_TOKEN" \
  -d '{"wa_id": "+8801XXXXXXXXX"}'

# List handoffs waiting for a human
curl https://<your-domain>/admin/handoffs \
  -H "X-Admin-Token: $ADMIN_TOKEN"
```

Handoffs are also appended to `data/handoffs.jsonl`.

## API facts & sources

Every endpoint, field, and auth scheme used here is listed with its
source in [`docs/API_REFERENCE.md`](docs/API_REFERENCE.md) — WhatsApp
Cloud API, ElevenLabs (TTS/Scribe/Conversational AI), Twilio, and the
OpenAI-compatible chat protocol.

## Tests

```bash
pip install -r requirements.txt
pytest
```

Covers the FAQ matcher, webhook verification + signature checks,
handoff keywords and pause/resume state, and rate limiting. Live API
calls (WhatsApp, ElevenLabs, LLM) are **not** tested — they need your
own keys; see "Connect the webhook" above to verify end to end.

## Limits you should know

- WhatsApp only allows free-form replies within **24 hours** of the
  customer's last message; outside that window only approved template
  messages work (this repo does not send templates yet).
- Voice-note replies need **ffmpeg** for MP3 → OGG/Opus conversion
  (included in the Docker image). Without it, replies are sent as
  regular MP3 audio attachments.
- Conversation memory is a local JSON file — fine for a small business,
  not a database. Swap `app/memory.py` for Redis/Postgres if you grow.
- Meta retries webhooks for up to 7 days; the agent dedupes by message
  id, but the LLM/FAQ answer is recomputed per unique message.

## License

MIT — see [LICENSE](LICENSE).
