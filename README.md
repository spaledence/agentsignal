# AgentSignal

**An AI account-research engine for B2B growth teams.** Give it any company you sell for, pick buying signals from a built-in library (or write your own), or let Claude draft them. Give it prospects, and it researches each one on the public web, keeps only evidence it can verify, scores accounts deterministically, and writes outreach plans only where the evidence supports them.

Two worked examples ship with the repo, chosen to be as different as possible:

| Target | Market | Buyer | Motion | Example top account |
|---|---|---|---|---|
| **Mintive** (`config/mintive.yaml`, hand-written) | Agent governance / MCP gateway | Security & platform leads | Enterprise ABM | Instacart, 95 |
| **Koah** (`config/koah.yaml`, drafted by the config generator) | Ad network for AI apps | AI app founders & product leads | Developer / self-serve | Character.AI, 75 |

## How it works
```
company URL ──► config generator ──► config/<target>.yaml  (ICP, signals + weights, does-not-count rules,
                                                             negative signals, personas, disqualifiers)
prospect ─────► research (web search + page reads)
                 └► structured evidence: URL + date + verbatim quote, per-signal checklist
                 └► URL verification against pages actually retrieved   (unverified = 0 points)
                 └► deterministic scoring from the config               (age decay, penalties, ICP size)
                 └► quality gate: ≥2 sourced signals and Tier B+
                 └► ABM plan: persona, why-now, 3 emails, LinkedIn, content, channels, risks
                 └► retargeting CSV for LinkedIn matched audiences
```

Design principles:
- **The model gathers evidence; Python decides the score.** Weights live in the config, not in a prompt.
- **Judgment calls stay with a human.** Competitor and disqualifier matches from the model are shown as warnings; only lists in the config actually disqualify.
- **"Searched, nothing found" is a result.** Every signal gets a found / not found / unconfirmed check.

## Quick start
```bash
python -m venv .venv
.venv\Scripts\activate          # Windows (source .venv/bin/activate on macOS/Linux)
pip install -r requirements.txt
streamlit run app.py
```
On a fresh clone, the dashboard opens the bundled demo data (`demo/agentsignal_demo.db`, 33 researched accounts) in read-only mode. Researching your own accounts needs one of:
- **Claude subscription:** have the `claude` CLI installed and logged in. Runs headless Claude Code, no per-call billing. For your own use only; don't expose it to other users.
- **Anthropic API:** `ant auth login` or set `ANTHROPIC_API_KEY`. Billed per token (~$0.30–1.50 per company).

## Choosing buying signals
You don't have to touch YAML. In the dashboard:
- **New target company → Quick setup**: name, what it sells, buyer titles, company size, and starting signals picked from a library. No Claude call needed.
- **New target company → Draft with Claude**: Claude researches the company and drafts the ICP and signals for you to review.
- **Buying signals tab**: pick from a library of ~20 common B2B / SaaS signals (funding, new exec in the buying function, job posts describing the problem, platform migrations, compliance pushes, layoffs, just signed with a competitor, ...), or write your own. Each signal has a weight and an editable "counts / does not count" definition. A live preview shows how the account ranking would change before you save. Saving re-scores stored accounts. Newly added signals need a re-research to find evidence.

The library lives in `agentsignal/signal_library.py`.

## Usage
```bash
# 1. Set up a target (or use the "New target company" panel in the dashboard)
python -m agentsignal.configgen "Acme" --url https://acme.com [--context job_description.txt]

# 2. Research prospects
python -m agentsignal.run --target acme "Company A" "Company B"
python -m agentsignal.run --target acme --deep "Small Startup"   # wider search for low-visibility companies

# 3. Outreach plans + retargeting list for accounts that pass the gate
python -m agentsignal.abm --target acme

# After editing a config: re-score stored evidence without re-researching
python -m agentsignal.rescore --target acme

# Refresh the bundled demo data
python -m agentsignal.snapshot
```

## Deploying the demo
Push to GitHub, then create an app on [Streamlit Community Cloud](https://streamlit.io/cloud) pointing at `app.py`. No secrets are needed: without a local database the app serves the demo snapshot read-only.

## Results and lessons
See [`docs/case-study.md`](docs/case-study.md) (Mintive, 23 accounts) and [`docs/mintive-30-day-growth-plan.md`](docs/mintive-30-day-growth-plan.md).

Failures caught and turned into rules:
- **The "built their own governance" penalty fired on 4/4 accounts.** The fix was explicit does-not-count rules per signal.
- **Chipotle scored 50 on a vendor hiring chatbot.** The fix was stricter definitions and enforcing ICP size.
- **A hard 12-month cutoff zeroed Block despite 7 verified sources.** The fix was age decay.
- **Competitor calls flipped between runs.** The fix was a human-curated list, with the model's flag as a warning.
- **Tier C accounts passed the gate on weak signals.** The fix was requiring Tier B or better.
- **Config disqualifiers were text the model never saw** (Gauth, owned by ByteDance, scored as a normal prospect). The fix was checking disqualifiers during research and surfacing matches with sources.

## Project layout
```
app.py                     Streamlit dashboard
agentsignal/configgen.py   draft a target config from a company URL
agentsignal/research.py    web research -> structured, verified evidence (subscription or API backend)
agentsignal/scoring.py     deterministic scoring
agentsignal/signal_library.py  common B2B buying signals + helpers for the signal editor
agentsignal/abm.py         outreach plans + retargeting export
agentsignal/claude_code.py headless Claude Code runner (subscription backend)
config/*.yaml              one file per target company
demo/                      read-only demo snapshot
docs/                      case study, growth plan
```
