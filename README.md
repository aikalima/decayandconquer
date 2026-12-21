# Decay And Conquer

![Predictions dashboard with the SPY timeline, forecast, Market Context, and Dacey](frontend/public/screenshots/dashboard-overview.png)

Decay And Conquer estimates the distribution of a stock’s future price from
option quotes. The dashboard shows the market-implied distribution, compares
historical estimates with realized prices, and screens for options whose implied
volatility is high relative to the stock’s recent realized volatility.

[Explore the dashboard](https://www.decayandconquer.com)

## From option quotes to a price distribution

Decay And Conquer runs these steps automatically to produce a prediction.

1. **Option chain preparation.** The pipeline selects quotes for the observation
   date and expiry, validates the inputs, and sorts the usable quotes by strike.
2. **Implied volatility estimation.** The pipeline inverts the Black–Scholes
   formula using Brent’s method or Newton’s method to find the volatility that
   reproduces each observed option price.
3. **Volatility smile smoothing.** A B-spline fits implied volatility across
   strikes. The pipeline evaluates the spline on a dense grid and uses the
   fitted volatility at each strike to price a smooth call curve.
4. **PDF (probability density function) extraction.** The pipeline applies the
   Breeden–Litzenberger relation, `f(K) = exp(rT) × d²C/dK²`, where `C` is the
   call price, `K` is the strike, `r` is the risk-free rate, and `T` is the
   horizon in years. The pipeline estimates the second derivative with finite
   differences, measures and clips negative density, then normalizes the
   remaining density over the strike grid.
5. **Distribution smoothing and summary.** The pipeline can apply Gaussian
   kernel density estimation for additional smoothing. It integrates the final
   density to compute the cumulative distribution function (CDF), which the
   dashboard uses to display quantiles and probability ranges.

The distribution is **risk-neutral**. It reflects the probabilities implied by
option prices under the pricing model. Its shape depends on quote quality,
strike coverage, and the smoothing choices. A projection beyond or before the
quoted expiry keeps the fitted volatility smile fixed across maturities. The
model uses European exercise and omits dividend adjustments.

[Prediction pipeline](backend/app/prediction_pipeline/predict.py) ·
[Black–Scholes pricing](backend/app/prediction_pipeline/black_scholes.py) ·
[Density extraction](backend/app/prediction_pipeline/step4_pdf.py)

## Predictions and backtesting

A prediction uses a single observation date or a window of dates. For a window,
each day’s implied volatility is calculated using that day’s underlying price
and time to expiry before the observations are averaged by strike. The input
layer uses historical stock closes when available and flags estimates in the
result.

For a historical target, the dashboard compares the implied distribution with
the actual stock close on that date. A target without an actual close remains
unscored. The dashboard also shows the fitted volatility smile and option
Greeks so readers can inspect the inputs and sensitivities behind the result.

![Predictions dashboard showing the price distribution and accompanying analysis charts](frontend/public/screenshots/prediction-charts.jpg)

[Point-in-time inputs](backend/app/prediction_inputs.py) ·
[Predictions dashboard](frontend/src/pages/BacktestPage.tsx)

## Theta Plays

Theta Plays finds near-the-money calls and puts for candidate expiries and
compares each leg’s implied volatility with annualized historical volatility
estimated from split-adjusted stock closes. An IV/HV ratio of 1.5 means the
option’s implied volatility is 50% higher than the measured historical
volatility.

The screener adjusts ranking scores for data quality and offers separate views
for combined, call, and put volatility. Eligibility checks use quote freshness,
bid–ask spreads, liquidity, expiry alignment, and the quality of the underlying
price and volatility history. The dashboard exposes the inputs and reasons
behind each flagged candidate.

![Theta Plays dashboard showing ranked option candidates and volatility metrics](frontend/public/screenshots/theta-plays.jpg)

[Screener](backend/app/screener.py) ·
[Eligibility checks](backend/app/theta_quality.py) ·
[Theta Plays dashboard](frontend/src/pages/ThetaPlaysPage.tsx)

## Research context

Dacey answers questions using the app’s prediction, ticker comparison, and
Theta Plays tools. Market Context presents cited events for the selected
observation period alongside the quantitative results.

[Dacey](backend/app/chat.py) · [Market Context](backend/app/news.py)
