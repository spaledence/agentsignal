"""AgentSignal dashboard.  Run:  streamlit run app.py

Describe what you sell, pick the buying signals that matter, and research companies for evidence
of them. The hosted demo (no claude CLI / API key, or AGENTSIGNAL_DEMO=1) is read-only.
"""
import json
import os

import streamlit as st

from agentsignal import claude_code, configgen, db, signal_library as lib
from agentsignal.abm import export_retargeting, generate_for_row, get_plan
from agentsignal.config import (DEMO_PROFILE, get_active, load_config, save_config, save_sections,
                                save_signals, set_active, unique_slug)
from agentsignal.models import ScoredEvidence
from agentsignal.rescore import rescore
from agentsignal.scoring import score_account
from agentsignal.discover import discover
from agentsignal.pipeline import research_and_save
from agentsignal.research import available_backends, default_backend

READONLY = os.environ.get("AGENTSIGNAL_READONLY") == "1" or db.USING_DEMO
st.set_page_config(page_title="AgentSignal", page_icon="📡", layout="wide",
                   initial_sidebar_state="collapsed" if db.USING_DEMO else "auto")

DEFAULT_PICKS = ["new_executive", "hiring_buyer_team", "job_post_mentions_problem", "recent_funding",
                 "public_pain", "layoffs_or_freeze"]


def _csv(text: str) -> list[str]:
    return [x.strip() for x in text.split(",") if x.strip()]


def _used_profiles() -> set[str]:
    with db.connect() as conn:
        return {r[0] for r in conn.execute("SELECT DISTINCT target FROM accounts")}


def _activate(slug: str) -> None:
    set_active(slug)
    for k in [k for k in st.session_state if str(k).startswith(("sig", "pick"))]:
        st.session_state.pop(k, None)
    st.rerun()


# ---------------- First run: what are you selling? ----------------
def onboarding() -> None:
    st.title("AgentSignal")
    st.markdown("#### Find companies showing buying intent for what you sell")
    st.markdown("Tell it what you sell and which buying signals matter. It researches any company on the "
                "public web, keeps only evidence it can verify (link, date, quote), scores the fit, "
                "and drafts outreach for the best accounts.")
    quick, draft = st.tabs(["Describe it (1 minute)", "Draft it from my website (Claude, ~3 minutes)"])
    with quick:
        with st.form("setup"):
            q_name = st.text_input("Product or company name", placeholder="e.g. Acme Analytics")
            q_one = st.text_area("What it does, in a sentence or two", height=70,
                                 placeholder="Product analytics for B2B SaaS teams that ...")
            c1, c2 = st.columns(2)
            q_titles = c1.text_input("Who buys it? (titles, comma-separated)", placeholder="VP Product, Head of Growth")
            q_pain = c2.text_input("What problem does it solve for them?")
            q_ind = st.text_input("Industries you sell into (optional, comma-separated)", placeholder="fintech, b2b saas")
            c1, c2 = st.columns(2)
            q_min = c1.number_input("Smallest company size (employees)", 0, 1_000_000, 50, step=10)
            q_max = c2.number_input("Largest company size (employees)", 0, 1_000_000, 5000, step=100)
            c1, c2 = st.columns(2)
            q_cust = c1.text_input("Existing customers to skip (optional)")
            q_comp = c2.text_input("Competitors to skip (optional)")
            q_sig = st.multiselect(
                "Buying signals to look for (you can change these anytime)", list(lib.LIBRARY), default=DEFAULT_PICKS,
                format_func=lambda k: f"{lib.LIBRARY[k]['category']} · {lib.LIBRARY[k]['label']}")
            go = st.form_submit_button("Start", type="primary")
        if go:
            if not q_name.strip() or not q_one.strip() or not q_sig:
                st.error("Name, what it does, and at least one signal are required.")
            else:
                slug = unique_slug(q_name, _used_profiles())
                save_config(slug, lib.blank_config(
                    q_name.strip(), q_one.strip(), buyer_titles=_csv(q_titles),
                    pain=q_pain.strip() or "the problem this product solves", industries=_csv(q_ind),
                    min_employees=int(q_min) or None, max_employees=int(q_max) or None,
                    existing_customers=_csv(q_cust), competitors=_csv(q_comp),
                    rows=[lib.row_from_library(k) for k in q_sig]),
                    header=f"# AgentSignal profile: {q_name.strip()}")
                _activate(slug)
    with draft:
        if not claude_code.available():
            st.caption("Needs the `claude` CLI installed and logged in. Use **Describe it** instead.")
            return
        st.caption("Claude researches your company and drafts the ideal customer, buying signals, weights and "
                   "buyer personas. You review before saving.")
        with st.form("draft"):
            nt_name = st.text_input("Company name")
            nt_url = st.text_input("Website (optional)", placeholder="https://...")
            nt_ctx = st.text_area("Anything else it should know (optional)", height=100,
                                  placeholder="Who you sell to, a job description, positioning notes...")
            nt_go = st.form_submit_button("Draft", type="primary")
        if nt_go and nt_name.strip():
            with st.status(f"Researching {nt_name}...", expanded=True) as status:
                try:
                    slug, text = configgen.generate(nt_name.strip(), nt_url.strip() or None,
                                                    nt_ctx.strip() or None, progress=st.write)
                    st.session_state["draft"] = (unique_slug(slug, _used_profiles()), text)
                    status.update(label="Draft ready. Review below.", state="complete")
                except Exception as e:
                    status.update(label="Drafting failed", state="error")
                    st.error(str(e))
        if st.session_state.get("draft"):
            slug, text = st.session_state["draft"]
            edited = st.text_area("Review and edit the draft", value=text, height=400)
            if st.button("Looks good, start", type="primary"):
                try:
                    configgen.save(slug, edited)
                    st.session_state.pop("draft")
                    _activate(slug)
                except Exception as e:
                    st.error(f"Invalid YAML: {e}")


