"""FastAPI endpoints for public-company financial analysis."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query

from app.metrics import (
    REVENUE_TAGS,
    NET_INCOME_TAGS,
    SPENDING_TAGS,
    revenue_series,
    net_income_series,
    spending_series,
    profit_margin,
    growth_rate,
    spending_as_revenue_percent,
    sector_medians,
)
from app.sec_client import SECDataError, get_sec_client

app = FastAPI(
    title="SEC Financial Analytics API",
    description="Financial statement analysis using public SEC EDGAR XBRL filings.",
    version="1.1.0",
)


def _facts(ticker: str):
    client = get_sec_client()
    try:
        company = client.company(ticker)
        facts = client.company_facts(ticker)
        return company, facts
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except SECDataError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


def _company_metadata(ticker: str) -> dict:
    client = get_sec_client()
    try:
        company = client.company(ticker)
        submissions = client.company_submissions(ticker)
        company["sic"] = submissions.get("sic")
        company["sic_description"] = submissions.get("sicDescription")
        return company
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except SECDataError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


def _latest_by_end(series: list[dict]) -> dict[str, dict]:
    return {row["period_end"]: row for row in series}


def _spending_snapshot(ticker: str, period: str) -> dict:
    company, facts = _facts(ticker)
    try:
        revenues = revenue_series(facts, period)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=f"{ticker}: {exc}") from exc
    if not revenues:
        raise HTTPException(status_code=404, detail=f"No {period} revenue data found for {ticker}.")

    revenue = revenues[-1]
    spending = spending_series(facts, period)
    values = {}
    percentages = {}
    unavailable = []
    for category in SPENDING_TAGS:
        matching = _latest_by_end(spending[category]).get(revenue["period_end"])
        if matching is None:
            values[category] = None
            percentages[category] = None
            unavailable.append(category)
        else:
            values[category] = matching["value"]
            percentages[category] = round(
                spending_as_revenue_percent(matching["value"], revenue["value"]), 2
            )
    return {
        "ticker": company["ticker"],
        "company": company["name"],
        "period": period,
        "period_end": revenue["period_end"],
        "revenue": revenue["value"],
        "spending": values,
        "spending_percent_of_revenue": percentages,
        "unavailable_categories": unavailable,
    }


@app.get("/")
def root():
    return {
        "name": "SEC Financial Analytics API",
        "status": "online",
        "data_source": "SEC EDGAR companyfacts",
        "docs": "/docs",
    }


@app.get("/company/{ticker}")
def company_profile(ticker: str):
    company = _company_metadata(ticker)
    return {**company, "data_source": "SEC EDGAR company submissions"}


@app.get("/company/{ticker}/revenue")
def company_revenue(
    ticker: str,
    period: str = Query("quarterly", pattern="^(quarterly|annual)$"),
    limit: int = Query(8, ge=1, le=40),
):
    company, facts = _facts(ticker)
    try:
        data = revenue_series(facts, period)[-limit:]
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "ticker": company["ticker"], "company": company["name"],
        "period": period, "unit": "USD", "metric": "revenue",
        "xbrl_tag": data[-1]["tag"] if data else None,
        "data": data, "data_source": "SEC EDGAR companyfacts",
    }


@app.get("/growth/{ticker}")
def revenue_growth(
    ticker: str,
    period: str = Query("annual", pattern="^(quarterly|annual)$"),
    limit: int = Query(8, ge=1, le=40),
):
    company, facts = _facts(ticker)
    try:
        series = revenue_series(facts, period)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    results = []
    for previous, current in zip(series, series[1:]):
        try:
            rate = growth_rate(current["value"], previous["value"])
        except ValueError:
            continue
        results.append({
            "period_end": current["period_end"],
            "previous_period_end": previous["period_end"],
            "revenue": current["value"],
            "previous_revenue": previous["value"],
            "growth_percent": round(rate, 2),
        })
    return {
        "ticker": company["ticker"], "company": company["name"],
        "period": period, "metric": "revenue_growth", "unit": "percent",
        "data": results[-limit:],
        "data_source": "SEC EDGAR companyfacts; growth calculated by this API",
    }


@app.get("/company/{ticker}/margin")
def company_margin(
    ticker: str,
    period: str = Query("annual", pattern="^(quarterly|annual)$"),
    limit: int = Query(8, ge=1, le=40),
):
    company, facts = _facts(ticker)
    try:
        revenues = revenue_series(facts, period)
        incomes = net_income_series(facts, period)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    income_by_end = _latest_by_end(incomes)
    results = []
    for revenue in revenues:
        income = income_by_end.get(revenue["period_end"])
        if income and revenue["value"] != 0:
            results.append({
                "period_end": revenue["period_end"],
                "revenue": revenue["value"],
                "net_income": income["value"],
                "net_profit_margin_percent": round(
                    profit_margin(revenue["value"], income["value"]), 2
                ),
            })
    return {
        "ticker": company["ticker"], "company": company["name"],
        "period": period, "metric": "net_profit_margin",
        "data": results[-limit:], "data_source": "SEC EDGAR companyfacts",
    }


@app.get("/company/{ticker}/spending")
def company_spending(
    ticker: str,
    period: str = Query("annual", pattern="^(quarterly|annual)$"),
    limit: int = Query(5, ge=1, le=20),
):
    company, facts = _facts(ticker)
    try:
        revenues = revenue_series(facts, period)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    spending = spending_series(facts, period)
    data = []
    for revenue in revenues[-limit:]:
        row = {
            "period_end": revenue["period_end"],
            "revenue": revenue["value"],
            "spending": {},
            "spending_percent_of_revenue": {},
        }
        for category in SPENDING_TAGS:
            match = _latest_by_end(spending[category]).get(revenue["period_end"])
            row["spending"][category] = match["value"] if match else None
            row["spending_percent_of_revenue"][category] = (
                round(spending_as_revenue_percent(match["value"], revenue["value"]), 2)
                if match else None
            )
        data.append(row)
    return {
        "ticker": company["ticker"], "company": company["name"],
        "period": period, "unit": "USD",
        "categories": list(SPENDING_TAGS),
        "data": data,
        "note": "A null value means the issuer did not report a matching standard XBRL fact for that period. SG&A is not treated as separate sales/marketing and G&A.",
        "data_source": "SEC EDGAR companyfacts",
    }


@app.get("/benchmark/{ticker}")
def spending_benchmark(
    ticker: str,
    peers: str = Query(..., description="Comma-separated same-industry peer tickers"),
    period: str = Query("annual", pattern="^(quarterly|annual)$"),
):
    symbols = list(dict.fromkeys(
        [ticker.strip().upper()] +
        [value.strip().upper() for value in peers.split(",") if value.strip()]
    ))
    if len(symbols) < 3 or len(symbols) > 11:
        raise HTTPException(
            status_code=400,
            detail="Provide the subject company and between 2 and 10 peer tickers.",
        )

    metadata = {}
    for symbol in symbols:
        metadata[symbol] = _company_metadata(symbol)
    sic_codes = {str(item.get("sic") or "")[:2] for item in metadata.values()}
    if "" in sic_codes:
        raise HTTPException(status_code=422, detail="SEC SIC metadata is missing for one or more companies.")
    if len(sic_codes) != 1:
        raise HTTPException(
            status_code=422,
            detail="All companies must share the same two-digit SIC major group for this benchmark.",
        )

    snapshots = []
    for symbol in symbols:
        snapshots.append(_spending_snapshot(symbol, period))
    subject = snapshots[0]
    peer_snapshots = snapshots[1:]
    medians = sector_medians(peer_snapshots)

    comparison = {}
    for category in SPENDING_TAGS:
        company_value = subject["spending_percent_of_revenue"][category]
        sector_median = medians[category]
        comparison[category] = {
            "company_percent_of_revenue": company_value,
            "peer_median_percent_of_revenue": sector_median,
            "difference_from_peer_median_percentage_points": (
                round(company_value - sector_median, 2)
                if company_value is not None and sector_median is not None else None
            ),
            "peer_observations": sum(
                1 for peer in peer_snapshots
                if peer["spending_percent_of_revenue"][category] is not None
            ),
        }

    return {
        "ticker": subject["ticker"],
        "company": subject["company"],
        "period": period,
        "period_end": subject["period_end"],
        "sic_major_group": next(iter(sic_codes)),
        "sic_description": metadata[subject["ticker"]].get("sic_description"),
        "peer_group": [
            {"ticker": peer["ticker"], "company": peer["company"], "period_end": peer["period_end"]}
            for peer in peer_snapshots
        ],
        "comparison": comparison,
        "methodology": (
            "Peer medians are calculated from the explicitly supplied peer tickers "
            "that share the subject company's first two SIC digits. They are not "
            "medians of every company in the sector. Fiscal year-end dates may differ."
        ),
        "data_source": "SEC EDGAR companyfacts and company submissions",
    }


@app.get("/compare")
def compare_companies(
    tickers: str = Query(..., description="Comma-separated ticker symbols, e.g. KO,PEP"),
    metric: str = Query("margin", pattern="^(revenue|net_income|margin)$"),
    period: str = Query("annual", pattern="^(quarterly|annual)$"),
):
    symbols = list(dict.fromkeys(t.strip().upper() for t in tickers.split(",") if t.strip()))
    if not 2 <= len(symbols) <= 10:
        raise HTTPException(status_code=400, detail="Provide between 2 and 10 distinct ticker symbols.")
    results = []
    for symbol in symbols:
        company, facts = _facts(symbol)
        try:
            if metric == "revenue":
                series = revenue_series(facts, period)
                value = series[-1]["value"] if series else None
                period_end = series[-1]["period_end"] if series else None
            elif metric == "net_income":
                series = net_income_series(facts, period)
                value = series[-1]["value"] if series else None
                period_end = series[-1]["period_end"] if series else None
            else:
                revenues = revenue_series(facts, period)
                incomes = net_income_series(facts, period)
                income_by_end = _latest_by_end(incomes)
                pairs = [(r, income_by_end[r["period_end"]]) for r in revenues if r["period_end"] in income_by_end]
                if pairs:
                    latest_revenue, latest_income = pairs[-1]
                    value = round(profit_margin(latest_revenue["value"], latest_income["value"]), 2)
                    period_end = latest_revenue["period_end"]
                else:
                    value, period_end = None, None
        except LookupError:
            value, period_end = None, None
        results.append({
            "ticker": symbol, "company": company["name"], "metric": metric,
            "value": value, "period_end": period_end,
            "unit": "percent" if metric == "margin" else "USD",
        })
    return {
        "metric": metric, "period": period, "results": results,
        "note": "Latest available reported period for each company; fiscal period-end dates may differ.",
        "data_source": "SEC EDGAR companyfacts",
    }
