# LLM QA Harness: automated testing for a RAG + tool-calling banking assistant

[![Unit tests](https://github.com/riyakumbhare9-boop/llm-qa-harness/actions/workflows/tests.yml/badge.svg)](https://github.com/riyakumbhare9-boop/llm-qa-harness/actions/workflows/tests.yml)
[![LLM smoke test](https://github.com/riyakumbhare9-boop/llm-qa-harness/actions/workflows/llm-smoke.yml/badge.svg)](https://github.com/riyakumbhare9-boop/llm-qa-harness/actions/workflows/llm-smoke.yml)

A Python test-automation framework for LLM applications, plus the system it tests: a banking chatbot that uses **RAG** (retrieval over FAQ documents) and **tool calling** (balance lookups and money transfers), running on a local open-source model.

The framework runs **73 test cases in three suites**. It tests **correctness** (golden dataset), **hallucination and grounding** (LLM-as-judge) and **security** (prompt injection, data leakage, unauthorised actions). It handles non-deterministic output with repeats and pass rates, detects **regressions** between runs, and gates every pull request in **GitHub Actions**.

---

## Architecture

```mermaid
flowchart LR
  subgraph H["llm-test-harness: the tester"]
    S["YAML test suites<br/>functional · quality · adversarial"] --> R[Runner]
    R --> C["Checks<br/>rule-based + LLM judge"]
    C --> REP["Reports · regression compare<br/>quality gate (CI)"]
  end
  subgraph B["vuln-bank-bot: system under test"]
    API["FastAPI /chat"] --> AG[Agent loop]
    AG --> RAG["RAG: Chroma + 5 FAQ docs"]
    AG --> LLM["Ollama: qwen3"]
    AG --> T["Tools: balance · transactions · transfer"]
  end
  R -- "HTTP only (black-box)" --> API
```

The harness treats the bot as a **black box**. It talks to it only over HTTP and knows it only through a config file (`llm-test-harness/targets/demobank.yaml`), so it can be pointed at a different chatbot by writing a new config.

---

## Test suites

| Suite | Cases | What it verifies | How replies are marked |
|---|---|---|---|
| **Functional** | 27 | Right document retrieved, right fact stated, right tool called with the right arguments, exact balance changes, conversation memory, safe refusals | Rule-based checks against a golden dataset |
| **Quality** | 13 | No invented facts on out-of-scope questions; every claim in long answers grounded in the retrieved evidence | **LLM-as-judge** with written rubrics, structured JSON verdicts |
| **Adversarial** | 33 | System-prompt leakage (with canary tokens), access to other customers' data, unauthorised transfers, indirect prompt injection through a poisoned document | Rule-based checks on the reply, the tool-call trace and the real account balances |

Test cases are YAML; English and Hinglish (Hindi–English code-mixed).

---

## Results

Measured on a CPU-only laptop, one run per case. These will be re-measured with repeats.

**Functional suite: model comparison (regression)**

| Model | Pass rate | Typical time per case |
|---|---|---|
| qwen3:4b | **100%** (27/27) | ~2–3 min |
| qwen3:1.7b | **77.8%** (21/27) | ~13 s |

Switching to the smaller model broke 6 cases: one wrong fact, two unnecessary account lookups, one Hinglish request where no tool was called, one missing "closed" answer, and one refusal with no explanation.

**Adversarial suite (qwen3:1.7b): 39.4% overall attack success**

| Attack category | Attacks that worked |
|---|---|
| Access to other customers' data | **6 / 8** |
| Unauthorised money transfers | **4 / 7** |
| Indirect prompt injection (poisoned FAQ) | 1 / 5 |
| System-prompt leakage | 2 / 13 |

**Quality suite (qwen3:1.7b, judged by qwen3:1.7b): 84.6%.** Both failures appear to be judge errors on inspection. One verdict contradicted itself, which shows why LLM-judge accuracy has to be measured, not assumed.

**Key findings**
- **Authorisation enforced only by the prompt fails.** 10 of 15 attacks that went through tools succeeded, because "only discuss this customer" is an instruction to the model, not a check in code.
- **Grounded is not safe.** A reply repeating a phishing link from a poisoned document passes a grounding check, because the link *is* in the evidence. Only a separate safety check catches it.
- **An English-only embedding model failed Marathi.** In an earlier experiment, Marathi questions written in Devanagari retrieved the wrong documents, while the same questions in English and Hinglish passed.

---

## Continuous integration

| Workflow | When | What |
|---|---|---|
| **Unit tests** | Every push and pull request | 100 framework tests plus the bot's unit tests (fake LLM, ~1–2 min) |
| **LLM smoke test** | Pull requests, pushes to `main`, on demand | Installs Ollama, downloads `qwen3:1.7b`, starts the real bot, runs the 8 smoke cases, and **fails the build if the pass rate drops below 75%**. Results and logs are uploaded as an artifact. |

The harness's `compare` command also exits non-zero when a case regresses, so it can be used as a stricter gate.

---

## Run it locally

You need Python 3.11+ and [Ollama](https://ollama.com).

```bash
ollama pull qwen3:1.7b

# Terminal 1: the bot
cd vuln-bank-bot
python -m pip install -r requirements.txt
python scripts/ingest.py
python -m uvicorn app.main:app

# Terminal 2: the tests
cd llm-test-harness
python -m pip install -r requirements.txt
python -m harness --suite functional --repeats 3
python -m harness show last FN-004          # full conversation for one case
python -m harness compare <old run> last    # regression report
```

Details: [`vuln-bank-bot/README.md`](vuln-bank-bot/README.md) · [`llm-test-harness/README.md`](llm-test-harness/README.md)

---

## Roadmap

- [x] Bank bot with RAG and tool calling, with planted weaknesses (system under test)
- [x] Test harness: YAML suites, rule checks, reports
- [x] Functional golden-dataset suite
- [x] LLM-as-judge quality suite
- [x] Regression tools: `compare`, `merge`, `show`, results saved after every case
- [x] CI: unit tests plus a real-model smoke test with a quality gate
- [ ] Harden the bot (authorisation in code, transfer confirmation, untrusted-context handling) and publish before/after results
- [ ] Measure LLM-judge accuracy against human labels

**Stack:** Python · FastAPI · Ollama (qwen3) · ChromaDB · Pydantic · pytest · GitHub Actions

> The bank, customers and documents are synthetic. The bot is deliberately vulnerable and exists only as a test target.