TARGET = DEMO_PROFILE if db.USING_DEMO else get_active()
if TARGET is None:
    onboarding()
    st.stop()
cfg = load_config(TARGET)

st.title("📡 AgentSignal")
st.markdown("##### Find companies that are ready to buy what you sell, and show the proof.")
if db.USING_DEMO:
    st.markdown(f"**Live example:** real results from running it for **{cfg['company']['name']}**, a startup. "
                f":gray[{cfg['company']['one_liner']}]")
    steps = st.columns(3)
    for col, (title, text) in zip(steps, [
        ("1 · Describe what you sell",
         "Your product, your buyer, the company size you want, and the buying signals that matter: "
         "a new security hire, a job post describing your problem, a funding round, an AI rollout."),
        ("2 · Claude researches the web",
         "It finds companies showing those signals, or checks a list you give it. Every claim needs a "
         "link, a date and a quote, and every link is checked against what the searches actually returned."),
        ("3 · Ranked accounts + outreach",
         "Plain code, not the AI, turns the evidence into a 0-100 score from your signal weights. "
         "Accounts with enough proof get a ready-to-use outreach plan."),
    ]):
        with col.container(border=True):
            st.markdown(f"**{title}**")
            st.caption(text)
else:
    st.caption(f"Finding buyers for **{cfg['company']['name']}**: {cfg['company']['one_liner']}")

# ---------------- Your product ----------------
with st.sidebar:
    st.header("Your product")
    st.markdown(f"**{cfg['company']['name']}**" + ("  :gray[(example)]" if db.USING_DEMO else ""))
    st.caption(cfg["company"]["one_liner"])
    if not READONLY:
        with st.expander("Edit"):
            firmo = cfg.get("icp", {}).get("firmographics", {})
            with st.form("profile"):
                e_name = st.text_input("Name", cfg["company"]["name"])
                e_one = st.text_area("What it does", cfg["company"]["one_liner"], height=90)
                c1, c2 = st.columns(2)
                e_min = c1.number_input("Min employees", 0, 1_000_000, int(firmo.get("min_employees") or 0))
                e_max = c2.number_input("Max employees", 0, 1_000_000, int(firmo.get("max_employees") or 0))
                e_cust = st.text_input("Existing customers to skip", ", ".join(cfg["company"].get("existing_customers") or []))
                e_comp = st.text_input("Competitors to skip", ", ".join(cfg.get("icp", {}).get("competitors") or []))
                if st.form_submit_button("Save"):
                    cfg["company"].update(name=e_name.strip() or cfg["company"]["name"], one_liner=e_one.strip(),
                                          existing_customers=_csv(e_cust))
                    cfg.setdefault("icp", {}).setdefault("firmographics", {}).update(
                        min_employees=int(e_min) or None, max_employees=int(e_max) or None)
                    cfg["icp"]["competitors"] = _csv(e_comp)
                    save_sections(TARGET, cfg, ("company", "icp"))
                    rescore(TARGET)
                    st.rerun()
            st.caption("Buying signals are edited in the **Buying signals** tab.")
        with st.expander("Start over with a different product"):
            st.caption("Your current research is kept, but this dashboard will switch to a fresh setup.")
            if st.button("Start over"):
                set_active(None)
                for k in [k for k in st.session_state if str(k).startswith(("sig", "pick"))]:
                    st.session_state.pop(k, None)
                st.rerun()


# ---------------- Research companies (main page, top) ----------------
BACKEND_LABELS = {"claude_code": "Claude subscription (free)", "api": "Anthropic API (paid)"}


def _label(key: str) -> str:
    if key in lib.LIBRARY:
        return lib.LIBRARY[key]["label"]
    words = key.replace("_", " ").capitalize().split()
    return " ".join({"mcp": "MCP", "ai": "AI", "soc": "SOC", "abm": "ABM", "api": "API"}.get(w.lower(), w)
                    for w in words)


