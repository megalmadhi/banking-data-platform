# Project 2 - Loan Portfolio Dashboard (Power BI)

An interactive Power BI dashboard for a bank's **credit risk team**, built on the star schema from
[Project 1](../01_loan_pipeline/README.md) (SQL Server, database `BankDW`): 2.26M loans, $34.0bn lent, 27.6M rejected applications.

Every headline number is reconciled against an independent SQL query.

![Overview](images/page1_overview.png)

## Pages

| Page | The question it answers | Main visuals |
|---|---|---|
| **Overview** | How big is the book and how risky, in 30 seconds? | 6 KPI cards, lending per year, default rate per year (final vs not final), money and expected loss per grade, IFRS 9 stage table |
| **Risk by grade** | Did the interest rate pay for the risk? | grade → sub-grade matrix (drill down), default rate vs interest per grade |
| **Who and where** | Which borrowers and places default more? | purpose ranking, borrower-trait chart (pick a trait), state KPIs + histogram, concentration (top-5 share, HHI, treemap) |
| **Vintages** | Which issue years can we already judge? | % finished per year with an 85% maturity line, default by year and term, approval rate |
| **Stress test** | What if defaults are higher than history? | slider (+0-200%), expected loss history vs stressed, per grade |

| Risk by grade | Stress test |
|---|---|
| ![Risk by grade](images/page2_risk_by_grade.png) | ![Stress test](images/page5_stress_test.png) |

More: [Who and where](images/page3_who_and_where.png) · [Vintages](images/page4_vintages.png) · [Model (star schema)](images/model_view.png) · [Row-level security, viewed as South](images/rls_view_as_south.png) · [All pages as PDF](loan_portfolio.pdf)

## Key findings

1. **Default rate rises with every grade**: A 5.6% → G 46.4% (loans issued 2007-2015, finished). Interest rises too (7.1% → 28.1%), but not fast enough at the bottom: grade E sub-grades **lost money** overall (−2% to −5% of what was lent) even at 23-24% interest.
2. **When a loan defaults, ~89% of what was owed is lost, for every grade**: the grade predicts *whether* a loan defaults, not *how much* is lost.
3. **Expected loss = $1.43bn (15.1% of the $9.51bn still owed)**; grade C is the biggest share (the biggest risky grade, not the riskiest).
4. **Young years can't be judged yet**: 2016-2017 look worse and 2018 better than they will end, because few of their loans have finished. Only 2007-2015 (85%+ finished) are used for default rates.
5. **60-month loans default far more than 36-month loans** in every mature year.
6. **The platform became much stricter**: approval rate 15.05% (2013) → 4.96% (2018).
7. **Location matters far less than grade**: of the 47 states with 1,000+ loans, 35 (3 in 4) sit between 15% and 21% default, around a bank-wide 18.5%. Riskiest to safest state is 13.3 points (Nebraska 25.6% → District of Columbia); between grades A and G it's 41 points. The book is not concentrated: top 5 states hold 41% of exposure, HHI 0.05.
8. **Small-business loans default most (27.2%)**, wedding and car loans least (12-13%).

## How it was built (and why)

| Choice | Why |
|---|---|
| Import mode on the Project 1 star schema, 17 lean columns of `fact_loan` | Fast (every visual < 0.4 s on 2.26M rows), file 110 MB → 74 MB |
| All numbers as **DAX measures** in one `_Measures` table; implicit sums switched off | One definition per KPI, no accidental "Sum of interest rate" |
| **Reconciliation** of every measure vs SQL (`sql/02_reconciliation.sql`, R1-R5) | Caught a filter on the wrong visual and an empty input table before any page was built |
| Maturity rule: default rates only for 2007-2015 | Unfinished years are biased (bad loans end early) |
| Expected loss = PD × LGD × EAD per grade | The standard credit-risk formula; the stress test multiplies PD |
| **Row-level security**: 4 roles (US Census regions), one rule on `dim_state` | One report, each regional manager sees only their region; tested with *View as* |
| Design: one question per page, red only for losses, grey for "not final", one colour family per page | Colour carries meaning, so the eye finds risk first; bars, lines and cards because lengths and positions are compared most accurately |

## How to open it

`loan_portfolio.pbix` is not in the repository (it contains the data). Instead:
1. Build the warehouse with [Project 1](../01_loan_pipeline/README.md) and run `sql/01_rejected_monthly_view.sql`.
2. Open **`loan_portfolio.pbit`** (the report without data) in Power BI Desktop → it connects to `localhost` / `BankDW` and loads the data.
3. Optional check: run `sql/02_reconciliation.sql` in SSMS and compare with the cards.

## Files

| File | What it is |
|---|---|
| `loan_portfolio.pbit` | Power BI template: model, measures, pages, RLS roles, no data |
| `loan_portfolio.pdf` | All pages exported |
| `images/` | Screenshots of each page, the model and RLS |
| `sql/01_rejected_monthly_view.sql` | Monthly summary of rejected applications (27.6M rows → 6.5k) for Power BI |
| `sql/02_reconciliation.sql` | The SQL numbers every Power BI measure is checked against |

## The business questions

Every visual answers one of these.

| # | Question | Measure(s) | Page |
|---|---|---|---|
| Q1 | How much have we lent, in how many loans, over time? | Total Lent, # Loans | Overview |
| Q2 | How much is still owed to us (exposure)? | Exposure | Overview |
| Q3 | Is lending growing compared with last year? | Lent YoY % | Overview |
| Q4 | What share of finished loans defaulted, and is it getting better or worse? | Default Rate | Overview |
| Q5 | Which grades default most, and does their interest pay for it? | Default Rate, Avg Interest Rate | Risk by grade |
| Q6 | Which purposes and states default most? | Default Rate, # Loans | Who and where |
| Q7 | Which borrower traits go with more defaults? | Default Rate | Who and where |
| Q8 | How much did we lose on defaults, and get back? | Net Loss, Recoveries, Loss Rate | Risk by grade |
| Q9 | How much do we expect to lose on running loans? | Expected Loss | Overview, Stress test |
| Q10 | Where is the money concentrated? | Share of Exposure, Top 5 share, HHI | Who and where |
| Q11 | Are newer years defaulting more, compared fairly? | Default Rate, % Finished | Vintages |
| Q12 | Has the bank become more selective? | Approval Rate | Vintages |

## Limits

| We can't show | Because |
|---|---|
| Anything per customer | The source has no borrower ID |
| Month-by-month payment behaviour | Only each loan's final status, no monthly history |
| Real profit | No funding or running costs |
| Today's numbers | The data stops at the end of 2018 |
| A full IFRS 9 provision | Our "Late" status mixes day bands, and IFRS 9 needs 12-month vs lifetime expected loss and economic scenarios; the stage table is a simplified view |
| A regulatory stress test | The slider is a sensitivity on PD only (LGD and exposure fixed), not a macro scenario |

## Next steps

- Publish to Power BI Service with **dynamic RLS** (one role, a table of user email → region) and scheduled refresh.
- A second stress slider for LGD; scenarios linked to unemployment.
- Keep the raw days-past-due status in the warehouse for a proper IFRS 9 staging.
- Per-loan default probability from a model (Project 4).
