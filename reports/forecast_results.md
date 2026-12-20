# Forecast results (stage 3)

**Test period:** 2017-01-01 to 2018-08-03, never used for training or tuning.
**Grid-stress alert level:** 49,400 MW (95th percentile of daily peaks since 2012).

| Model | Hourly error (MAPE) | Avg error (MW) | Daily-peak error | Error on hottest 5% of days | Stress days caught | False alarms |
|---|---|---|---|---|---|---|
| Naive (same hour last week) | 11.0% | 3,511 | 11.8% | 17.6% | 4/18 | 14 |
| Linear regression | 6.4% | 1,980 | 6.4% | 9.6% | 2/18 | 0 |
| Gradient boosting | 2.3% | 722 | 2.3% | 2.9% | 15/18 | 3 |

## Takeaways

- Gradient boosting cuts the average hourly error from **11.0%** (naive) to **2.3%**,
  i.e. about **2,789 MW** closer per hour.
- Daily peaks, the number grid operators plan around, are forecast within **2.3%** on average.
- It caught **15 of 18** grid-stress days, with **3** false alarms.
- Most important inputs: hour of day; avg temperature, last 24h; feels-like temperature; day of week.
- Caveat: recorded weather stands in for the weather forecast, so real-world error would be somewhat higher.

![comparison](figures/06_model_comparison.png)
![peak week](figures/07_forecast_peak_week.png)
![importance](figures/08_feature_importance.png)
