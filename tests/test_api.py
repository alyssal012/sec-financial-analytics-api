from fastapi.testclient import TestClient

import app.main as main_module
from app.main import app


class FakeSECClient:
    def company(self, ticker):
        names = {"AAA": "Alpha Corp", "BBB": "Beta Corp", "CCC": "Gamma Corp"}
        if ticker not in names:
            raise KeyError(f"Ticker '{ticker}' was not found.")
        return {"ticker": ticker, "name": names[ticker], "cik": "0000000001"}

    def company_submissions(self, ticker):
        return {"sic": "2834", "sicDescription": "Pharmaceutical Preparations"}

    def company_facts(self, ticker):
        return {
            "facts": {"us-gaap": {
                "Revenues": {"units": {"USD": [
                    {"start": "2024-01-01", "end": "2024-12-31", "val": 1000,
                     "fy": 2024, "fp": "FY", "form": "10-K", "filed": "2025-02-01"}
                ]}},
                "NetIncomeLoss": {"units": {"USD": [
                    {"start": "2024-01-01", "end": "2024-12-31", "val": 100,
                     "fy": 2024, "fp": "FY", "form": "10-K", "filed": "2025-02-01"}
                ]}},
                "ResearchAndDevelopmentExpense": {"units": {"USD": [
                    {"start": "2024-01-01", "end": "2024-12-31", "val": 120,
                     "fy": 2024, "fp": "FY", "form": "10-K", "filed": "2025-02-01"}
                ]}},
                "SellingAndMarketingExpense": {"units": {"USD": [
                    {"start": "2024-01-01", "end": "2024-12-31", "val": 80,
                     "fy": 2024, "fp": "FY", "form": "10-K", "filed": "2025-02-01"}
                ]}},
                "GeneralAndAdministrativeExpense": {"units": {"USD": [
                    {"start": "2024-01-01", "end": "2024-12-31", "val": 50,
                     "fy": 2024, "fp": "FY", "form": "10-K", "filed": "2025-02-01"}
                ]}},
            }}
        }


client = TestClient(app)


def setup_function():
    main_module.get_sec_client = FakeSECClient


def test_root_endpoint():
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["status"] == "online"


def test_company_profile_endpoint():
    response = client.get("/company/AAA")
    assert response.status_code == 200
    assert response.json()["sic"] == "2834"


def test_revenue_endpoint():
    response = client.get("/company/AAA/revenue?period=annual")
    assert response.status_code == 200
    assert response.json()["data"][0]["value"] == 1000


def test_growth_endpoint_needs_two_periods():
    response = client.get("/growth/AAA?period=annual")
    assert response.status_code == 200
    assert response.json()["data"] == []


def test_margin_endpoint():
    response = client.get("/company/AAA/margin?period=annual")
    assert response.status_code == 200
    assert response.json()["data"][0]["net_profit_margin_percent"] == 10


def test_spending_endpoint():
    response = client.get("/company/AAA/spending?period=annual")
    assert response.status_code == 200
    row = response.json()["data"][0]
    assert row["spending_percent_of_revenue"]["research_and_development"] == 12
    assert row["spending_percent_of_revenue"]["sales_and_marketing"] == 8
    assert row["spending_percent_of_revenue"]["general_and_administrative"] == 5


def test_benchmark_endpoint():
    response = client.get("/benchmark/AAA?peers=BBB,CCC&period=annual")
    assert response.status_code == 200
    body = response.json()
    assert body["comparison"]["research_and_development"]["peer_median_percent_of_revenue"] == 12
    assert len(body["peer_group"]) == 2


def test_benchmark_rejects_different_sic_groups(monkeypatch):
    original = FakeSECClient.company_submissions

    def different_sic(self, ticker):
        data = original(self, ticker)
        if ticker == "CCC":
            data["sic"] = "3571"
        return data

    monkeypatch.setattr(FakeSECClient, "company_submissions", different_sic)
    response = client.get("/benchmark/AAA?peers=BBB,CCC")
    assert response.status_code == 422


def test_unknown_ticker_returns_404():
    response = client.get("/company/ZZZ")
    assert response.status_code == 404
