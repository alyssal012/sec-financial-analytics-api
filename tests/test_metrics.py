import pytest

from app.metrics import (
    growth_rate, profit_margin, extract_periods,
    spending_as_revenue_percent, sector_medians,
)


def test_profit_margin():
    assert profit_margin(200, 30) == 15


def test_growth_rate():
    assert growth_rate(120, 100) == 20


def test_zero_revenue_is_rejected():
    with pytest.raises(ValueError):
        profit_margin(0, 10)


def test_zero_previous_revenue_is_rejected():
    with pytest.raises(ValueError):
        growth_rate(10, 0)


def test_spending_as_percent_of_revenue():
    assert spending_as_revenue_percent(25, 100) == 25


def test_zero_revenue_rejected_for_spending_ratio():
    with pytest.raises(ValueError):
        spending_as_revenue_percent(25, 0)


def test_sector_median_ignores_missing_values():
    peers = [
        {"spending_percent_of_revenue": {"research_and_development": 10}},
        {"spending_percent_of_revenue": {"research_and_development": 14}},
        {"spending_percent_of_revenue": {"research_and_development": None}},
    ]
    assert sector_medians(peers)["research_and_development"] == 12


def test_extracts_quarterly_revenue_fact():
    sample = {
        "facts": {"us-gaap": {"Revenues": {"units": {"USD": [{
            "start": "2025-01-01", "end": "2025-03-31", "val": 100,
            "fy": 2025, "fp": "Q1", "form": "10-Q", "filed": "2025-05-01",
        }]}}}}
    }
    result = extract_periods(sample, ("Revenues",), "quarterly")
    assert len(result) == 1
    assert result[0]["value"] == 100
    assert result[0]["period_end"] == "2025-03-31"

def test_q3_ytd_uses_prior_six_month_cumulative_value():
    sample = {
        "facts": {"us-gaap": {"Revenues": {"units": {"USD": [
            {
                "start": "2025-01-01", "end": "2025-03-31", "val": 100,
                "fy": 2025, "fp": "Q1", "form": "10-Q", "filed": "2025-05-01",
            },
            {
                "start": "2025-04-01", "end": "2025-06-30", "val": 110,
                "fy": 2025, "fp": "Q2", "form": "10-Q", "filed": "2025-08-01",
            },
            {
                "start": "2025-01-01", "end": "2025-06-30", "val": 210,
                "fy": 2025, "fp": "Q2", "form": "10-Q", "filed": "2025-08-01",
            },
            {
                "start": "2025-01-01", "end": "2025-09-30", "val": 330,
                "fy": 2025, "fp": "Q3", "form": "10-Q", "filed": "2025-11-01",
            },
        ]}}}}
    }
    result = extract_periods(sample, ("Revenues",), "quarterly")
    q3 = next(item for item in result if item["period_end"] == "2025-09-30")
    assert q3["value"] == 120
    assert q3["derived"] is True



def test_restated_value_from_latest_filing_wins():
    sample = {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [
        {"start": "2024-01-01", "end": "2024-12-31", "val": 900,
         "fy": 2024, "fp": "FY", "form": "10-K", "filed": "2025-02-01"},
        {"start": "2024-01-01", "end": "2024-12-31", "val": 1000,
         "fy": 2025, "fp": "FY", "form": "10-K", "filed": "2026-02-01"},
    ]}}}}}
    result = extract_periods(sample, ("Revenues",), "annual")
    assert result[0]["value"] == 1000
    assert result[0]["filed"] == "2026-02-01"


def test_fiscal_year_label_comes_from_original_report():
    sample = {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [
        {"start": "2018-09-30", "end": "2019-09-28", "val": 260,
         "fy": 2019, "fp": "FY", "form": "10-K", "filed": "2019-10-31"},
        {"start": "2018-09-30", "end": "2019-09-28", "val": 260,
         "fy": 2021, "fp": "FY", "form": "10-K", "filed": "2021-10-29"},
    ]}}}}}
    result = extract_periods(sample, ("Revenues",), "annual")
    assert result[0]["fiscal_year"] == 2019
    assert result[0]["filed"] == "2021-10-29"
