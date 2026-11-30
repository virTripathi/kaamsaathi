# KaamSaathi — Voice-First Business Assistant for India's Informal Workforce

> **Build for Bharat · Round 2 Prototype**  
> **Theme:** Livelihoods and Small Business  
> *"Your business, just a conversation away."*

Millions of independent electricians, plumbers, carpenters, mechanics, and local service workers in India run their entire business through phone calls, memory, and scattered WhatsApp notes. **KaamSaathi** lets them record appointments, track pending *udhaar* (baaki), log received payments, check monthly earnings (*kamai*), and hear their daily schedule **hands-free by voice** in Hindi, Hinglish, and Indian English.

---

## Quick Start (Zero Secret Keys Required)

KaamSaathi starts cleanly and runs the **full voice-to-voice loop out of the box with no `.env` file and zero API keys**:

```bash
git clone <your-repo-url>
cd kaamsaathi
docker compose up --build
```

Open **[http://localhost:3000](http://localhost:3000)** in Chrome/Edge/Safari, allow microphone access, and speak:
1. **"Ramesh se kal subah 10 baje milna hai."** -> Asks confirmation before saving.
2. **"Haan, kar do."** -> Saves appointment to SQLite and speaks confirmation.
3. **"Ramesh se 800 rupaye lene baaki hain."** -> Confirms and updates Pending (*Baaki*).
4. **"Ramesh ne 800 rupaye de diye."** -> Settles pending due into Monthly Earnings (*Kamai*).
5. **"Is mahine kitni kamai hui?"** -> Queries ledger and speaks total recorded earnings.
6. **"Kal mujhe kya kya kaam karna hai?"** -> Reads tomorrow's appointments in chronological order.

*(If testing in an environment without a microphone, click **Type** next to the mic button for text input and 1-tap sample commands.)*

---

## Unified Architecture & `.env`-Only Provider Switching

Both local Docker and cloud hosting (Render Free) run the **exact same FastAPI backend, React mobile-first UI, `dialogue.py` confirmation/duplicate state machine, and SQLite ledger**. Only environment variables switch the underlying `VoiceProvider` adapter (`backend/app/services/voice_engine.py`):

| Variable | Default | Description |
| :--- | :--- | :--- |
| `VOICE_PROVIDER` | `auto` | `auto` (uses Gemini if `GEMINI_API_KEY` is set, else `local_whisper`), or force `gemini` / `local_whisper` |
| `GEMINI_API_KEY` | *(empty)* | Optional Google Gemini API key for cloud multimodal audio (`gemini-3.5-flash-lite`) |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Gemini model ID when using `gemini` mode |
| `WHISPER_MODEL_SIZE` | `base` | Local `faster-whisper` model (`tiny`, `base`, `small`) when running zero-key |
| `WHISPER_COMPUTE_TYPE` | `int8` | CTranslate2 CPU quantization (`int8`) |
| `DATABASE_PATH` | `./data/kaamsaathi.db` | SQLite WAL file path (auto-seeded on startup) |
| `MAX_AUDIO_BYTES` | `2097152` | Max upload size (2 MB) guardrail |
| `RATE_LIMIT_PER_MINUTE` | `30` | Per-IP rate limit on `/api/voice/*` |

See [`.env.example`](.env.example) for a copyable template.

---

## Guardrails & Evals

- **Confirmation-Before-Save:** Appointments and monetary records (`pending` / `earned`) always pass an explicit confirmation step (`"Haan"` or 1-tap Confirm) before writing to SQLite.
- **Noise & Hallucination Protection:** Client-side Web Audio RMS silence/duration filtering + Whisper `vad_filter` + probability thresholds reject workshop noise and empty/hallucinated transcripts instead of guessing.
- **Missing-Slot & Duplicate Guards:** Incomplete phrases (e.g. *"Suresh se paise lene hain"*) trigger targeted follow-up questions; duplicate appointments or identical recent payments warn the user before saving.
- **Ledger Separation:** Pending dues (*Baaki*) remain strictly separate from recorded earnings (*Kamai*) until settled.

Run the automated test & eval suite locally:

```bash
cd backend
uv venv --python 3.11 .venv
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/pytest -v
```

---

## Render Free Deployment (`render.yaml`)

1. Push this repo to a **Public GitHub repository** (ensure `.env` is never committed).
2. Create a new **Blueprint** or **Docker Web Service** on Render pointing to the repo (`render.yaml` sets `VOICE_PROVIDER=gemini`, `PRELOAD_WHISPER=false`, keeping RAM ~90–130 MB inside Render's 512 MB limit).
3. Add your private `GEMINI_API_KEY` in the Render Environment tab (and optionally set build arg `PRELOAD_WHISPER=false` if creating a manual Web Service without Blueprint).
