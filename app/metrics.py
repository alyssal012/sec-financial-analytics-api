"""Financial fact extraction and metric calculations for SEC XBRL data."""
from __future__ import annotations

from datetime import date, timedelta
from statistics import median
from typing import Any

REVENUE_TAGS = (
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "Revenues",
    "SalesRevenueNet",
    "SalesRevenueGoodsNet",
    "SalesRevenueServicesNet",
)
NET_INCOME_TAGS = ("NetIncomeLoss", "ProfitLoss")
OPERATING_INCOME_TAGS = ("OperatingIncomeLoss",)
SPENDING_TAGS = {
    "research_and_development": ("ResearchAndDevelopmentExpense",),
    "sales_and_marketing": ("SellingAndMarketingExpense", "MarketingExpense"),
    "general_and_administrative": ("GeneralAndAdministrativeExpense",),
}


def _days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days + 1


def _unit_rows(facts: dict[str, Any], tags: tuple[str, ...]) -> tuple[str, list[dict[str, Any]]]:
    gaap = facts.get("facts", {}).get("us-gaap", {})
    for tag in tags:
        concept = gaap.get(tag)
        if not concept:
            continue
        units = concept.get("units", {})
        unit = "USD" if "USD" in units else next(iter(units), None)
        if unit and units[unit]:
            return tag, units[unit]
    raise LookupError(f"No supported XBRL fact found. Tags checked: {', '.join(tags)}")


def _original_reports(rows: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    """Map each (start, end) period to the earliest filing that reported it.

    Later filings repeat older figures for comparison, and SEC's fy/fp fields
    describe the filing, not the period. The first filing to report a period
    carries the correct fiscal year and fiscal period labels for it.
    """
    originals: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        start, end, filed = row.get("start"), row.get("end"), row.get("filed")
        if not start or not end or not filed:
            continue
        key = (start, end)
        if key not in originals or filed < originals[key]["filed"]:
            originals[key] = row
    return originals


def extract_periods(
    facts: dict[str, Any],
    tags: tuple[str, ...],
    period: str = "quarterly",
) -> list[dict[str, Any]]:
    """Return reported quarter/year observations, preferring the latest filing."""
    if period not in {"quarterly", "annual"}:
        raise ValueError("period must be 'quarterly' or 'annual'")

    tag, rows = _unit_rows(facts, tags)
    originals = _original_reports(rows)
    candidates: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        start, end = row.get("start"), row.get("end")
        if not start or not end or row.get("form") not in {"10-Q", "10-K", "20-F", "40-F"}:
            continue
        duration = _days(start, end)
        if period == "annual" and not 330 <= duration <= 380:
            continue
        if period == "quarterly" and not 70 <= duration <= 110:
            continue
        key = (start, end)
        if key not in candidates or row.get("filed", "") > candidates[key].get("filed", ""):
            candidates[key] = row

    observations = [
        {
            "period_start": start,
            "period_end": end,
            "value": row["val"],
            "fiscal_year": originals.get((start, end), row).get("fy"),
            "fiscal_period": originals.get((start, end), row).get("fp"),
            "filed": row.get("filed"),
            "form": row.get("form"),
            "tag": tag,
        }
        for (start, end), row in candidates.items()
    ]
    # Derive standalone Q2/Q3 values from cumulative year-to-date facts.
    # Match the same fiscal-year start date and subtract the latest earlier
    # cumulative observation, rather than relying on fp labels (which can
    # identify both a standalone quarter and a YTD fact).
    if period == "quarterly":
        ytd_rows = [
            row for row in rows
            if row.get("start") and row.get("end")
            and row.get("form") == "10-Q"
            and 110 < _days(row["start"], row["end"]) < 300
        ]
        for row in ytd_rows:
            prior = [
                candidate for candidate in rows
                if candidate.get("start") == row.get("start")
                and candidate.get("end")
                and candidate.get("end") < row.get("end")
                and candidate.get("form") == "10-Q"
                and 70 < _days(candidate["start"], candidate["end"]) < _days(row["start"], row["end"])
                and 70 <= (date.fromisoformat(row["end"]) - date.fromisoformat(candidate["end"])).days <= 110
            ]
            if not prior:
                continue
            previous = max(prior, key=lambda candidate: candidate["end"])
            labels = originals.get((row["start"], row["end"]), row)
            observations.append({
                "period_start": (date.fromisoformat(previous["end"]) + timedelta(days=1)).isoformat(),
                "period_end": row["end"],
                "value": row["val"] - previous["val"],
                "fiscal_year": labels.get("fy"),
                "fiscal_period": labels.get("fp"),
                "filed": row.get("filed"),
                "form": row.get("form"),
                "tag": tag,
                "derived": True,
            })

    unique: dict[str, dict[str, Any]] = {}
    for item in observations:
        end = item["period_end"]
        if end not in unique or item.get("filed", "") > unique[end].get("filed", ""):
            unique[end] = item
    return sorted(unique.values(), key=lambda item: item["period_end"])


def revenue_series(facts: dict[str, Any], period: str = "quarterly") -> list[dict[str, Any]]:
    return extract_periods(facts, REVENUE_TAGS, period)


def net_income_series(facts: dict[str, Any], period: str = "annual") -> list[dict[str, Any]]:
    return extract_periods(facts, NET_INCOME_TAGS, period)


def spending_series(facts: dict[str, Any], period: str = "annual") -> dict[str, list[dict[str, Any]]]:
    """Return available spending categories; unavailable categories are omitted."""
    result = {}
    for category, tags in SPENDING_TAGS.items():
        try:
            result[category] = extract_periods(facts, tags, period)
        except LookupError:
            result[category] = []
    return result


def profit_margin(revenue: float, net_income: float) -> float:
    if revenue == 0:
        raise ValueError("Revenue cannot be zero when calculating profit margin.")
    return (net_income / revenue) * 100


def growth_rate(current: float, previous: float) -> float:
    if previous == 0:
        raise ValueError("Previous-period revenue cannot be zero.")
    return ((current - previous) / abs(previous)) * 100


def spending_as_revenue_percent(spending: float, revenue: float) -> float:
    if revenue <= 0:
        raise ValueError("Revenue must be positive to calculate spending as a percentage of revenue.")
    return (spending / revenue) * 100


def sector_medians(peer_metrics: list[dict[str, Any]]) -> dict[str, float | None]:
    """Calculate medians across the supplied same-SIC peer companies."""
    output = {}
    for category in SPENDING_TAGS:
        values = [
            item["spending_percent_of_revenue"][category]
            for item in peer_metrics
            if item.get("spending_percent_of_revenue", {}).get(category) is not None
        ]
        output[category] = round(median(values), 2) if values else None
    return output
