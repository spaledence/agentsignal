"""AgentSignal dashboard.  Run:  streamlit run app.py

Set AGENTSIGNAL_READONLY=1 when hosting publicly: visitors can browse results but not
start new research (which would run on the owner's Claude subscription or API credits).
"""
import json
import os

import streamlit as st

from agentsignal import claude_code, configgen, db
from agentsignal.abm import export_retargeting, generate_for_row, get_plan
from agentsignal.config import DEFAULT_TARGET, list_targets, load_config
from agentsignal.pipeline import research_and_save
from agentsignal.research import available_backends, default_backend

READONLY = os.environ.get("AGENTSIGNAL_READONLY") == "1" or db.USING_DEMO
st.set_page_config(page_title="AgentSignal", layout="wide")

# ---------------- Target (whose customers are we looking for?) ----------------
targets = list_targets()
with st.sidebar:
    st.header("Selling for")
    default = st.session_state.pop("new_target", None) or DEFAULT_TARGET
    TARGET = st.selectbox(
        "Target company", targets, index=targets.index(default) if default in targets else 0,
        format_func=lambda t: load_config(t)["company"]["name"],
        help="Each target has its own ICP, signals and weights in config/<target>.yaml",
    )
cfg = load_config(TARGET)

st.title("AgentSignal")
st.caption(f"Finding and qualifying customers for **{cfg['company']['name']}**: {cfg['company']['one_liner']}  \n"
           "Claude gathers sourced evidence; scores are computed deterministically from the config.")

# ---------------- New target ----------------
if not READONLY and claude_code.available():
    with st.sidebar.expander("➕ New target company"):
        st.caption("Claude researches the company and drafts its ICP, buying signals, weights and "
                   "personas. You review and edit before saving. Takes 2-4 minutes.")
        with st.form("newtarget"):
            nt_name = st.text_input("Company name", placeholder="e.g. Linear")
            nt_url = st.text_input("Website (optional)", placeholder="https://...")
            nt_ctx = st.text_area("Extra context (optional)", placeholder="Paste a job description, "
                                  "your notes on who they sell to, etc.", height=100)
            nt_go = st.form_submit_button("Draft config")
        if nt_go and nt_name.strip():
            with st.status(f"Researching {nt_name}...", expanded=True) as status:
                try:
                    slug, text = configgen.generate(nt_name.strip(), nt_url.strip() or None,
                                                    nt_ctx.strip() or None, progress=st.write)
                    st.session_state["draft"] = (slug, text)
                    status.update(label="Draft ready. Review below.", state="complete")
                except Exception as e:
                    status.update(label="Drafting failed", state="error")
                    st.error(str(e))
        if st.session_state.get("draft"):
            slug, text = st.session_state["draft"]
            new_slug = st.text_input("Config name", value=slug)
            edited = st.text_area("Review and edit", value=text, height=400)
            if st.button("Save target", type="primary"):
                try:
                    configgen.save(new_slug, edited)
                    st.session_state.pop("draft")
                    st.session_state["new_target"] = new_slug
                    st.rerun()
                except Exception as e:
                    st.error(f"Invalid YAML: {e}")

# ---------------- Research a company ----------------
BACKEND_LABELS = {"claude_code": "Claude subscription (free)", "api": "Anthropic API (paid)"}
with st.sidebar:
    st.header("Research a company")
    if READONLY:
        st.caption("Research is disabled in this hosted demo. Browse the accounts already researched.")
    else:
        with st.form("research"):
            company = st.text_input("Company name", placeholder="e.g. Plaid")
            backends = available_backends()
            backend = st.radio("Run on", backends, index=backends.index(default_backend()),
                               format_func=lambda b: BACKEND_LABELS.get(b, b))
            go = st.form_submit_button("Research", type="primary")
        if go and company.strip():
            with st.status(f"Researching {company}...", expanded=True) as status:
                try:
                    _, rec, _, sc, stt = research_and_save(
                        company.strip(), cfg, TARGET, backend=backend, progress=st.write
                    )
                    status.update(label=f"{rec.company}: {sc.score}/100, Tier {sc.tier} "
                                        f"({stt.seconds:.0f}s)", state="complete")
                    st.session_state["pick"] = rec.company
                except Exception as e:  # show any failure in the UI rather than crashing
                    status.update(label="Research failed", state="error")
                    st.error(str(e))
            if st.session_state.get("pick"):
                st.success("Saved. Open the Account detail tab.")
        st.caption("Takes about 1 minute. Results are saved and appear in the tabs.")

