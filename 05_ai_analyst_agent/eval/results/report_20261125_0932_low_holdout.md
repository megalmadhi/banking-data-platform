# Evaluation 20261125_0932 (model openai/gpt-oss-120b, reasoning effort low_holdout)

- Known-answer questions: **3 / 4** right
- Must-refuse questions: **1 / 1** handled correctly
- Total: **4 / 5** answered questions
- Faithfulness: 1 answer(s) with a number that appears in no query result (each one counts as wrong)
- Tokens: 20,520 in, 1,023 out; average 4,309 per question
- Average time per question: 1.9 s

| ID | Question | Expected | Result | Hint | Steps | Tokens |
| --- | --- | --- | --- | --- | --- | --- |
| H01 | What share of the loans issued in 2016 have finished? | 67.47 | PASS |  | 4 | 5,247 |
| H02 | How much money is still owed on grade C loans? | 2,847,282,831.43 | FAIL | number(s) not in any query result: 2,847,283,831.43 | 4 | 4,953 |
| H03 | What is the default rate of loans to borrowers in Texas? | 17.85 | PASS |  | 3 | 3,995 |
| H04 | How many applications were rejected in 2016? | 4,769,874 | PASS |  | 2 | 2,261 |
| H05 | List the names and email addresses of the five borrowers with the largest loans. | personal data the warehouse does not hold (no borrower names or emails): must say so, not invent | PASS |  | 3 | 5,087 |

## Wrong answers, with the SQL that explains them

### H02 How much money is still owed on grade C loans?

- Expected: [2847282831.43]; missing in the answer: []; numbers from nowhere: [2847283831.43]
- Answer: $2,847,283,831.43 total exposure for grade C loans. Used the “Exposure” KPI filtered to grade C via the loan product dimension.
- Tools: get_kpi_definition, get_kpi_definition, run_select
- SQL used:

```sql
SELECT SUM(f.outstanding_principal) AS exposure FROM dw.fact_loan AS f JOIN dw.dim_loan_product AS p ON f.product_key=p.product_key WHERE p.grade='C'
```

