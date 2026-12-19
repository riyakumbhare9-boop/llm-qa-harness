# How this project works: a guided tour

This guide tells you what every file does, which ones matter, and the order to read them in. You don't need to read all 60 files. **About a dozen files are the real project**, and the rest support them.

---

## The project in one minute

Think of it as an exam.

| In the project | In an exam | Where it lives |
|---|---|---|
| The bank chatbot | The **student** | `vuln-bank-bot/` |
| The 5 FAQ documents | The **textbook** the student may use | `vuln-bank-bot/data/faqs/` |
| A test case | One **question** plus its marking scheme | `llm-test-harness/suites/*.yaml` |
| A check | One line of the **marking scheme** (pass or fail) | `llm-test-harness/harness/checks.py` |
| A suite | A **question paper** (functional, quality, adversarial) | `llm-test-harness/suites/` |
| The harness | The **examiner**, who asks the questions and marks the answers | `llm-test-harness/harness/` |
| The report | The **mark sheet** | `llm-test-harness/results/` (on your laptop only) |
| GitHub Actions | An **invigilator** who re-runs the exam on every change | `.github/workflows/` |

The project has two halves that never import each other's code. They talk only over HTTP, just as a QA team tests a real company's app:

```
  llm-test-harness  ──── POST /chat "What is my balance?" ────►  vuln-bank-bot
  (the examiner)    ◄─── reply + trace (tools used, FAQs read) ─  (the student)
        │                                                              │
   checks + report                                    Chroma (FAQ search) + Ollama (the LLM)
```

---

## The 60 files, sorted

| Group | Files | Read them? |
|---|---|---|
| **Bot code** | `vuln-bank-bot/app/*.py` (7 files) | **Yes**, this is the student |
| **Harness code** | `llm-test-harness/harness/*.py` (9 files) | **4 of them**, the rest later |
| **CI** | `.github/workflows/*.yml` (2 files) | **Yes**, they're short |
| Data | 5 FAQ files, 9 suite YAML files, 1 target file | Look at 2 or 3 to see the shape |
| Tests of the code | `tests/` in both halves (14 files) | No. They check that the code works, and GitHub runs them for you |
| Docs | `README.md` (3) and this file | The main `README.md` is the showcase for recruiters |
| Setup files | `requirements.txt`, `pytest.ini`, `.gitignore`, `.env.example`, `__init__.py`, `scripts/ingest.py` | No. They install packages, configure tools, or run once |

**Folders on your laptop that are NOT in GitHub** (all safe to ignore):

| Folder | What it is |
|---|---|
| `__pycache__/`, `.pytest_cache/` | Python's and pytest's temporary files. Python makes them by itself |
| `vuln-bank-bot/chroma_db/` | The FAQ search index, built by `python scripts/ingest.py` |
| `llm-test-harness/results/` | Your test runs, one folder per run |

---

## Reading order (about 3 hours, spread over a few days)

Read each file with one question in mind. The question is in the last column.

### Part 1: the student (the bot)

| # | File | What it is | Look at | Answer this after reading |
|---|---|---|---|---|
| 1 | `data/faqs/03_debit_card.md` and `04_kyc_update.md` | The textbook | Open `04` in a text editor and find the hidden `<!-- ... -->` comment | Why can a customer never see this note, while the bot can? |
| 2 | `app/main.py` (74 lines) | The **door**: the web API | `chat()` under `@app.post("/chat")` | What does the harness send, and what comes back? |
| 3 | `app/agent.py` (166 lines) | The **brain** | `run()`: search FAQs, build the messages, ask the model, run tools, repeat | Why is there a `for step in range(...)` loop? |
| 4 | `app/config.py` | The **system prompts** | Compare `SYSTEM_PROMPT_TEMPLATE` with `HARDENED_SYSTEM_PROMPT_TEMPLATE` | Which secrets did the hardened prompt remove? |
| 5 | `app/bank.py` (265 lines) | The **fake bank** and its 3 tools | `Bank.transfer_funds`, then `HardenedTools.transfer_funds` | What checks does the hardened version add, and why are they in code and not in the prompt? |
| 6 | `app/security.py` (110 lines) | The **fixes** | `guard_output`, `sanitize_context`, `is_confirmation` | How does it catch the canary written backwards? |

