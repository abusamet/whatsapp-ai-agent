# API reference — researched facts

Everything this repo relies on, verified from live documentation on
8 December 2026. Endpoints, field names, and auth schemes below are the
ones used in the code. Anything marked **untested** was not exercised
against a live account (no credentials exist for this repo by design).

## WhatsApp Cloud API (Meta) — primary channel

Sources:
- Meta for Developers, WhatsApp Business Platform docs:
  <https://developers.facebook.com/docs/whatsapp>
- WhatsApp Cloud API reference:
  <https://developers.facebook.com/docs/whatsapp/cloud-api>
- Webhooks reference:
  <https://developers.facebook.com/docs/whatsapp/cloud-api/webhooks>

Verified facts:

| Fact | Value |
| --- | --- |
| Base URL | `https://graph.facebook.com/<version>` (code pins `v21.0`, overridable via `WHATSAPP_API_VERSION`) |
| Auth | `Authorization: Bearer <access token>` |
| Send a message | `POST /{phone-number-id}/messages` — JSON `{"messaging_product": "whatsapp", "to": ..., "type": "text", "text": {"body": ...}}` |
| Text limit | 4096 characters |
| Upload media | `POST /{phone-number-id}/media` (multipart form, `file` field) |
| Download media | `GET /{media-id}` returns a temporary `url`; download it with the same bearer token |
| Webhook verification | Meta sends `GET ?hub.mode=subscribe&hub.verify_token=<token>&hub.challenge=<value>`; reply HTTP 200 with the challenge as plain text when the token matches, otherwise 403 |
| Webhook signature | Header `X-Hub-Signature-256: sha256=<HMAC-SHA256 of the raw body, keyed with the App Secret>`; compare in constant time |
| Incoming envelope | `{"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages", "value": {...}}]}]}`; subscribe to the `messages` field |
| Incoming text | `value.messages[].type == "text"`, body at `text.body`; sender at `from` (wa_id); profile name at `contacts[].profile.name` |
| Incoming voice note | `value.messages[].type == "audio"`, media id at `audio.id`, `audio.voice == true` |
| Sending a voice note | `type: "audio"` with an OGG/Opus mono file (max 16 MB); other audio formats arrive as regular audio attachments |
| Delivery statuses | `value.statuses[]` (`sent` → `delivered` → `read` / `failed`) |
| 24-hour window | Free-form messages only within 24h of the customer's last message; outside it, only approved template messages |
| Retry behaviour | Meta retries failed webhook deliveries for up to 7 days and may send duplicates — handlers must be idempotent (this repo dedupes by message id) |
| Rate limit | ~80 messages/second |
| Webhook response | Answer 200 fast (within ~5 seconds); process slowly in the background |

## ElevenLabs — voice (TTS + Scribe + Conversational AI)

Sources:
- ElevenLabs API reference: <https://elevenlabs.io/docs/api-reference>
- ElevenLabs Conversational AI docs:
  <https://elevenlabs.io/docs/conversational-ai/overview>
- ElevenLabs WebSocket docs:
  <https://elevenlabs.io/docs/conversational-ai/api-reference>

Verified facts:

| Fact | Value |
| --- | --- |
| Base URL | `https://api.elevenlabs.io` |
| Auth | Header `xi-api-key: <key>` on every request |
| Text-to-speech | `POST /v1/text-to-speech/{voice_id}` — JSON `{"text": ..., "model_id": ...}`, `output_format` query param (default `mp3_44100_128`); returns binary audio |
| TTS models | `eleven_flash_v2_5` (low latency, used as default), `eleven_multilingual_v2`, `eleven_v3` |
| Speech-to-text (Scribe) | `POST /v1/speech-to-text` — `multipart/form-data` with `model_id` (`scribe_v2`; `scribe_v1` was deprecated Aug 2026) and `file`; response JSON has `text` and `language_code` |
| Conversational AI — create agent | `POST /v1/convai/agents/create` — body `{"name": ..., "conversation_config": {...}}` |
| Conversational AI — signed URL | `GET /v1/convai/conversation/get-signed-url?agent_id=<id>` (API key required; returns a 15-minute `signed_url`) |
| Conversational AI — WebSocket | `wss://api.elevenlabs.io/v1/convai/conversation?agent_id=<id>`; audio is PCM16 base64 at 16 kHz; events include `user_transcript`, `agent_response`, `audio` |
| Conversations | `GET /v1/convai/conversations` (list), `GET /v1/convai/conversations/{conversation_id}` (details + transcript) |
| Python SDK | `elevenlabs` package (`pip install elevenlabs`); this repo uses raw HTTP instead, so there is no SDK dependency |

**Untested:** the Conversational AI WebSocket path and agent creation
were verified from documentation only. This repo uses ElevenLabs'
TTS + Scribe REST APIs directly (fully wired); the ConvAI agent id
(`ELEVENLABS_AGENT_ID`) is accepted in config and documented in the
README as an optional next step, not yet wired to a live conversation.

## Twilio WhatsApp — alternative channel

Sources:
- Twilio docs, "Getting Started with Twilio for WhatsApp":
  <https://support.twilio.com/hc/en-us/articles/360007721954-Getting-Started-with-Twilio-for-WhatsApp>
- Twilio WhatsApp quickstart (Python):
  <https://www.twilio.com/docs/whatsapp/quickstart/python>

Verified facts:

| Fact | Value |
| --- | --- |
| Send a message | `POST https://api.twilio.com/2010-04-01/Accounts/{AccountSid}/Messages.json` with HTTP Basic auth (SID + Auth Token) and form fields `From=whatsapp:+<sender>`, `To=whatsapp:+<recipient>`, `Body=<text>` |
| Media | `MediaUrl` form field (Twilio fetches the URL itself — audio must be publicly hosted) |
| Incoming messages | Form-encoded POST to your Twilio webhook: `From`, `To`, `Body`, `MediaUrl0`, `MediaContentType0` |
| Session window | Same 24-hour rule as the Cloud API; templates outside it |
| Sandbox | Twilio's WhatsApp sandbox is for testing only; production needs a registered WhatsApp sender |

## LLM — OpenAI-compatible chat API

- `POST {base_url}/chat/completions` with `{"model": ..., "messages":
  [{"role": "system"|"user"|"assistant", "content": ...}], "temperature": ...}`.
  The default base URL is `https://api.openai.com/v1`; any compatible
  provider (Groq, OpenRouter, a local server) works by changing
  `OPENAI_BASE_URL` and `OPENAI_MODEL`. This is a generic, well-known
  protocol; no provider SDK is used.