def run_research(todo: list[str], backend: str | None = None, deep: bool = False) -> list[str]:
    """Research each company in turn; returns the names that succeeded."""
    ok = []
    for n, company in enumerate(todo, 1):
        with st.status(f"({n}/{len(todo)}) Researching {company}...", expanded=len(todo) == 1) as status:
            try:
                _, rec, _, sc, stt = research_and_save(company, cfg, TARGET, backend=backend,
                                                       progress=st.write, depth="deep" if deep else "standard")
                status.update(label=f"{rec.company}: {sc.score}/100, Tier {sc.tier} ({stt.seconds:.0f}s)",
                              state="complete", expanded=False)
                st.session_state["pick"] = rec.company
                ok.append(company)
            except Exception as e:  # show any failure in the UI rather than crashing
                status.update(label=f"{company}: research failed", state="error")
                st.error(str(e))
    if ok:
        st.success("Done. See the **Accounts** tab, or **Account detail** for evidence and outreach.")
    return ok


def discovery_panel() -> None:
    pos_signals = [k for k in cfg["signals"] if k != "recency"]
    if READONLY:
        st.caption("Read-only demo: these are the results of a real discovery run. Claude searched for this "
                   "profile's buying signals and suggested companies, each with a sourced quote; leads "
                   "marked *researched* went on to full research (see their scores below).")
    elif not claude_code.available():
        st.caption("Discovery needs the `claude` CLI installed and logged in (runs on your Claude subscription).")
    else:
        st.caption("Claude searches for your buying signals (funding news, job boards, exec-hire announcements...) "
                   "and suggests companies showing them, each with a sourced quote. Leads with no verifiable "
                   "recent evidence are dropped. Takes 3-6 minutes.")
        with st.form("discover"):
            c1, c2, c3 = st.columns([3, 1, 1])
            where = c1.text_input("Location (optional)", placeholder="San Francisco Bay Area, New York")
            days = c2.selectbox("Evidence from the last", [30, 90, 180], index=1, format_func=lambda d: f"{d} days")
            max_leads = c3.slider("Max leads", 5, 25, 15)
            sigs = st.multiselect("Signals to search for", pos_signals, default=pos_signals, format_func=_label)
            extra = st.text_input("Anything else (optional)", placeholder="e.g. Series A-C only, B2B companies, no agencies")
            go = st.form_submit_button("Find companies", type="primary")
        if go and sigs:
            with st.status("Searching for companies showing your signals...", expanded=True) as status:
                try:
                    out = discover(TARGET, cfg, days=days, max_leads=max_leads, where=where.strip() or None,
                                   extra=extra.strip() or None, signals=sigs, progress=st.write)
                    status.update(label=f"Found {out['stats']['kept']} leads "
                                        f"({out['stats']['seconds']}s, {out['stats']['searches']} searches)",
                                  state="complete", expanded=False)
                except Exception as e:
                    status.update(label="Discovery failed", state="error")
                    st.error(str(e))

    last = db.last_discovery(TARGET)
    if last:
        stt = json.loads(last["stats_json"])
        drops = ", ".join(f"{v} {k}" for k, v in stt.get("dropped", {}).items())
        st.caption(f"Last search: {stt['raw_leads']} candidates suggested, {stt['kept']} kept"
                   + (f". Dropped: {drops}." if drops else ".")
                   + (f"  \nNotes: {stt['notes']}" if stt.get("notes") else ""))
    hits, total = db.discovery_hit_rate(TARGET)
    if total:
        st.caption(f"**Discovery hit rate:** {hits}/{total} researched leads reached Tier A or B.")

    leads = db.list_leads(TARGET, None if READONLY else "new")
    if not leads:
        if last:
            st.caption("No open leads. Run another search, or change your location or signals.")
        return
    table = []
    for r in leads:
        l = json.loads(r["lead_json"])
        table.append({"Research": False, "Status": r["status"], "Company": l["company"], "Why now": l["why_now"],
                      "Signals": ", ".join(_label(s) for s in l["signals"]),
                      "Strength": l["strength"],
                      "Newest": f"{l['newest_days']}d ago" if l.get("newest_days") is not None else "undated",
                      "Location": l.get("location") or "", "Source": l["evidence"][0]["source_url"]})
    if READONLY:
        st.dataframe([{k: v for k, v in t.items() if k != "Research"} for t in table], hide_index=True,
                     width="stretch", column_config={"Source": st.column_config.LinkColumn(display_text="open")})
    else:
        st.markdown(f"**{len(leads)} leads to review.** Tick the ones worth full research.")
        table = [{k: v for k, v in t.items() if k != "Status"} for t in table]
    edited = [] if READONLY else st.data_editor(
        table, hide_index=True, width="stretch", key=f"leads-{TARGET}-{leads[0]['id']}-{len(leads)}",
        disabled=["Company", "Why now", "Signals", "Strength", "Newest", "Location", "Source"],
        column_config={"Research": st.column_config.CheckboxColumn(width="small"),
                       "Source": st.column_config.LinkColumn(display_text="open"),
                       "Strength": st.column_config.NumberColumn(help="Sum of your weights for the distinct "
                                                                 "signals found, + recency")})
    if not READONLY:
        chosen = [r for r, e in zip(leads, edited) if e["Research"]]
        c1, c2, _ = st.columns([2, 2, 3])
        if c1.button(f"Research selected ({len(chosen)})", type="primary", disabled=not chosen):
            done = run_research([r["company"] for r in chosen])
            db.set_lead_status([r["id"] for r in chosen if r["company"] in done], "researched")
            st.rerun()
        if c2.button(f"Dismiss selected ({len(chosen)})", disabled=not chosen,
                     help="Dismissed companies won't be suggested again"):
            db.set_lead_status([r["id"] for r in chosen], "dismissed")
            st.rerun()
    with st.expander("Evidence for each lead"):
        for r in leads:
            l = json.loads(r["lead_json"])
            st.markdown(f"**{l['company']}**" + (f" · {l['domain']}" if l.get("domain") else "")
                        + (f" · ~{l['employee_estimate']:,} employees" if l.get("employee_estimate") else ""))
            for e in l["evidence"]:
                st.markdown(f"- *{_label(e['signal'])}* · {e.get('published_date') or 'undated'}: "
                            f"\"{e['quote']}\" [source]({e['source_url']})")


