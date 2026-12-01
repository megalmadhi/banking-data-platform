# Project 3 - Customer Churn & Survival Analysis

**Question:** which bank customers leave, why, how long do they stay, and what should the bank do about it?
**Skills shown:** data checking (a leak found and removed), hypothesis testing with effect sizes and multiple-testing correction,
clustering, survival analysis (Kaplan-Meier, log-rank, Cox), prediction vs inference, turning statistics into a costed business case.

## Data
[Bank Customer Churn](https://www.kaggle.com/datasets/radheshyamkollipara/bank-customer-churn) (Kaggle, `Customer-Churn-Records.csv`):
10,000 customers of a European bank (France, Germany, Spain), 18 columns, 20.38% left (`Exited` = 1).
The file is not in the repo (`.gitignore` blocks data): download it into `03_churn_survival/data/raw/`.

## Approach
One notebook, [`notebooks/churn_survival.ipynb`](notebooks/churn_survival.ipynb), in 8 steps:
| Step | What | Method |
|---|---|---|
| 3.1 | Check, clean, churn per group | data checks, Wilson confidence intervals |
| 3.2 | Are the differences real? | chi-square, Welch t-test, Mann-Whitney, Cramér's V, Cohen's d, Holm correction, A/B-style z-test |
| 3.3 | Customer segments | standardisation, K-Means (elbow + silhouette), PCA view |
| 3.4-3.5 | How long do customers stay? | censoring, Kaplan-Meier curves, log-rank tests |
| 3.6 | What speeds up leaving, all else equal? | Cox proportional hazards, hazard ratios, Schoenfeld test |
| 3.7 | Can we predict who leaves? | logistic regression, gradient boosting vs the Cox risk score (ROC AUC, PR AUC), permutation importance |
| 3.8 | What should the bank do? | campaign value under stated assumptions + sensitivity table |

## Key results
- **A leaking column found and excluded:** 99.8% of leavers had `Complain` = 1. With it, a model scores a fake AUC of 0.998.
- **What really matters** (significant after Holm correction, with effect sizes): number of products (Cramér's V 0.39), age (d 0.75),
  country, activity, balance, gender. **No effect:** tenure, card type, satisfaction, credit card, salary, points. Credit score
  looked significant (p = 0.02) until corrected for 15 tests.
- **Cox model** (concordance 0.78), all else equal: 3+ products leave at **7.4x** the rate of 2-product customers, ages 50-59 at
  **5.8x** the rate of under-30s, 1 product 3.2x, Germany **+73%** vs France, women +40%, active members **-44%**. Proportional-hazards check: no violations.
- **Survival:** 85.5% of customers are still with the bank after 5 years; Germany 78%, 3+ products 48%, ages 50-59 62%.
- **Prediction:** gradient boosting ROC AUC 0.862 vs logistic 0.855 vs Cox score 0.850: nearly equal, so the explainable model is enough.
- **Business case** (assumed €200/customer/year, 3 years, €25 per contact, 25% offer success): calling the riskiest 20% reaches
  60% of all leavers, about **€134k net** vs €15k for random calls; positive in every sensitivity scenario.

## Recommendations
1. **Activate inactive one-product customers** (2,521 people, 37% churn, 45% of all leavers): onboarding, second product.
2. **Review the German market** (churn 32% vs 16%; the effect survives all controls).
3. **Advisor contact for ages 50-59** (56% churn).
4. **Investigate the 3+ product group** (86% churn) for mis-selling before any campaign.
5. **A/B test every campaign** to measure the real effect.

## Charts
| | |
|---|---|
| ![Churn by group](images/01_churn_by_group.png) | ![Kaplan-Meier by group](images/06_km_by_group.png) |
| ![Cox hazard ratios](images/07_cox_hazard_ratios.png) | ![Segments](images/04_segments_pca.png) |

## Limits
- A well-known practice dataset, partly synthetic (satisfaction, card type, points look random).
- One snapshot, no dates: tenure is whole years 0-10; a leaver's tenure is assumed to be the tenure at exit.
- Tests and Cox show **association, not cause**.
- Clusters are a practical split, not natural groups (silhouette 0.16).
- Money figures rest on assumptions, shown with a sensitivity table.

## Next steps
Real account open/close dates from the core banking system; uplift modelling (who is *changed* by an offer, not just who is at risk);
an A/B test of the retention offer; bootstrap confidence intervals for the model scores; a fairness review before using gender or age in targeting.

## How to run
The notebook reads `Customer-Churn-Records.csv` from `03_churn_survival/data/raw/` or from the folder it runs in,
and installs `lifelines` if it is missing, so it runs unchanged locally or in Google Colab (upload the CSV next to the notebook).
Locally:
```powershell
.\.venv\Scripts\python.exe -m pip install -r 03_churn_survival\requirements.txt
.\.venv\Scripts\python.exe -m jupyter lab
```
Results are fixed by `SEED = 42` (about 1 minute end to end); the key numbers are saved to `results/summary.json`.
