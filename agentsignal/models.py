"""Data shapes shared across the pipeline."""
from typing import Literal, Optional

from pydantic import BaseModel, Field

SourceType = Literal["job_post", "eng_blog", "github", "news", "company_site", "talk_or_podcast", "other"]


class Evidence(BaseModel):
    signal: str = Field(description="Signal key from the config, e.g. 'mcp_activity'")
    claim: str = Field(description="One sentence: what this source shows about the company")
    source_url: str = Field(description="Exact URL of the page the quote came from")
    source_type: SourceType
    published_date: Optional[str] = Field(
        default=None, description="YYYY-MM-DD, YYYY-MM or YYYY if known, else null"
    )
    quote: str = Field(description="Short verbatim excerpt from the source supporting the claim")


class SignalCheck(BaseModel):
    signal: str = Field(description="Signal key from the config")
    status: Literal["found", "not_found", "unconfirmed"] = Field(
        description="found = backed by an evidence item; not_found = searched, nothing relevant; "
                    "unconfirmed = a lead was seen but could not be verified with a URL + quote"
    )
    note: str = Field(description="One line: what was checked and what turned up (or didn't)")


class AccountResearch(BaseModel):
    company: str
    domain: Optional[str] = None
    industry: Optional[str] = None
    employee_estimate: Optional[int] = None
    is_existing_customer: bool = False
    is_competitor: bool = False
    disqualifier_flags: list[str] = Field(
        default_factory=list,
        description="Which of the config's hard disqualifiers this company appears to match, with a short reason",
    )
    summary: str = Field(description="2-3 sentences on their AI/agent adoption, grounded in the evidence")
    evidence: list[Evidence]
    primary_persona: Optional[str] = Field(default=None, description="Persona key from the config")
    persona_reasoning: Optional[str] = None
    open_questions: list[str] = Field(default_factory=list, description="What a human should verify")
    signal_checks: list[SignalCheck] = Field(
        default_factory=list, description="Exactly one entry per signal key, including negative signals"
    )
    research_notes: str = Field(
        default="", description="Readable notes: where you looked and what you found, by signal, with URLs"
    )


class ScoredEvidence(Evidence):
    verified: bool = Field(description="URL appeared in the actual web search results")


class ScoreResult(BaseModel):
    score: int
    tier: Literal["A", "B", "C", "DQ"]
    breakdown: dict[str, int]
    sourced_signals: int
    passes_quality_gate: bool
    disqualified_reason: Optional[str] = None
    possible_competitor: bool = False   # model flagged it; a human decides via config
    newest_signal_date: Optional[str] = None


class RunStats(BaseModel):
    backend: str = "api"            # "api" (billed per token) or "claude_code" (Claude subscription)
    depth: str = "standard"         # "standard" or "deep"
    est_api_cost_usd: float = 0.0   # what this run would cost at API list prices
    input_tokens: int = 0
    output_tokens: int = 0
    web_searches: int = 0
    seconds: float = 0.0
    cost_usd: float = 0.0
