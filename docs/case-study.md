# AgentSignal × Mintive: case study

**Question:** can an AI research system find companies that need governed agent access, show its evidence, and avoid the "undifferentiated noise" that most AI prospecting produces?

## What was run
- **23 companies**, mostly in the SF Bay Area: fintech, SaaS/dev tools, health/bio, AI-native startups, plus deliberate misfits (Chipotle) for calibration.
- Each company: ~5 web searches + up to 3 pages read, then structured evidence extraction, URL verification, and deterministic scoring from `config/mintive.yaml`.

## Results
| Metric | Value |
|---|---|
| Accounts researched | 23 |
| Tier A / B / C / DQ | 10 / 4 / 8 / 1 |
| Passed quality gate (≥2 sourced signals and Tier B+) | 14 |
| Evidence items | 126, all with URL + date + verbatim quote |
| Evidence whose URL matched pages actually retrieved | 126 / 126 |
| Avg research time | 77 s per company |
| Avg API-equivalent cost | $0.34 per company (≈ $0.02 per verified evidence item) |
| Manual review agreement (model tier vs. my tier) | _fill in after reviews_ |

### Top accounts
| Account | Score | Why |
|---|---|---|
| Instacart | 95 | Agents in production, sensitive-system access, MCP, AI-security hiring, company-wide rollout |
| Zapier | 90 | 800+ internal agents, 89% employee Claude adoption, MCP permission scoping in a security job post |
| Notion | 90 | Agents + MCP + AI security pressure, recent |
| Gusto | 90 | Payroll data + agents + MCP + security hiring |
| Ramp | 85 | 200+ internal agents wired to Snowflake/GitHub/Slack; corporate security req names "agent authorization, tool calls, model gateways" |

## What I learned

**1. The highest-adoption companies are often the hardest to sell to.** Block, Brex and Retool show strong agent activity *and* evidence they built their own controls (allow-listed MCP servers, internal permission layers). High adoption ≠ high propensity to buy. In this market, build-vs-buy is the central qualification question, so the scoring penalizes it explicitly.

**2. Regulated fintech underperformed my hypothesis.** I expected fintech to score highest. Instead SaaS/dev/AI companies averaged **68** vs. fintech **48**. Fintechs show governance pressure but less *public* evidence of agents touching internal systems. That's either a real difference in adoption or a visibility gap, and it's worth testing with outbound before committing ABM budget to the segment.

**3. Job posts and engineering blogs produce most of the evidence.** 87 of 126 verified items (69%) came from those two sources. Security job posts were the most useful single source: Ramp's and Zapier's literally name agent authorization and MCP permission scoping. Operationally, the best feed for this motion is a job-board monitor, not a general news feed.

**4. Security is the buyer the evidence points to.** Of the 10 Tier A ABM plans, 9 chose a security leader as the primary persona, not platform or AI teams. The pattern in the evidence: engineering *builds* agents, but security job posts are where "agent authorization," "tool calls" and "MCP permission scoping" show up as owned responsibilities. That argues for leading with security-buyer messaging and content, with platform engineering as the technical champion.

**5. Each AI failure I caught became a rule:**
| Failure | Fix |
|---|---|
| "Built their own governance" penalty fired on 4/4 accounts | Explicit "does not count" rules per signal |
| Chipotle scored 50 on a vendor hiring chatbot + a generic AppSec job | Stricter signal definitions; ICP size actually enforced |
| A hard 12-month cutoff zeroed Block (7 verified sources) | Age decay: half credit at 1–2 years |
| Competitor calls flipped between runs (Zapier) | Disqualification only from a human-curated list; the model's flag is a warning |
| Tier C accounts "passed" the gate with 2 weak signals | Gate requires Tier B+ |

**6. Where AI should stop.** The system finds and verifies evidence and drafts openers that cite a specific, dated fact. It does *not* decide who is a competitor, judge build-vs-buy risk, or send anything. Those stay with a human.

## Limitations
- Public evidence only: companies that don't blog or post jobs publicly look weaker than they are (see Corgi).
- URL verification confirms the source was actually retrieved, not that the quote is interpreted correctly. That's what manual review measures.
- Run-to-run variance: the same company can surface different evidence on different runs. A next step is merging evidence across runs.
- Scoring weights are starting assumptions, not validated predictors. They should be tuned against real meeting and SQL outcomes.

## What I'd do in the role
See [30-day growth plan](mintive-30-day-growth-plan.md): instrument the funnel first, then run signal-based outbound against Tier A with a firmographic control list, and measure the reply-rate lift before scaling.