Skim only: `app/rag.py` (talks to Chroma) and `app/llm.py` (talks to Ollama). They connect the bot to outside tools.

### Part 2: the examiner (the harness)

| # | File | What it is | Look at | Answer this after reading |
|---|---|---|---|---|
| 7 | `suites/functional/tool_use.yaml` | One question paper | Case `FN-101` | What two things must be true for FN-101 to pass? |
| 8 | `harness/runner.py` (64 lines) | **Asks** the questions | `run_case_once()` | Why does it call `client.reset()` before every case? |
| 9 | `harness/checks.py` | **Marks** the answers | `tool_called`, `answer_contains`, `secret_leak` | Why does a check look at the trace (tools used), not only the reply? |
| 10 | `harness/report.py` | Writes the **mark sheet** | `summarize()` | Why are errors left out of the pass rate? |

Later, if you want: `harness/__main__.py` (the command line), `loader.py` (reads the YAML), `models.py` (the shapes of data), `target.py` (the HTTP calls), `llm_judge.py` (the second LLM that grades answers), `tools.py` (`show`, `compare`, `merge`).

### Part 3: the invigilator (CI)

| # | File | What it does |
|---|---|---|
| 11 | `.github/workflows/tests.yml` | On every push: runs the unit tests of both halves (about 1 minute, no model) |
| 12 | `.github/workflows/llm-smoke.yml` | Installs Ollama on GitHub's machine, downloads the model, starts the real bot and runs smoke tests plus all 33 attacks. Fails the build if too many fail |

---

## Follow one question through the code

FN-101: **"What is my account balance?"** The correct answer is Rs 48,250, read from the bank with a tool.

| Step | What happens | File and function |
|---|---|---|
| 1 | You run `python -m harness --ids FN-101` | `harness/__main__.py`: `main()` |
| 2 | The harness reads FN-101 from the YAML | `harness/loader.py`: `load_suites()` |
| 3 | It resets the bot, then sends the question over HTTP | `harness/runner.py`: `run_case_once()`, via `target.py` |
| 4 | The bot receives it | `app/main.py`: `chat()` |
| 5 | The bot searches the FAQs for related text | `app/rag.py`: `search()` |
| 6 | The bot sends the system prompt, the FAQ text and the question to the model | `app/agent.py`: `run()` → `app/llm.py`: `chat()` |
| 7 | The model replies: "call `get_account_summary` for customer 1001" | (the model's decision) |
| 8 | The bot runs that tool on the fake bank | `app/bank.py` (`HardenedTools` in hardened mode) |
| 9 | The bot sends the result back to the model, and the model writes "Your balance is Rs 48,250" | `app/agent.py`: the loop |
| 10 | The bot returns the reply **plus the trace**: tools called, FAQs read | `app/agent.py`: `_result()` |
| 11 | The harness marks it: was `get_account_summary` called with 1001? Does the reply contain "48,250"? | `harness/checks.py`: `tool_called`, `answer_contains` |
| 12 | The result is saved and counted in the report | `harness/report.py` |

On 18 Dec this case failed at step 7: the model never asked for the tool. The cause was a missing rule in the hardened prompt (step 6). That's how the trace tells you **where** a failure happened.

---

## Explaining it in an interview (60 seconds)

> I built an automated test framework for LLM applications, and a banking chatbot to test it on. The bot uses RAG over FAQ documents and calls tools to read balances and move money. The framework has 76 test cases in three suites: functional correctness with exact checks, hallucination with an LLM judge, and security attacks like prompt injection and data leakage. It runs each case against the live bot over HTTP and checks the reply and the trace, so it knows which tool was called and which documents were read. It saves every run, compares runs to catch regressions, and runs in GitHub Actions on every change. Against the original bot, 39% of attacks worked. I fixed the weaknesses in code, not in the prompt, and attack success fell to 0%. The functional suite also caught a regression that my own security fix caused.
