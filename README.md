# SEC Financial Analytics API

A Python REST API that transforms public-company filings from the U.S. Securities and Exchange Commission (SEC) into financial metrics and peer benchmarks.

## Features

- Retrieve company metadata and industry classification from SEC submissions.
- Pull quarterly and annual revenue and calculate revenue growth.
- Calculate net profit margins.
- Track R&D, sales and marketing, and general and administrative (G&A) spending where companies report those expenses as separate standard XBRL facts.
- Express each spending category as a percentage of revenue.
- Compare a company with a user-supplied peer group using median spending ratios.
- Interactive API documentation through FastAPI.

## Data source and limitations

The API uses the SEC's free EDGAR `companyfacts` and `submissions` JSON APIs. It does not provide stock prices, forecasts, or investment recommendations.

**Expense disclosure is not uniform.** Some companies report sales and marketing separately; others combine selling, general and administrative costs into one SG&A line. The API does not split a combined SG&A figure into categories. If a standard XBRL fact is unavailable for a company and period, the response returns `null` for that category rather than estimating it.

**How the peer benchmark works:** provide at least two peer tickers in addition to the company being analyzed. The API checks that all companies share the same first two digits of their SEC Standard Industrial Classification (SIC) code, then calculates the median of the supplied peers' spending as a percentage of revenue. This is a median of the selected peer group, **not** a census-wide median of every company in the sector. Fiscal year-end dates may differ, and the peer selection affects the result.

SEC company facts may be amended or restated in later filings. Cross-company comparisons should be interpreted with care because accounting policies, fiscal calendars, and disclosure practices can differ.

## Quick start

### Requirements

- Python 3.10+
- A contact email for the SEC request User-Agent

### Install

```bash
git clone https://github.com/alyssal012/sec-financial-analytics-api.git
cd sec-financial-analytics-api

python -m venv .venv
source .venv/bin/activate        # macOS/Linux
# .venv\Scripts\activate         # Windows

pip install -r requirements.txt
```

### Configure your SEC User-Agent

Copy `.env.example` to `.env` and replace the placeholder with your own contact email:

```bash
cp .env.example .env
```

Edit `.env`:

```env
SEC_USER_AGENT=FinancialAnalyticsAPI/1.0 your.email@domain.com
```

Do not commit `.env`. It is excluded by `.gitignore`. The SEC asks automated clients to identify themselves with a descriptive User-Agent.

### Run the API

```bash
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs for interactive API documentation.

## Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/` | API status |
| GET | `/company/{ticker}` | Company profile and SEC SIC classification |
| GET | `/company/{ticker}/revenue` | Quarterly or annual revenue |
| GET | `/growth/{ticker}` | Revenue growth |
| GET | `/company/{ticker}/margin` | Net profit margin |
| GET | `/company/{ticker}/spending` | R&D, sales/marketing, and G&A spending and ratios |
| GET | `/benchmark/{ticker}?peers=...` | Compare spending ratios with selected same-SIC peers |
| GET | `/compare` | Compare revenue, net income, or net profit margin |

## Example requests

```bash
# Revenue history
curl "http://127.0.0.1:8000/company/AAPL/revenue?period=annual"

# Revenue growth
curl "http://127.0.0.1:8000/growth/NKE?period=annual"

# Spending breakdown
curl "http://127.0.0.1:8000/company/MSFT/spending?period=annual"

# Compare Coca-Cola against two selected peers
curl "http://127.0.0.1:8000/benchmark/KO?peers=PEP,KDP&period=annual"

# Company profile, including SIC information
curl "http://127.0.0.1:8000/company/AAPL"
```

The peer tickers in the benchmark example are illustrative. The endpoint verifies their SIC grouping and returns an error if they do not share the required SIC major group.

## Spending metrics

For each available category, the API calculates:

\[
\text{Spending ratio} = \frac{\text{Expense}}{\text{Revenue}} \times 100
\]

The benchmark then calculates the median spending ratio across the supplied peer companies. The difference is reported in percentage points.

## Project structure

```text
sec-financial-analytics-api/
├── app/
│   ├── __init__.py
│   ├── main.py
│   ├── sec_client.py
│   └── metrics.py
├── tests/
│   ├── __init__.py
│   ├── test_api.py
│   └── test_metrics.py
├── .env.example
├── .gitignore
├── LICENSE
├── requirements.txt
└── README.md
```

## Tests

The test suite covers calculation helpers and API endpoints. Endpoint tests use mocked SEC responses, so they do not make network requests.

```bash
pytest
```

## Data sources

- SEC EDGAR API documentation: https://www.sec.gov/search-filings/edgar-application-programming-interfaces
- Company facts: `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json`
- Company submissions: `https://data.sec.gov/submissions/CIK##########.json`
- SEC ticker mapping: `https://www.sec.gov/files/company_tickers.json`

The client caches ticker mappings, submissions, and company facts in memory for one hour. Follow the SEC fair-access policy and avoid excessive automated requests.

## License

MIT. See `LICENSE`.


**Local configuration:** Keep your `.env` file on your own computer. Never upload `.env` or include it in a project archive shared with other people.