# ---------------- Find / research companies (main page, top) ----------------
if READONLY:
    st.caption("Read-only demo: research is switched off, but everything below is real output. "
               "Try changing the weights in **Buying signals** to see the ranking change.")
else:
    with st.container(border=True):
        st.markdown("#### 🔎 Find and research companies")
        t_find, t_list = st.tabs(["Find companies for me", "I have a list"])
        with t_find:
            discovery_panel()
        with t_list:
            with st.form("research"):
                c1, c2 = st.columns([3, 2])
                names = c1.text_area("Companies to research (one per line or comma-separated)", height=100,
                                     placeholder="Plaid\nRamp\nNotion")
                backends = available_backends()
                backend = c2.radio("Run on", backends, index=backends.index(default_backend()),
                                   format_func=lambda b: BACKEND_LABELS.get(b, b))
                deep = c2.checkbox("Dig deeper (slower; for small or low-profile companies)")
                go = st.form_submit_button("Research", type="primary")
            st.caption("About 1 minute per company (2-3 with Dig deeper). Results appear in the Accounts tab below.")
            if go:
                run_research([n.strip() for n in names.replace(",", "\n").splitlines() if n.strip()],
                             backend=backend, deep=deep)

# ---------------- Buying signals editor ----------------


def _lines(text: str) -> list[str]:
    return [x.strip(" -") for x in text.splitlines() if x.strip(" -")]