rows = db.latest_accounts(TARGET)
if not rows:
    st.info("No accounts yet. Use **Research a company** in the sidebar.")
    st.stop()

accounts = []
for r in rows:
    accounts.append({
        "row": r,
        "record": json.loads(r["record_json"]),
        "evidence": json.loads(r["evidence_json"]),
        "score": json.loads(r["score_json"]),
        "stats": json.loads(r["stats_json"]),
    })

tab_accounts, tab_detail, tab_metrics, tab_method = st.tabs(
    ["Accounts", "Account detail", "Run metrics", "Methodology"]
)

# ---------------- Accounts ----------------
with tab_accounts:
    tiers = [a["score"]["tier"] for a in accounts]
    c = st.columns(5)
    c[0].metric("Accounts researched", len(accounts))
    c[1].metric("Tier A", tiers.count("A"))
    c[2].metric("Tier B", tiers.count("B"))
    c[3].metric("Passed quality gate", sum(a["score"]["passes_quality_gate"] for a in accounts))
    c[4].metric("Human-reviewed", sum(1 for a in accounts if a["row"]["human_tier"]))

    table = []
    for a in accounts:
        s, rec = a["score"], a["record"]
        strongest = [k for k, v in s["breakdown"].items() if v > 0 and k != "recency"]
        table.append({
            "Company": rec["company"],
            "Score": s["score"],
            "Tier": s["tier"],
            "Gate": "PASS" if s["passes_quality_gate"] else "-",
            "Industry": rec.get("industry") or "",
            "Signals": ", ".join(strongest),
            "Persona": rec.get("primary_persona") or "",
            "Newest signal": s.get("newest_signal_date") or "",
            "Human tier": a["row"]["human_tier"] or "",
        })
    st.dataframe(table, hide_index=True, width="stretch")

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
            st.warning("The model flagged this as a possible competitor. If it is, add it to "
                       "`icp.competitors` in the config and run `python -m agentsignal.rescore`.")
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
            check_rows.append({"Signal": k + (" (negative)" if k in cfg.get("negative_signals", {}) else ""),
                               "Result": status, "Points": pts, "What was checked": note})
        st.dataframe(check_rows, hide_index=True, width="stretch")

        st.markdown("#### Evidence")
        if not a["evidence"]:
            st.caption("No verifiable evidence found. See the checklist above for what was searched.")
        for e in a["evidence"]:
            badge = "✅ verified" if e["verified"] else "⚠️ unverified (URL not in search results; not scored)"
            neg = " (negative)" if e["signal"] in cfg.get("negative_signals", {}) else ""
            with st.container(border=True):
                st.markdown(f"**{e['signal']}{neg}** · {e['source_type']} · {e.get('published_date') or 'undated'} · {badge}")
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
            [{"Signal": k, "Points": v} for k, v in s["breakdown"].items() if v],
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
    st.metric("Total actually billed", f"${sum(billed):.2f}")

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
**How an account is scored**
1. Claude searches job posts, engineering blogs, GitHub, talks and news, and reads the best pages.
2. Each piece of evidence must include a source URL, date and verbatim quote.
3. Every URL is checked against the pages the search tools actually returned. Unverified evidence scores zero.
4. Points come from fixed weights in the config, not from the model's opinion. Evidence older than the max age is ignored.
5. **Quality gate:** no outreach is drafted unless an account has at least 2 sourced signals.
""")
    st.markdown("**Signal weights**")
    st.dataframe(
        [{"Signal": k, "Points": v["weight"], "Why": v["why"]} for k, v in cfg["signals"].items()]
        + [{"Signal": k, "Points": -v["penalty"], "Why": v["why"]}
           for k, v in cfg.get("negative_signals", {}).items()],
        hide_index=True, width="stretch",
    )
    st.caption("Weights are starting assumptions, not validated predictors. They are adjusted based on manual review.")
