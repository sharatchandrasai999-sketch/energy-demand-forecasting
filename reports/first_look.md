# First look: what drives electricity demand in PJM East?

Data: 145,392 hourly readings (Jan 2002 to Aug 2018), PJM East grid
(mid-Atlantic US: Philadelphia, New Jersey, Baltimore, Washington DC), merged with hourly weather.

## Key findings

1. **Temperature is the #1 driver, and it follows a U-curve.** Demand is lowest around **15°C**
   (about 28.0 GW on weekdays). Every 1°C hotter above that adds roughly **1,181 MW**
   (air-conditioning); every 1°C colder adds about **498 MW** (heating). Summer heat pushes demand far
   harder than winter cold.
2. **Summer afternoons are the danger zone.** On summer weekdays demand peaks around **17:00** and bottoms out
   around **4:00**, a swing of **66%** within one day. Winter has a different shape, peaking around **19:00**.
3. **Weekends are about 10% quieter** than weekdays because offices and factories shut down.
4. **Holidays act like extra weekends, but not equally.** The biggest drop is **Christmas Day** (-14% vs a normal
   day), while **Washington's Birthday** barely changes it (+3%).
5. **Demand peaked in 2007 and has been drifting down.** Yearly use was 294 TWh in 2007 vs 268 TWh in 2017
   (-8.8%). A likely explanation (to test later) is energy efficiency, such as LED lighting and better
   appliances. Either way, older years overstate today's demand, which matters for forecasting.
6. **Peaks are a summer problem.** The all-time peak was **62,009 MW**, almost double the
   average of 32,079 MW. Of the 313 days that
   topped 50 GW, **294 were in June-August**.

### Top 3 peak days

| Date | Peak demand (MW) | Max temp (°C) |
|---|---|---|
| 2006-08-02 | 62,009 | 37.3 |
| 2006-08-03 | 61,796 | 37.1 |
| 2011-07-22 | 61,646 | 39.5 |

## What this means for the forecast

- Temperature (and how it bends at ~15°C) must be a model input; time of day, weekday and holidays come next.
- The downward trend means the model should weight recent years more.
- Peak days are where forecasting errors cost the most, so they get their own accuracy check.

## Charts

![trend](figures/01_trend.png)
![daily](figures/02_daily_shape.png)
![temp](figures/03_temperature_u_curve.png)
![weekday](figures/04_weekday.png)
![holidays](figures/05_holidays.png)
