# Banking Data Platform

A banking analytics platform built from five connected projects on real public data:
data engineering, business intelligence, statistics, machine learning and an AI agent.
Projects 1, 2 and 5 share one SQL Server warehouse (`BankDW`): the pipeline builds it, the dashboard reports on it, the agent answers questions on it.
Projects 3 and 4 use their own datasets, because the loan data has no customer history (needed for churn) and no clean application-time view (needed for a credit model).

```
 Lending Club CSVs ──► Python + bcp ──► SQL Server (raw → staging → star schema) ──► Power BI dashboard
                                                          │
                                                          └──► AI agent: question in English ──► read-only SQL ──► answer + the SQL used
 Bank churn data   ──► statistical tests, segmentation, survival analysis (Kaplan-Meier, Cox) ──► retention plan
 Credit applications ──► scorecard, LightGBM, explainability, fairness ──► approve / decline with reason codes
```

| # | Project | Area | Main tools | Status |
|---|---------|------|-----------|--------|
| 1 | [Loan Data Pipeline](01_loan_pipeline/) | Data engineering, warehousing | SQL Server, T-SQL, Python (loader), data quality tests | Done |
| 2 | [Loan Portfolio Dashboard](02_portfolio_dashboard/) | BI, credit risk reporting | Power BI, DAX, row-level security | Done |
| 3 | [Churn & Survival Analysis](03_churn_survival/) | Statistics | SciPy, statsmodels, scikit-learn, lifelines | Done |
| 4 | [Credit Risk Prediction](04_credit_risk_model/) | Machine learning, explainability | scikit-learn, LightGBM, SHAP, fairlearn | Done |
| 5 | [Ask BankDW: AI data-analyst agent](05_ai_analyst_agent/) | AI agent | Python, LLM tool calling (Groq, OpenAI-compatible API), read-only SQL, evaluation | Done |

## Highlights
- **Pipeline:** 2.26M loans and 27.6M rejected applications cleaned into a tested star schema (19 PASS / 2 WARN / 0 FAIL data quality tests).
- **Dashboard:** every number reconciled against independent SQL; expected loss $1.43bn on $9.51bn exposure; stress test and regional security.
- **Churn:** a leaking column found and excluded; Cox model shows 3+ products leave at 7.4x the rate of 2-product customers; targeting the riskiest 20% reaches 60% of leavers.
- **Credit risk:** LightGBM champion AUC 0.91 (vs scorecard 0.85), calibrated, explained per applicant with reason codes, passes the 4/5ths fairness test.
- **AI agent:** answers questions in English with the bank's own KPI definitions and read-only SQL, showing the SQL it ran; 20 of 20 on an exam checked against the reconciled dashboard (4/4 on requests it must refuse, including prompt injection) and 10 of 10 on hold-out questions (all 8 never-seen ones right), with every number in an answer checked against the query results and every mistake analysed and fixed by general rules.

## Data sources (not stored in this repo)

| Project | Dataset | Source | Why this dataset |
|---|---|---|---|
| 1, 2, 5 | Lending Club accepted (2.26M) and rejected (27.6M) loans, 2007-2018 | Kaggle: `wordsforthewise/lending-club` | Real lender data with dates, states, payments, recoveries and rejected applications: what a pipeline and a risk dashboard need |
| 3 | Bank Customer Churn (10,000 customers) | Kaggle: `radheshyamkollipara/bank-customer-churn` | Customers, tenure and an exit flag: what survival analysis needs |
| 4 | Credit Risk Dataset (32,581 loans) | Kaggle: `laotse/credit-risk-dataset` | Applicant details and a default flag, without lender-side history |

Real bank customer data is never public; these are the closest public equivalents, and each project states its data limits.

## Setup (Windows)

```powershell
copy .env.example .env               # SQL Server connection settings (Windows login)
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
Each project folder has its own README with how to run it, and Python projects have their own `requirements.txt`.