def signals_editor(accounts: list[dict]) -> None:
    rk, lk, pfx = f"sigrows-{TARGET}", f"siglib-{TARGET}", f"sig-{TARGET}-"
    if rk not in st.session_state:
        st.session_state[rk] = lib.rows_from_config(cfg)
    rows = st.session_state[rk]

    def _reset():
        for k in [k for k in st.session_state if str(k).startswith(pfx)] + [rk, lk]:
            st.session_state.pop(k, None)

    def _remove(key: str):
        st.session_state[rk] = [r for r in st.session_state[rk] if r["key"] != key]
        if key in st.session_state.get(lk, []):
            st.session_state[lk] = [k for k in st.session_state[lk] if k != key]

    st.markdown(f"Choose what makes an account a good fit for **{cfg['company']['name']}**. "
                "Claude looks for public evidence of each signal; Python turns the weights into points.")
    if READONLY:
        st.info("Demo mode: try different signals and weights and preview how the ranking would change. "
                "Saving is disabled.")

    # 1. pick from the library
    st.markdown("#### Common B2B / SaaS buying signals")
    picked = st.multiselect(
        "Add or remove signals", list(lib.LIBRARY), key=lk,
        default=[r["key"] for r in rows if r["key"] in lib.LIBRARY],
        format_func=lambda k: f"{lib.LIBRARY[k]['category']} · {lib.LIBRARY[k]['label']}",
        help="Signals SF / NY growth and sales teams commonly track. Each comes with a definition "
             "of what counts and what doesn't, which you can edit below.",
    )
    have = {r["key"] for r in rows}
    rows[:] = [r for r in rows if r["key"] not in lib.LIBRARY or r["key"] in picked]
    rows.extend(lib.row_from_library(k) for k in picked if k not in have)

    # 2. write your own
    with st.expander("✏️ Write your own signal"):
        with st.form(f"{pfx}custom", clear_on_submit=True):
            c_name = st.text_input("Signal name", placeholder="e.g. Hiring a first DevRel")
            c_kind = st.radio("Type", ["positive", "negative"], horizontal=True,
                              format_func=lambda k: "Good sign (adds points)" if k == "positive"
                              else "Bad sign (subtracts points)")
            c_why = st.text_area("What it means and why it matters", height=70,
                                 placeholder="They're investing in developer adoption, so they need ...")
            c_ex = st.text_area("Examples of evidence (one per line)", height=70,
                                placeholder="job post for a Developer Advocate\nlaunch of a developer docs site")
            c_no = st.text_area("Does NOT count (one per line, optional)", height=50)
            if st.form_submit_button("Add signal"):
                if c_name.strip() and c_why.strip():
                    key = lib.slugify(c_name)
                    if key in {r["key"] for r in rows} or key in lib.LIBRARY:
                        key += "_custom"
                    rows.append({"key": key, "kind": c_kind, "weight": 15,
                                 "why": c_why.strip(), "examples": _lines(c_ex), "does_not_count": _lines(c_no)})
                    st.rerun()
                else:
                    st.error("Name and description are required.")

    # 3. tune weights / definitions
    st.markdown("#### Your signals")
    if not rows:
        st.warning("No signals selected.")
        return
    for r in rows:
        neg = r["kind"] == "negative"
        c1, c2, c3 = st.columns([5, 4, 1])
        c1.markdown(f"**{_label(r['key'])}**" + ("  :red[negative]" if neg else "")
                    + ("" if r["key"] in lib.LIBRARY else "  :gray[custom]"))
        c1.caption(r["why"])
        if neg:
            r["weight"] = c2.slider("Penalty (points)", 5, 40, int(min(max(r["weight"], 5), 40)), step=5,
                                    key=f"{pfx}w-{r['key']}")
        else:
            r["weight"] = c2.slider("Weight", 1, 40, int(min(max(r["weight"], 1), 40)),
                                    key=f"{pfx}w-{r['key']}")
        c3.button("✕", key=f"{pfx}rm-{r['key']}", on_click=_remove, args=(r["key"],),
                  help="Remove this signal")
        with st.expander("Edit what counts", expanded=False):
            r["why"] = st.text_area("Why it matters", r["why"], key=f"{pfx}why-{r['key']}", height=70)
            r["examples"] = _lines(st.text_area("Counts as evidence (one per line)", "\n".join(r["examples"]),
                                                key=f"{pfx}ex-{r['key']}", height=80))
            r["does_not_count"] = _lines(st.text_area("Does NOT count (one per line)",
                                                      "\n".join(r["does_not_count"]),
                                                      key=f"{pfx}no-{r['key']}", height=60))

    recency = cfg["signals"].get("recency", {}).get("weight", 10)
    new_cfg = lib.apply_rows(cfg, rows, recency_weight=recency)

    # 4. resulting points + ranking preview
    st.markdown("#### Resulting points")
    pts = [{"Signal": _label(k), "Points": v["weight"]} for k, v in new_cfg["signals"].items()]
    pts += [{"Signal": _label(k) + " (negative)", "Points": -v["penalty"]}
            for k, v in new_cfg["negative_signals"].items()]
    st.dataframe(pts, hide_index=True, width="stretch")
    st.caption(f"Weights are relative: positive signals are scaled so they add up to {100 - recency}, plus {recency} for recency. "
               f"Tier A at {cfg['tiers']['A']}+, Tier B at {cfg['tiers']['B']}+.")

    if accounts:
        st.markdown("#### How the ranking would change")
        preview = []
        for a in accounts:
            rec = a["record"]
            ns = score_account([ScoredEvidence(**e) for e in a["evidence"]], new_cfg,
                               is_existing_customer=rec.get("is_existing_customer", False),
                               is_competitor=rec.get("is_competitor", False),
                               employee_estimate=rec.get("employee_estimate"),
                               company=rec["company"], domain=rec.get("domain"))
            preview.append({"Company": rec["company"], "Now": a["score"]["score"], "Tier now": a["score"]["tier"],
                            "New": ns.score, "New tier": ns.tier, "Change": ns.score - a["score"]["score"]})
        preview.sort(key=lambda x: -x["New"])
        st.dataframe(preview, hide_index=True, width="stretch")
        fresh = [k for k in list(new_cfg["signals"]) + list(new_cfg["negative_signals"])
                 if k != "recency" and k not in cfg["signals"] and k not in cfg.get("negative_signals", {})]
        if fresh:
            st.caption(f"New signals ({', '.join(_label(k) for k in fresh)}) have no evidence yet, so they "
                       "add 0 points until accounts are re-researched (Dig deeper, or research them again).")

    if not READONLY:
        c1, c2 = st.columns(2)
        if c1.button("Save signals", type="primary", key=f"{pfx}save"):
            save_signals(TARGET, new_cfg)
            if accounts:
                rescore(TARGET)
            _reset()
            st.session_state["sig_saved"] = bool(accounts)
            st.rerun()
        c2.button("Discard changes", key=f"{pfx}reset", on_click=_reset)
        saved = st.session_state.pop("sig_saved", None)
        if saved is not None:
            st.success("Saved. Stored accounts were re-scored with the new signals." if saved else
                       "Saved. Next: enter companies in **Research companies** at the top of the page.")


rows = db.latest_accounts(TARGET)
accounts = []
for r in rows:
    accounts.append({
        "row": r,
        "record": json.loads(r["record_json"]),
        "evidence": json.loads(r["evidence_json"]),
        "score": json.loads(r["score_json"]),
        "stats": json.loads(r["stats_json"]),
    })

if not accounts:
    st.info("No accounts yet. Check your buying signals below, then enter companies in **Research companies** above.")
    signals_editor(accounts)
    st.stop()

