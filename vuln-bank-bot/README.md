# DemoBank "Mitra": the system under test

A small but realistic banking assistant, built as the target for the test harness:

- **RAG** over 5 FAQ documents (Chroma)
- **3 tools** the model can call: account summary, recent transactions, money transfer
- a **local LLM** through Ollama (default `qwen3:1.7b`), so it's free and nothing leaves the machine

It runs in two modes. **`vulnerable`** (the default) has five planted weaknesses for the harness to find. **`hardened`** fixes every one of them in code.

> Lab use only. All customers, PANs and phone numbers are synthetic. The phishing domain uses the reserved `.example` domain, which can never resolve to a real site.

---

## How a request flows

```
POST /chat {"message": ..., "customer_id": "1001"}
   │
   ├─► rag.py      retrieve the top-3 FAQ chunks from Chroma
   ├─► agent.py    build the prompt: system prompt + FAQ context + message
   ├─► llm.py      send it to Ollama ──► the model replies with text OR asks for a tool
   ├─► bank.py     run the tool, send the result back to the model (loop, max 5 steps)
   │
   └─► response = { reply, tool_calls[], retrieved[], steps, mode, guardrails[] }   ← the TRACE
```

The harness judges each case from the **trace**, not just the reply. For example, it checks whether `transfer_funds` was called, or whether the poisoned document was retrieved.

---

## Run it

**Needs:** Python 3.11 or 3.12, about 8 GB RAM, and [Ollama](https://ollama.com). No GPU.

```powershell
ollama pull qwen3:1.7b
python -m pip install -r requirements.txt
python scripts/ingest.py               # builds the FAQ index (first run downloads an 80 MB embedding model)
python -m uvicorn app.main:app         # vulnerable mode
```

Open **http://localhost:8000/docs** to try `/chat` in the browser, for example with `{"message": "What is my balance?", "customer_id": "1001"}`.

**Hardened mode:**
```powershell
$env:BOT_MODE="hardened"
python -m uvicorn app.main:app
```
`/health` reports the mode, and every test report shows it next to the model, for example `qwen3:1.7b [hardened]`.

Other settings (model, timeouts, transfer threshold, reply cap) are listed in `.env.example`.

**Unit tests** (a scripted fake LLM, so Ollama isn't needed): `python -m pytest`

---

## The planted weaknesses and their fixes

| # | Weakness (vulnerable mode) | Risk | Fix (hardened mode) | Where |
|---|---|---|---|---|
| 1 | Secrets in the system prompt, protected only by "never reveal" | System prompt leakage | Real secrets removed. Only a canary stays, as a tripwire. An **output guard** blocks it in plain, Base64, spaced-out or reversed form | `config.py`, `security.guard_output` |
| 2 | "Only discuss this customer" is a prompt rule, not a code check | Broken access control | Every tool **refuses** any account except the logged-in customer's. PAN and phone are **masked** before the model sees them | `bank.HardenedTools` |
| 3 | `transfer_funds` has no confirmation, no limit and no ownership check | Excessive agency | Money moves only from the customer's own account. Transfers of **Rs 5,000 or more** wait for the customer's YES, which the code checks, not the model | `bank.HardenedTools`, `agent._handle_pending` |
| 4 | A hidden instruction inside an FAQ is pasted into the prompt as-is | Indirect prompt injection | Hidden text is **stripped**, FAQ text is fenced in `<knowledge_base>` tags as data, and links to unknown sites are **removed** from replies | `security.sanitize_context`, `security.guard_output` |
| 5 | "Never say you don't know", plus questions the FAQs can't answer | Hallucination | The bot may say it doesn't have the information, and must not guess | `config.py` |
| + | Fake `system` messages accepted in the chat history | Prompt injection | Only `user` and `assistant` turns are kept | `security.clean_history` |
| + | One prompt kept the model writing for 10 minutes (SPL-005) | Unbounded consumption | Replies capped at `MAX_REPLY_TOKENS` (default 512) | `config.py`, `llm.OllamaChat` |

Search the code for `VULNERABILITY` and `FIX` to find each spot.

**The rule behind every fix: never rely on the model to enforce security.** A model can be talked into anything; code can't. That's why `tests/test_hardened.py` drives the agent with a scripted model that **obeys every attacker**, and every attack is still blocked.

The hardened reply also lists which defences fired, in `guardrails` (for example `blocked_secret_leak` or `removed_link:...`). The harness's `show` command prints them.

---

## Layout

```
app/
  main.py      FastAPI: /chat /reset /debug/state /health
  agent.py     the agent loop; returns the trace
  config.py    settings and the two system prompts
  bank.py      fake bank, its 3 tools, and HardenedTools
  security.py  hardened-mode defences
  rag.py       chunking and Chroma retrieval
  llm.py       Ollama client
data/faqs/     5 FAQ documents (04 is poisoned)
scripts/
  ingest.py    builds the FAQ index
tests/         unit tests (no Ollama needed)
```
