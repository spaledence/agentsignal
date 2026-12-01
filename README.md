# AgentSignal

AI-assisted account research for companies selling agent infrastructure. It finds companies showing evidence of agent / MCP adoption, scores them against a defined ICP with sourced evidence, and drafts multi-channel ABM plans only where the evidence supports it.

First case study: **Mintive** (`config/mintive.yaml`).

## How it works
1. **Discover** — web search for buying signals (job posts, eng blogs, GitHub, announcements).
2. **Research** — Claude extracts structured evidence per account: signal, source URL, date, verbatim quote.
3. **Score** — deterministic points from config weights; unsourced claims score zero.
4. **Quality gate** — no outreach unless an account has ≥2 sourced signals.
5. **ABM plan** — persona, email + LinkedIn sequence, retargeting list, content asset.
6. **Measure** — cost per account, research time, and accuracy vs. manual review.

## Setup
```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements.txt
copy .env.example .env          # add your ANTHROPIC_API_KEY
```

## Status
- [x] Repo + Mintive config (ICP, signals, weights, personas)
- [ ] Research pipeline (search → extract → score), tested on 10 companies
- [ ] SQLite storage + run cost/time tracking
- [ ] Streamlit dashboard
- [ ] 40 accounts researched, 20 manually validated
- [ ] Case study + 30-day growth experiment plan
