# AgentSignal

AI-assisted account research for companies selling agent infrastructure. It finds evidence of agent / MCP adoption at a target company, scores it against a defined ICP using only verified sources, and drafts multi-channel ABM plans only where the evidence supports it.

First case study: **Mintive** (`config/mintive.yaml`).

## How it works
1. **Research.** Claude searches job posts, engineering blogs, GitHub, talks and news, and reads the best pages.
2. **Evidence, not opinions.** Each finding needs a source URL, date and verbatim quote. Every signal gets a checklist result: found / searched-nothing-found / unconfirmed lead.
3. **Verification.** Each cited URL is checked against the pages the search tools actually returned. Unverified evidence scores zero.
4. **Deterministic scoring.** Python applies fixed weights from the config. Evidence over 1 year old gets half credit; over 2 years, none. Negative signals (e.g. they already built their own governance layer) subtract points. ICP size and a human-curated competitor list disqualify.
5. **Quality gate.** No outreach is drafted unless an account has 2+ sourced signals.
6. **ABM plan.** Persona, why-now trigger, 3-email sequence, LinkedIn notes, content asset, channel notes, risks, and a retargeting CSV for LinkedIn matched audiences.
7. **Measurement.** Run time, API-equivalent cost, verification rate, and model-vs-human tier agreement from manual reviews.

## Setup
```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements.txt
```

Research can run on either backend:
- **Claude subscription (default when the `claude` CLI is installed and logged in):** runs headless Claude Code, no per-call billing. For your own use only.
- **Anthropic API:** `ant auth login` or set `ANTHROPIC_API_KEY`. Billed per token (~$0.30–1.50 per company).

## Usage
```bash
streamlit run app.py                              # dashboard: research, dig deeper, ABM plans, reviews
python -m agentsignal.run "Ramp" "Duolingo"       # research from the terminal
python -m agentsignal.run --deep "Corgi"          # wider search for companies with little public info
python -m agentsignal.abm                         # ABM plans for every gate-passing account
python -m agentsignal.rescore                     # re-apply config changes to stored evidence
```

Hosting publicly: set `AGENTSIGNAL_READONLY=1` so visitors can browse results but can't start research.

## Lessons so far
- **The first build-it-yourself penalty fired on 4/4 accounts.** "Built agents" was being read as "built their own governance." The fix was explicit does-not-count rules per signal.
- **Chipotle originally scored 50 and passed the gate** on a vendor hiring chatbot and a generic AppSec job post. The fix was stricter signal definitions and actually enforcing the ICP size range.
- **A hard 12-month cutoff zeroed out Block** despite 7 verified sources about a company-wide MCP rollout. The fix was age decay instead of a cliff.
- **Competitor calls flipped between runs** (Zapier was disqualified, then wasn't). The fix was moving disqualification to a human-curated list, with the model's flag shown only as a warning.
- **The most agent-heavy companies (Ramp, Block) often built their own controls.** High adoption ≠ high propensity to buy. That's the core build-vs-buy question in this market.
