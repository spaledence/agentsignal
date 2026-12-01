"""Research -> score -> save, shared by the CLI and the dashboard."""
from . import db
from .research import research_company
from .scoring import score_account


def research_and_save(company: str, cfg: dict, target: str, backend: str | None = None, progress=None,
                      depth: str = "standard"):
    record, evidence, notes, stats = research_company(
        company, cfg, backend=backend, progress=progress, depth=depth
    )
    score = score_account(
        evidence,
        cfg,
        is_existing_customer=record.is_existing_customer,
        is_competitor=record.is_competitor,
        employee_estimate=record.employee_estimate,
        company=record.company,
        domain=record.domain,
    )
    row_id = db.save(target, record, evidence, score, stats, notes)
    return row_id, record, evidence, score, stats
