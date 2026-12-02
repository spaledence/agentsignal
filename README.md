# AgentSignal

**▶ Live demo: [agentsignal.streamlit.app](https://agentsignal.streamlit.app/)** (read-only: browse real research results, discovery leads and outreach plans, and try different buying signals to see the ranking change)

**Find companies showing buying intent for what you sell, with proof.** Describe your product, pick the buying signals that matter (from a library of common B2B / SaaS signals, or your own), and point it at prospects. It researches each company on the public web, keeps only evidence it can verify, scores the fit deterministically, and drafts outreach only where the evidence supports it.

Two worked examples ship in `examples/`, chosen to be as different as possible:

| Example | Market | Buyer | Motion | Top account |
|---|---|---|---|---|
| **Mintive** (`examples/mintive.yaml`, hand-written) | Agent governance / MCP gateway | Security & platform leads | Enterprise ABM | Instacart, 95 |
| **Koah** (`examples/koah.yaml`, drafted by Claude) | Ad network for AI apps | AI app founders & product leads | Developer / self-serve | Character.AI, 75 |

## How it works
```
your product ──► setup form / Claude draft ──► profile  (ICP, signals + weights, does-not-count rules,
                                                             negative signals, personas, disqualifiers)
discovery ────► signal-first searches (funding news, job boards, exec hires, ...)
                 └► candidate companies, each with URL + date + quote
                 └► guardrails in Python: verified links only, recency window, no known/customer/competitor,
                    size range, max 3 leads per source page, ranked by distinct signals
                 └► you tick leads ──► research below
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
The first screen asks what you sell: fill in a short form, or let Claude draft your profile from your website. Then pick buying signals, and either let it **find companies for you** (discovery) or **research a list you already have**. Research runs on one of:
- **Claude subscription:** have the `claude` CLI installed and logged in. Runs headless Claude Code, no per-call billing. For your own use only; don't expose it to other users.
- **Anthropic API:** `ant auth login` or set `ANTHROPIC_API_KEY`. Billed per token (~$0.30-1.50 per company).

With neither available (or with `AGENTSIGNAL_DEMO=1`), the dashboard opens the bundled example data read-only.

## Buying signals
No YAML needed. In the **Buying signals** tab, pick from a library of ~20 common B2B / SaaS signals (funding, new exec in the buying function, job posts describing the problem, platform migrations, compliance pushes, layoffs, just signed with a competitor, ...) or write your own. Each signal has a weight and an editable "counts / does not count" definition. A live preview shows how your ranking would change before you save; saving re-scores stored accounts. Newly added signals need a re-research to find evidence. The library lives in `agentsignal/signal_library.py`.

Your profile is stored in `config/<name>.yaml` (gitignored) if you'd rather edit it directly.

## Discovery: finding companies you didn't know to look at
**Find companies for me** searches for your signals rather than for companies: funding announcements in your industries, job posts that describe your problem, exec-hire announcements, and so on. It returns a shortlist of leads, each with a sourced quote. The model only proposes; Python decides what survives:

| Risk | Guardrail |
|---|---|
| Invented companies or reasons | Every evidence link must be one the search tools actually returned |
| Stale news | Dated evidence outside the window (30/90/180 days) is dropped; undated evidence ranks lower |
| Repeats | Skips anything already researched or dismissed, plus your customers and competitors |
| One-off weak hits | Ranked by your weights for *distinct* signals; two signals beat one |
| One listicle filling the list | Max 3 leads per source page; the prompt asks for at least half lesser-known companies |
| Wrong size | Estimated headcount far outside your range is dropped |
| Trusting it blindly | Leads are only suggestions. Full research confirms them, and the dashboard reports the **discovery hit rate**: how many researched leads reach Tier A/B |

Each run reports what was dropped and why. Subscription backend only for now.

## Usage
```bash
# Commands default to the dashboard's active profile; --target picks another (or an example).
# 1. Draft a profile with Claude (or use the setup screen in the dashboard)
python -m agentsignal.configgen "Acme" --url https://acme.com [--context job_description.txt]

# 2. Research prospects
python -m agentsignal.discover --where "New York" --days 90 --max 15   # or let it find leads
python -m agentsignal.run "Company A" "Company B"
python -m agentsignal.run --deep "Small Startup"   # wider search for low-visibility companies

# 3. Outreach plans + retargeting list for accounts that pass the gate
python -m agentsignal.abm

# After editing a profile by hand: re-score stored evidence without re-researching
python -m agentsignal.rescore

# Refresh the bundled demo data
python -m agentsignal.snapshot
```

## Deploying the demo
Push to GitHub, then create an app on [Streamlit Community Cloud](https://streamlit.io/cloud) pointing at `app.py`. No secrets are needed: with no Claude CLI or API key on the server, the app serves the example snapshot read-only. Visitors can still try different buying signals and preview the re-ranking.

## Results and lessons
See [`docs/case-study.md`](docs/case-study.md) (Mintive, 23 accounts) and [`docs/mintive-30-day-growth-plan.md`](docs/mintive-30-day-growth-plan.md).

**First discovery run (Mintive, SF Bay Area, Dec 2026):** 5 leads in 3 minutes (18 searches, 8 page reads), none of them on the original list. The top two went to full research. **Airwallex** scored Tier A (75): it runs autonomous coding agents with access to CI/CD and version control, and it ships an MCP server. **Bold.org** was disqualified at ~34 employees. Discovery couldn't see its size, so the size guardrail never fired. Hit rate so far: 1/2. Next fix: look up headcount before a lead is shown.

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
agentsignal/configgen.py   draft a profile from a company URL
agentsignal/discover.py    find companies showing your signals (discovery)
agentsignal/research.py    web research -> structured, verified evidence (subscription or API backend)
agentsignal/scoring.py     deterministic scoring
agentsignal/signal_library.py  common B2B buying signals + helpers for the signal editor
agentsignal/abm.py         outreach plans + retargeting export
agentsignal/claude_code.py headless Claude Code runner (subscription backend)
config/                    your profiles (gitignored)
examples/                  Mintive and Koah example profiles
demo/                      read-only demo snapshot
docs/                      case study, growth plan
```
