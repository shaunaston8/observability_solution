"""Data minimisation before any exception context reaches the Anthropic API:
obligor names are pseudonymised and monetary amounts bucketed. What was
masked is logged (field + method, never raw values) and surfaced in the UI
as the "data minimised before LLM" badge."""
import copy
import hashlib

AMOUNT_FIELDS = {"financial_amount", "rwa_impact", "total_diff", "max_diff",
                 "valuation_amount"}
NAME_FIELDS = {"obligor_name", "name"}
ID_FIELDS = {"obligor_id"}


def pseudonym(value: str) -> str:
    return "Party-" + hashlib.sha1(value.encode("utf-8")).hexdigest()[:6].upper()


def bucket_amount(x) -> str:
    try:
        v = abs(float(x))
    except (TypeError, ValueError):
        return "unknown"
    for limit, label in [(1e5, "under 100K"), (1e6, "100K-1M"), (1e7, "1M-10M"),
                         (1e8, "10M-100M"), (1e9, "100M-1B")]:
        if v < limit:
            return label
    return "over 1B"


def mask_exception(exc: dict, detail: dict) -> tuple[dict, list[dict]]:
    """Returns (masked_context, mask_log)."""
    masked = copy.deepcopy(detail)
    log = []
    replacements = {}

    for field in list(masked.keys()):
        if field in NAME_FIELDS and isinstance(masked[field], str):
            replacements[masked[field]] = pseudonym(masked[field])
            masked[field] = replacements[masked[field]]
            log.append({"field": field, "method": "pseudonymised"})
        elif field in ID_FIELDS and isinstance(masked[field], str):
            replacements[masked[field]] = pseudonym(masked[field])
            masked[field] = replacements[masked[field]]
            log.append({"field": field, "method": "pseudonymised"})
        elif field in AMOUNT_FIELDS and masked[field] is not None:
            masked[field] = bucket_amount(masked[field])
            log.append({"field": field, "method": "amount_bucketed"})

    # cap record lists (volume minimisation) and scrub replaced ids from them
    if isinstance(masked.get("records"), list):
        recs = [replacements.get(r, r) for r in masked["records"][:10]]
        omitted = len(masked["records"]) - len(recs)
        masked["records"] = recs + ([f"...and {omitted} more"] if omitted > 0 else [])
        log.append({"field": "records", "method": "truncated_to_10"})

    title = exc.get("title", "")
    for original, repl in replacements.items():
        if original in title:
            title = title.replace(original, repl)
            log.append({"field": "title", "method": "pseudonymised"})
    masked["_title"] = title
    return masked, log
