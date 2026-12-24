"""Conservative validation of Meta responses; never infer missing metrics as zero."""
import datetime as dt
import math
import re
from collections import Counter


class DataError(Exception):
    def __init__(self, message, kind="error"):
        super().__init__(message)
        self.kind = kind


def schema_error(message):
    return DataError("Meta data validation failed: " + message, "schema")


def objects(value, label):
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise schema_error(f"Expected a list of objects for {label}.")
    return value


def identifier(row, key):
    value = row.get(key)
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_]{1,128}", value):
        raise schema_error(f"Missing or invalid required field: {key}.")
    return value


def text_or(value, default):
    return value if isinstance(value, str) and value.strip() else default


def number(value):
    # Reject booleans, NaN, infinities, negatives and magnitudes unsafe for JS.
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return result if math.isfinite(result) and 0 <= result <= 2**53-1 else None


def entity_list(value, label, account=False):
    result = []
    for row in objects(value, label):
        key = identifier(row, "id")
        item = {"id": key, "name": text_or(row.get("name"), key)}
        if account:
            currency = row.get("currency")
            item["currency"] = currency if isinstance(currency, str) and re.fullmatch(r"[A-Z]{3}", currency) else ""
        result.append(item)
    return result


def normalize_report(campaign_data, raw, start, end, conversion):
    campaigns = []
    known = set()
    for c in objects(campaign_data, "campaigns"):
        cid = identifier(c, "id")
        if cid in known:
            raise schema_error("Duplicate campaign identifier.")
        campaigns.append(dict(id=cid, name=text_or(c.get("name"), cid), status=text_or(c.get("effective_status"), "UNKNOWN")))
        known.add(cid)
    seen = set()
    rows = []
    for r in objects(raw, "insights"):
        cid = identifier(r, "campaign_id")
        day = r.get("date_start")
        try:
            parsed = dt.date.fromisoformat(day) if isinstance(day, str) else None
            if parsed is None or day != parsed.isoformat() or not start <= parsed <= end:
                raise ValueError()
        except (ValueError, TypeError):
            raise schema_error("Missing, invalid or out-of-range required field: date_start.") from None
        if (cid, day) in seen:
            raise schema_error("Duplicate campaign/day observation; report blocked to prevent double counting.")
        seen.add((cid, day))
        if cid not in known:
            campaigns.append(dict(id=cid, name=text_or(r.get("campaign_name"), cid), status="UNKNOWN"))
            known.add(cid)
        row = dict(campaign_id=cid, date=day)
        issues = []
        for field in ("spend", "impressions", "clicks"):
            raw_value = r.get(field)
            row[field] = number(raw_value)
            if row[field] is None:
                issues.append((field, "missing" if raw_value is None or raw_value == "" else "invalid"))
        actions = r.get("actions")
        conversions = None
        if actions is None:
            reason = "missing"
        elif not isinstance(actions, list) or any(not isinstance(a, dict) or not isinstance(a.get("action_type"), str) or not a["action_type"].strip() for a in actions):
            reason = "invalid"
        else:
            matches = [number(a.get("value")) for a in actions if a["action_type"] == conversion]
            # Keep aliases separate. An absent action is not assumed to be zero.
            if not matches:
                reason = "action_not_reported"
            elif any(v is None for v in matches) or number(sum(matches)) is None:
                reason = "invalid"
            else:
                conversions = sum(matches)
        if conversions is None:
            issues.append(("conversions", reason))
        row["conversions"] = conversions
        row["_validation_issues"] = issues
        rows.append(row)
    return campaigns, rows


def warning_summary(rows):
    counts = Counter(issue for row in rows for issue in row.get("_validation_issues", ()))
    return [{"field": field, "reason": reason, "count": count} for (field, reason), count in sorted(counts.items())]
