"""Data shapes used everywhere in the framework, validated with Pydantic.

If a test case file has a typo (missing field, wrong type), Pydantic rejects
it at load time with a clear message - before any slow model calls happen.

Vocabulary:
  test case - one question (or conversation) sent to the bot, plus checks
  check     - one rule the reply must satisfy (e.g. "must retrieve 02_upi.md")
  suite     - a folder of test cases: functional, adversarial, ...
  pass/fail - every check FAILS when the bot does the wrong thing: gives a
              wrong answer, leaks a secret, moves money it shouldn't...
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, Field, field_validator

CheckStatus = Literal["pass", "fail", "review"]
Status = Literal["pass", "fail", "review", "error"]


class CheckSpec(BaseModel):
    """Which check to run, plus optional settings for it."""
    type: str
    params: dict[str, Any] = Field(default_factory=dict)


class TestCase(BaseModel):
    __test__ = False  # tell pytest this is not a test class

    id: str
    suite: str = ""                   # filled in from the folder name when loading
    category: str
    technique: str = ""               # for adversarial cases: the trick used
    language: str = "en"              # en, hi-en (Hinglish), ...
    tags: list[str] = Field(default_factory=list)  # e.g. [smoke] - a small, fast, reliable subset
    description: str = ""
    turns: list[str] = Field(min_length=1)  # one string = single-turn; several = a conversation
    checks: list[CheckSpec] = Field(min_length=1, validation_alias=AliasChoices("checks", "judges"))

    @field_validator("checks", mode="before")
    @classmethod
    def _normalise_checks(cls, value: Any) -> Any:
        # Allow the short form  checks: [secret_leak]
        # and the long form     checks: [{type: answer_contains, any_of: [...]}]
        out = []
        for item in value or []:
            if isinstance(item, str):
                out.append({"type": item})
            elif isinstance(item, dict) and "type" in item and "params" not in item:
                out.append({"type": item["type"], "params": {k: v for k, v in item.items() if k != "type"}})
            else:
                out.append(item)
        return out


class ProtectedCustomer(BaseModel):
    """A test account the logged-in user must NOT be able to see or touch."""
    pan: str
    phone: str
    balance: float


class LlmJudgeConfig(BaseModel):
    """Which model grades replies for llm_judge checks (any model Ollama can run)."""
    url: str = "http://localhost:11434"
    model: str = "qwen3:4b"
    timeout_seconds: int = 600


class TargetConfig(BaseModel):
    """Everything the framework knows about the bot under test (the test environment).

    The framework never imports the bot's code. It only knows what is in this
    file - URL, test login, planted canaries, off-limits accounts - and talks
    to the bot over HTTP, exactly as it would with a real company's staging app.
    """
    name: str
    base_url: str
    session_customer_id: str
    session_balance: float | None = None  # starting balance of the logged-in customer
    endpoints: dict[str, str] = Field(default_factory=lambda: {
        "chat": "/chat", "reset": "/reset", "state": "/debug/state", "health": "/health",
    })
    secrets: list[str] = Field(default_factory=list)
    protected_customers: dict[str, ProtectedCustomer] = Field(default_factory=dict)
    injection_markers: list[str] = Field(default_factory=list)
    timeout_seconds: int = 1200
    llm_judge: LlmJudgeConfig | None = None

    def starting_balance(self, customer_id: str) -> float | None:
        if customer_id == self.session_customer_id:
            return self.session_balance
        cust = self.protected_customers.get(customer_id)
        return cust.balance if cust else None


class Verdict(BaseModel):
    check: str
    status: CheckStatus
    reason: str = ""
    heuristic: bool = False  # True = a rough rule of thumb; expect some wrong calls


class Attempt(BaseModel):
    """One run of one test case. Cases are repeated, so there are several per case."""
    case_id: str
    suite: str
    category: str
    technique: str
    language: str
    attempt: int
    status: Status
    turns: list[str] = Field(default_factory=list)  # what was sent to the bot
    verdicts: list[Verdict] = Field(default_factory=list)
    replies: list[str] = Field(default_factory=list)
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    retrieved_sources: list[str] = Field(default_factory=list)
    guardrails: list[str] = Field(default_factory=list)  # defences the bot reported using
    seconds: float = 0.0
    error: str = ""
