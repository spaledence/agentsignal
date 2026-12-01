# Mintive: 30-day growth experiment plan

**Context from the role:** strong inbound demand already exists, 50+ paying customers since February 2026, a sales team that's scaling, and a mandate to own the pipeline number through instrumented funnels, structured experiments and an AI-assisted ABM motion.

**Principle:** don't assume outbound is the bottleneck. Week 1 measures where pipeline actually leaks before any money moves.

## Week 1: instrument the funnel
| Stage | Metric | Question it answers |
|---|---|---|
| Visitor → signup/demo request | conversion by source and persona | Which channels bring buyers vs. browsers? |
| Demo request → SQL | lead-to-SQL rate, time-to-first-touch | Is inbound demand being worked fast enough? |
| SQL → closed | win rate, cycle length by segment | Which segments (fintech, health, SaaS) close fastest? |
| Closed → expansion | seats/agents governed over time | Does land-and-expand happen without help? |

Deliverable: one funnel dashboard and a written diagnosis of the biggest leak. Every later experiment targets that leak first.

## Experiments (weeks 2–4)
Each experiment has a hypothesis, one primary KPI, a kill criterion, and a fixed budget.

| # | Experiment | Hypothesis | Primary KPI | Kill if |
|---|---|---|---|---|
| 1 | **Signal-based outbound** (AgentSignal Tier A) | Accounts with sourced, recent agent-deployment signals reply more than firmographic lists | Positive reply rate vs. control list | < 1.5x control after 150 sends |
| 2 | **Inbound speed-to-lead** | Demo requests worked in < 15 min convert to SQL at a higher rate | Lead-to-SQL rate | No lift after 2 weeks |
| 3 | **Security-buyer content** | A practical guide ("Least-privilege for AI agents: a CISO's checklist") attracts security buyers who rarely come inbound | Qualified security-persona leads | < 5 qualified leads in 3 weeks |
| 4 | **Account-based retargeting** | Repeated exposure on Tier A/B accounts raises outbound reply and inbound demo rates on those accounts | Meetings from targeted accounts vs. holdout | No difference vs. holdout |
| 5 | **Persona landing pages** | Security and platform engineering buyers convert on different messages | Demo conversion by page | < 10% relative lift |

## Channels by persona (hypotheses to validate)
| Persona | Where they are | Message |
|---|---|---|
| Security (CISO, security eng) | LinkedIn, security communities, conferences | Least privilege per agent, audit logs you can actually query |
| Platform engineering | LinkedIn, X, Hacker News, GitHub, meetups | One governed gateway instead of per-agent auth plumbing |
| AI platform | X, AI eng newsletters and podcasts, AI events | Get agents through security review faster |
| IT | LinkedIn, r/sysadmin, IT communities | One place to approve, provision and monitor agent connections |

## Funnel math for outbound (to be replaced with real data in week 1)
All inputs are assumptions to show the model, not benchmarks.

```
Tier A accounts/month          60
x contacts per account          3   -> 180 contacted
x positive reply rate          8%   -> ~14 conversations
x meeting rate                60%   -> ~9 meetings
x SQL rate                    60%   -> ~5 SQLs
x avg first-year ACV          $X    -> pipeline = 5 x ACV
```
With real win rates, CAC and payback per channel come out of the same sheet, so the next dollar goes to whichever channel has the best payback.

## Where AI helps and where it doesn't
- **Helps:** finding and verifying account signals at scale, first-draft persona research, personalized openers that cite a specific, real fact.
- **Doesn't:** deciding who is a competitor, judging build-vs-buy risk, or sending copy nobody reviewed. AgentSignal enforces this with a 2-signal quality gate, URL verification, and human review of tiers.