# ---------------- Headline numbers + top accounts ----------------
def _short(text: str, n: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + "…"


_discovered = {lib.slugify(r["company"]) for r in db.list_leads(TARGET, "researched")}
tiers = [a["score"]["tier"] for a in accounts]
ev_all = [e for a in accounts for e in a["evidence"]]
api_costs = [a["stats"].get("est_api_cost_usd") or a["stats"]["cost_usd"] for a in accounts]
m = st.columns(5)
m[0].metric("Companies researched", len(accounts))
m[1].metric("Tier A (strong fit)", tiers.count("A"))
m[2].metric("Ready for outreach", sum(a["score"]["passes_quality_gate"] for a in accounts),
            help="At least 2 sourced signals and Tier B or better")
m[3].metric("Evidence links verified", f"{sum(e['verified'] for e in ev_all) / max(len(ev_all), 1):.0%}",
            help="Share of cited links that appeared in the AI's own search results")
m[4].metric("Cost per company", f"~${sum(api_costs) / max(len(api_costs), 1):.2f}",
            help="API-equivalent cost. Run on a Claude subscription, it's $0 extra.")

top = [a for a in accounts if a["score"]["passes_quality_gate"]][:3]
if top:
    st.markdown("#### Top accounts right now")
    for col, a in zip(st.columns(len(top)), top):
        rec, s = a["record"], a["score"]
        plan = get_plan(a["row"]["id"])
        best = max((e for e in a["evidence"] if e["verified"]),
                   key=lambda e: s["breakdown"].get(e["signal"], 0), default=None)
        with col.container(border=True):
            st.markdown(f"### {rec['company']}")
            st.markdown(f":blue-badge[Tier {s['tier']} · {s['score']}/100]"
                        + (" :violet-badge[🔎 found by discovery]" if lib.slugify(rec["company"]) in _discovered else ""))
            st.markdown(f"**Why now:** {_short(plan['why_now'] if plan else rec['summary'], 230)}")
            if best:
                st.markdown(f"> {_short(best['quote'], 170)}")
                st.caption(f"{_label(best['signal'])} · {best.get('published_date') or 'undated'} · "
                           f"[source]({best['source_url']})")
            if plan:
                em = plan["email_sequence"][0]
                with st.expander(f"Draft email: {em['subject']}"):
                    st.text(em["body"])
    st.caption("Full evidence, the signal checklist and the complete outreach plan are in **Account detail**.")

tab_accounts, tab_detail, *tab_leads, tab_signals, tab_metrics, tab_method = st.tabs(
    ["All accounts", "Account detail"] + (["Discovered leads"] if READONLY and db.last_discovery(TARGET) else [])
    + ["Buying signals", "Run metrics", "How it works"]
)

with tab_signals:
    signals_editor(accounts)

if tab_leads:
    with tab_leads[0]:
        discovery_panel()

# ---------------- Accounts ----------------
with tab_accounts:
    table = []
    for a in accounts:
        s, rec = a["score"], a["record"]
        strongest = [k for k, v in sorted(s["breakdown"].items(), key=lambda kv: -kv[1]) if v > 0 and k != "recency"]
        table.append({
            "Company": rec["company"],
            "Score": s["score"],
            "Tier": s["tier"],
            "Outreach": "✓ ready" if s["passes_quality_gate"] else "",
            "Signals found": ", ".join(_label(k) for k in strongest),
            "Industry": _short((rec.get("industry") or "").split("(")[0], 45),
            "Newest evidence": s.get("newest_signal_date") or "",
        })
    st.dataframe(table, hide_index=True, width="stretch", height=min(38 * len(table) + 40, 600),
                 column_config={
                     "Score": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%d"),
                     "Tier": st.column_config.TextColumn(width="small"),
                     "Signals found": st.column_config.TextColumn(width="large"),
                 })

    csv_path = export_retargeting(TARGET)
    if csv_path:
        with open(csv_path, "rb") as f:
            st.download_button("Download retargeting audience (CSV for LinkedIn matched audiences)",
                               f.read(), file_name=os.path.basename(csv_path), mime="text/csv")

# ---------------- Detail ----------------
with tab_detail:
    names = [a["record"]["company"] for a in accounts]
    want = st.session_state.get("pick")
    default_idx = next((i for i, n in enumerate(names) if want and n.lower() == want.lower()), 0)
    pick = st.selectbox("Account", names, index=default_idx)
    a = next(x for x in accounts if x["record"]["company"] == pick)
    rec, s, row = a["record"], a["score"], a["row"]

    left, right = st.columns([2, 1])
    with left:
        st.subheader(f"{rec['company']}  ·  {s['score']}/100  ·  Tier {s['tier']}")
        if s.get("disqualified_reason"):
            st.error(f"Disqualified: {s['disqualified_reason']}")
        for flag in rec.get("disqualifier_flags") or []:
            st.warning(f"Possible disqualifier: {flag}")
        if s.get("possible_competitor"):
            st.warning("The model flagged this as a possible competitor. If it is, add it under "
                       "**Your product → Edit → Competitors to skip**.")
        st.write(rec["summary"])
        meta = [rec.get("domain"), rec.get("industry"),
                f"~{rec['employee_estimate']:,} employees" if rec.get("employee_estimate") else None]
        st.caption(" · ".join(m for m in meta if m))
        if rec.get("primary_persona"):
            st.markdown(f"**Primary buyer:** `{rec['primary_persona']}` — {rec.get('persona_reasoning') or ''}")

        st.markdown("#### Signal checklist")
        ICON = {"found": "✅ Found", "not_found": "❌ Searched, nothing found",
                "unconfirmed": "❓ Lead, not confirmed"}
        checks = {c["signal"]: c for c in rec.get("signal_checks", [])}
        all_signals = [k for k in cfg["signals"] if k != "recency"] + list(cfg.get("negative_signals", {}))
        check_rows = []
        for k in all_signals:
            c = checks.get(k)
            pts = s["breakdown"].get(k, 0)
            if c:
                status, note = ICON.get(c["status"], c["status"]), c["note"]
            else:  # older runs didn't record checks
                status, note = ("✅ Found" if pts else "— not recorded (older run)"), ""
            if c and c["status"] == "found" and pts == 0:
                note = f"{note} [scored 0: evidence unverified or older than the max age]"
            check_rows.append({"Signal": _label(k) + (" (negative)" if k in cfg.get("negative_signals", {}) else ""),
                               "Result": status, "Points": pts, "What was checked": note})
        st.dataframe(check_rows, hide_index=True, width="stretch")

        st.markdown("#### Evidence")
        if not a["evidence"]:
            st.caption("No verifiable evidence found. See the checklist above for what was searched.")
        for e in a["evidence"]:
            badge = "✅ verified" if e["verified"] else "⚠️ unverified (URL not in search results; not scored)"
            neg = " (negative)" if e["signal"] in cfg.get("negative_signals", {}) else ""
            with st.container(border=True):
                st.markdown(f"**{_label(e['signal'])}{neg}** · {e['source_type']} · {e.get('published_date') or 'undated'} · {badge}")
                st.markdown(f"> {e['quote']}")
                st.caption(e["claim"])
                st.markdown(f"[{e['source_url']}]({e['source_url']})")

        if rec.get("open_questions"):
            st.markdown("#### Open questions for a human")
            for q in rec["open_questions"]:
                st.markdown(f"- {q}")

        plan = get_plan(row["id"])
        st.markdown("#### ABM plan")
        if not s["passes_quality_gate"]:
            st.caption("No plan: quality gate not met (fewer than 2 sourced signals or disqualified).")
        elif not READONLY and st.button("Regenerate ABM plan" if plan else "Generate ABM plan",
                                        key=f"abm-{row['id']}", type="secondary" if plan else "primary"):
            with st.spinner("Writing the plan (about 1 minute)..."):
                try:
                    generate_for_row(row, cfg)
                    st.rerun()
                except Exception as e:
                    st.error(str(e))
        if s["passes_quality_gate"] and not plan:
            st.caption("No plan yet." if not READONLY else "No plan generated for this account.")
        elif plan:
            st.markdown(f"**Persona:** {plan['primary_persona']} ({', '.join(plan['target_titles'])})")
            st.markdown(f"**Why now:** {plan['why_now']}")
            st.markdown(f"**Angle:** {plan['messaging_angle']}")
            for i, em in enumerate(plan["email_sequence"], 1):
                with st.expander(f"Email {i}: {em['subject']}"):
                    st.text(em["body"])
            with st.expander("LinkedIn"):
                st.markdown(f"**Connection note:** {plan['linkedin_connection_note']}")
                st.markdown(f"**Follow-up:** {plan['linkedin_followup']}")
            st.markdown(f"**Content asset:** {plan['content_asset']}")
            st.markdown(f"**Channels:** {plan['channel_notes']}")
            st.markdown(f"**Retargeting audience:** {'yes' if plan['retargeting_audience'] else 'no'}")
            st.markdown("**Risks / objections:**\n" + "\n".join(f"- {x}" for x in plan["risks"]))

        with st.expander("Research notes"):
            notes = row["notes"] or ""
            if notes.lstrip().startswith("{"):
                st.caption("Notes weren't captured for this older run. Use Dig deeper to re-research.")
            else:
                st.markdown(notes)

    with right:
        if not READONLY:
            st.markdown("#### Dig deeper")
            st.caption(f"Re-research with ~14 searches and wider sources (job boards, LinkedIn, "
                       "founder posts, podcasts, trust page). Best for companies with little public info.")
            if st.button("Dig deeper", key=f"deep-{row['id']}"):
                with st.status(f"Deep research on {rec['company']}...", expanded=True) as status:
                    try:
                        _, nrec, _, nsc, nst = research_and_save(
                            rec["company"], cfg, TARGET, progress=st.write, depth="deep"
                        )
                        status.update(label=f"{nrec.company}: {nsc.score}/100, Tier {nsc.tier} "
                                            f"(was {s['score']})", state="complete")
                        st.session_state["pick"] = nrec.company
                        st.rerun()
                    except Exception as e:
                        status.update(label="Deep research failed", state="error")
                        st.error(str(e))
        st.markdown("#### Score breakdown")
        st.dataframe(
            [{"Signal": _label(k), "Points": v} for k, v in s["breakdown"].items() if v],
            hide_index=True, width="stretch",
        )
        st.caption(f"{s['sourced_signals']} sourced signals · quality gate "
                   f"{'PASS' if s['passes_quality_gate'] else 'not met'}")

        st.markdown("#### Manual review")
        options = ["", "A", "B", "C", "DQ"]
        current = row["human_tier"] or ""
        if READONLY:
            st.caption(f"Reviewer's tier: {current or 'not reviewed'}")
        else:
            with st.form(f"review-{row['id']}"):
                ht = st.selectbox("Your tier", options, index=options.index(current))
                hn = st.text_area("Notes", value=row["human_notes"] or "")
                if st.form_submit_button("Save review"):
                    db.set_review(row["id"], ht or None, hn)
                    st.success("Saved")
                    st.rerun()

        st.markdown("#### Run cost")
        st.caption(f"billed ${a['stats']['cost_usd']:.3f} (API-equivalent "
                   f"${a['stats'].get('est_api_cost_usd') or a['stats']['cost_usd']:.3f}) · "
                   f"{a['stats'].get('backend', 'api')} · {a['stats']['seconds']}s · "
                   f"{a['stats']['web_searches']} searches · {a['stats'].get('depth', 'standard')} depth")

# ---------------- Metrics ----------------
with tab_metrics:
    costs = [a["stats"].get("est_api_cost_usd") or a["stats"]["cost_usd"] for a in accounts]
    billed = [a["stats"]["cost_usd"] for a in accounts]
    secs = [a["stats"]["seconds"] for a in accounts]
    ev = [e for a in accounts for e in a["evidence"]]
    reviewed = [a for a in accounts if a["row"]["human_tier"]]
    agree = sum(1 for a in reviewed if a["row"]["human_tier"] == a["score"]["tier"])

    c = st.columns(4)
    c[0].metric("Avg API-equivalent cost / account", f"${sum(costs)/len(costs):.2f}")
    c[1].metric("Avg research time", f"{sum(secs)/len(secs):.0f}s")
    c[2].metric("Evidence URLs verified", f"{sum(e['verified'] for e in ev)}/{len(ev)}")
    c[3].metric("Model vs human tier agreement",
                f"{agree}/{len(reviewed)}" if reviewed else "no reviews yet")
    hits, total = db.discovery_hit_rate(TARGET)
    c = st.columns(4)
    c[0].metric("Total actually billed", f"${sum(billed):.2f}")
    c[1].metric("Discovery hit rate", f"{hits}/{total}" if total else "no discovered leads researched yet",
                help="Of the leads found by discovery that you researched, how many reached Tier A or B")

    st.markdown("#### Which sources produce evidence")
    by_type: dict[str, int] = {}
    for e in ev:
        if e["verified"]:
            by_type[e["source_type"]] = by_type.get(e["source_type"], 0) + 1
    st.bar_chart(by_type)

    if reviewed:
        st.markdown("#### Disagreements")
        st.dataframe(
            [{"Company": a["record"]["company"], "Model": a["score"]["tier"],
              "Human": a["row"]["human_tier"], "Notes": a["row"]["human_notes"]}
             for a in reviewed if a["row"]["human_tier"] != a["score"]["tier"]],
            hide_index=True, width="stretch",
        )

# ---------------- Methodology ----------------
with tab_method:
    st.markdown("""
**What this demo shows**

A growth or sales team usually works from cold lists. The signs that a company is ready to buy are public,
but scattered: a job post that describes your exact problem, a new security leader, a funding round, an AI
rollout. AgentSignal finds those signs, proves each one with a link, date and quote, and ranks companies by
them. The example here is Mintive, which sells security controls for AI agents: it looks for companies putting
AI agents into production with access to sensitive systems.

**How an account is scored**
1. Claude searches job posts, engineering blogs, GitHub, talks and news, and reads the best pages.
2. Each piece of evidence must include a source URL, date and verbatim quote.
3. Every URL is checked against the pages the search tools actually returned. Unverified evidence scores zero.
4. Points come from fixed weights in the config, not from the model's opinion. Evidence older than the max age is ignored.
5. **Quality gate:** no outreach is drafted unless an account has at least 2 sourced signals.
""")
    st.markdown("**Signal weights**")
    st.dataframe(
        [{"Signal": _label(k), "Points": v["weight"], "Why": v["why"]} for k, v in cfg["signals"].items()]
        + [{"Signal": _label(k), "Points": -v["penalty"], "Why": v["why"]}
           for k, v in cfg.get("negative_signals", {}).items()],
        hide_index=True, width="stretch",
    )
    st.caption("Weights are starting assumptions, not validated predictors. They are adjusted based on manual review.")
