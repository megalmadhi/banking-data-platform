# Project 4 - Credit Risk Prediction (PD model + explainability + fairness)

**Question:** for a new loan application, what is the probability the borrower defaults (PD), should the bank approve it,
and can it explain the decision to the customer and the regulator?
**Skills shown:** leakage-aware data cleaning, WoE/IV analysis, a classic bank scorecard, gradient boosting with monotonic constraints,
calibration, champion/challenger selection, profit-based cutoff, SHAP/LIME/counterfactual explanations, adverse-action reason codes,
fairness audit, PSI monitoring, a model card.

## Data
[Credit Risk Dataset](https://www.kaggle.com/datasets/laotse/credit-risk-dataset) (Kaggle, `credit_risk_dataset.csv`): 32,581 loans,
12 columns (age, income, home ownership, employment length, loan purpose, grade, amount, interest rate, loan-to-income, past default,
credit history length, default yes/no). 21.8% defaulted. The file is not in the repo: download it into `04_credit_risk_model/data/`.
**Why not Lending Club** (used in Projects 1-2): its loan file mixes application data with information recorded after the loan was granted,
so this smaller dataset with application-time fields keeps the model honest. It has no dates, so there is no out-of-time test (see Limits).

## Approach
One notebook, [`notebooks/CreditRisk.ipynb`](notebooks/CreditRisk.ipynb), in 6 phases:
| Phase | What | Key choices |
|---|---|---|
| 01 Cleaning | 165 duplicates removed, impossible ages (>100) and employment lengths set to missing, `loan_percent_income` recomputed (387 rows) | stratified **70/15/15** train/valid/test; every fill value learned **on train only** |
| 02 EDA + WoE/IV | Weight of Evidence binning (optbinning), Information Value ranking, PSI stability train → valid | IV > 0.5 flagged as suspicious; `loan_grade` and `loan_int_rate` are the **lender's own risk judgement**, so they leak the old decision |
| 03 Features | one-hot matrix (tree models) and WoE matrix (scorecard) | two feature sets: **APP** (only what the applicant tells you) and **FULL** (+ lender grade and rate, as a benchmark only) |
| 04 Models | WoE logistic **scorecard** (points), **EBM** glass box, **LightGBM** with monotonic constraints, each on APP and FULL | no class weights (tested: they break calibration); champion picked on **valid**, test used **once** |
| 05 Explainability | SHAP (global, dependence, interactions), permutation importance, EBM shapes, LIME, counterfactuals, **reason codes** | explanations cross-checked between SHAP and the glass-box EBM |
| 06 Fairness + governance | approval rates by age group (4/5ths rule, equal opportunity, calibration by group), proxy check, regulation map, **PSI baseline**, model card | age is not a model input, but credit history length is a proxy (ρ = 0.81), so it is audited |

## Key results (test set, 4,863 loans)
| Model (APP = deployable) | AUC (95% CI) | Gini | KS | Brier | ECE |
|---|---|---|---|---|---|
| Scorecard (benchmark) | 0.852 (0.839-0.865) | 0.70 | 0.53 | 0.112 | 0.026 |
| EBM (challenger) | 0.891 (0.880-0.902) | 0.78 | 0.59 | 0.091 | 0.007 |
| **LightGBM (champion)** | **0.910 (0.900-0.920)** | **0.82** | **0.63** | **0.083** | **0.006** |
- The champion beats the scorecard by **+0.059 AUC** (95% CI 0.051-0.066), and is well calibrated (average PD 22.0% vs 21.9% actual).
- Leaving out the lender's own grade and rate costs only 0.036 AUC, and keeps the model independent of the old process.
- **Honest finding:** an "income is a round number" pattern is a quirk of this dataset and is worth **0.039 AUC**. Without it the champion scores 0.872. That is the part that would probably not carry over to real data.
- **Decision rule:** approve if PD < **0.23** (score 522 points), chosen to maximise profit on valid (assumed LGD 45%). On test: 71.6% approved, 6.9% bad rate among approved, vs 21.9% if everyone were approved.
- **Reason codes:** each declined applicant gets the main reasons, e.g. "loan amount is high relative to income" (33% of declines), "previous default on file" (23%).
- **Fairness:** approval ratio between age groups **0.951** (passes the 4/5ths rule, threshold 0.8); equal-opportunity gap 0.027.
- **Monitoring:** PSI of the score valid → test **0.0045** (< 0.10 = stable); the baseline is saved for monthly tracking.

## Charts
| | |
|---|---|
| ![ROC and calibration](images/02_roc_calibration_valid.png) | ![Champion on test](images/03_champion_test.png) |
| ![SHAP global](images/05_shap_global.png) | ![Reason codes](images/07_reason_codes.png) |
| ![Cutoff and profit](images/04_cutoff_profit.png) | ![Fairness by age](images/08_fairness_by_age.png) |
More: [IV ranking](images/01_iv_ranking.png), [one applicant explained (SHAP waterfall)](images/06_shap_waterfall.png), [the income-roundness artifact](images/09_income_roundness_artifact.png).

## Limits
- Public practice dataset of unknown origin (e.g. employment lengths of 123 years had to be fixed); not real bank data.
- **No dates:** no out-of-time test and no real vintage monitoring; the PSI "new month" is the test split.
- The income-roundness artifact inflates performance by ~0.04 AUC (measured and reported above).
- Profit and cutoff use **assumed** LGD (45%) and economics; a bank would use its own LGD and funding costs.
- Fairness is checked only for age (the only protected attribute in the data); "previous default" and "income" can still carry social bias.

## Next steps
Retrain on Lending Club from the Project 1 warehouse (application-time fields only, mature years 2007-2015) for an out-of-time test;
write the model's PDs back into the warehouse so the Project 2 dashboard shows predicted next to actual default;
a small app that returns a decision with its reason codes; monthly PSI monitoring on new applications.

## How to run
1. Put `credit_risk_dataset.csv` (Kaggle link above) in `04_credit_risk_model/data/`, or next to the notebook
   (e.g. uploaded to a Google Colab session).
2. Run all cells; the notebook installs `optbinning`, `lightgbm`, `interpret`, `shap`, `lime` and `fairlearn` itself
   (full list in [`requirements.txt`](requirements.txt)).
3. Cleaned splits, reports (model card, IV tables, reason codes), models and figures are written to `outputs/`.
