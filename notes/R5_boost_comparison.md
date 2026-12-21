# R5 part 3 reference handoff to Mateo

I used the same time boundaries as the LightGBM run. Training ended 2026-07-27, validation ran from 2026-08-03 through 2026-08-23 and the test began on 2026-08-30. XGBoost used 20 Optuna trials with seed 7. Each trial fit on training and was ranked by validation average precision. I chose each model's validation threshold within the 5-per-100 healthy day limit. I kept the test window out of those choices.

| Policy | Test false alerts | Test missed failure-days | Test cost per 100 asset-days |
|---|---:|---:|---:|
| Logistic baseline | 14 | 2 | 11.33 |
| LightGBM | 10 | 6 | 23.33 |
| XGBoost | 9 | 9 | 33.00 |

The test covers 300 asset-days and 48 asset-week blocks. I used that blocking unit to keep nearby days on the same pump together. The 2,000 paired draws kept the same blocks for all policies. Savings are units per 100 asset-days.

| A compared with B | Savings for A | 95% interval |
|---|---:|---:|
| XGBoost vs LightGBM | −9.67 | [−29.97, 7.00] |
| XGBoost vs logistic baseline | −21.67 | [−53.34, 1.03] |
| LightGBM vs logistic baseline | −12.00 | [−31.94, 1.72] |

The point estimates favor the simpler baseline here. Each interval includes zero, so this test period cannot establish a cheaper policy. Keep the current policy for now and compare these frozen choices on additional months and more independently observed failure episodes. Review the missed and false-alert costs with Mateo before changing the policy.
