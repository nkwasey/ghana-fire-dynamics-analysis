# Statistical methods

Read the estimates together with the eligible population in S1 and the [analysis configuration](../RP1_Project/rp1_analysis/config/analysis_contract.yml). The same district can be eligible for one analysis and excluded from another.

## RQ1 — Spatial and seasonal variation

The annual mapped rate is 100 times the area mapped as burned during the year divided by the fixed burnable area, both in km². A pixel can burn in more than one month. Interpret the rate as accumulated mapped area per 100 km² of burnable land.

For each district, subtract the directly calculated long-run rate of its parent agro-climatic zone (ACZ) from the district’s long-run rate. For example, rates of 4 and 6 km² per 100 km² per year for the district and its zone give a departure of −2 in the same units. The calculation uses `within_acz_signed_departure` internally and reports `district_departure` in S2. The signed departure is positive above the zone rate and negative below it. The unit is unchanged. Median, interquartile range and Gini coefficient summarise variation within zones. The monthly climatology shows the annual cycle. A circular mean respects the December–January boundary. A low resultant length indicates a weak concentration around that mean and can also arise from two opposing peaks.

Districts that touch at an edge or a vertex are neighbours. Each district’s neighbour weights sum to one. Districts without neighbours are excluded from Moran inference. A single Global Moran statistic measures national spatial association in the departures (Moran, 1950). Local Moran tests (Anselin, 1995) use conditional permutations, include ties in each tail and add one to the counts and denominator. The two-sided probability is twice the smaller corrected tail, capped at one. The false discovery rate adjustment covers all eligible local tests (Benjamini & Hochberg, 1995). Interpret the map conditional on the chosen geography, weights and exchangeability assumption.

## RQ2 — Annual trends

Sen’s slope is the median change per year across pairs of annual zonal rates (Sen, 1968). The studentized global Mann–Kendall procedure assesses a strict stationarity null (Romano & Tirlea, 2026). This study uses 9,999 permutations. The analysis estimates the variance again for each permutation and adjusts for testing five zones. The procedure requires distinct annual values. The assumptions about serial dependence and long-run variance matter with just 24 observations per zone.

Read S4 for inference and S13–S17 for the simulation assumptions, pointwise slope intervals and detection frequencies. Limited detection under a simulated scenario can help explain uncertainty. A non-significant trend does not establish stable fire activity.

## RQ3 — Agreement between products

Classify every paired district-month by the presence or absence of VIIRS detections and mapped burned area. Among VIIRS-positive months, the binary model estimates the odds of **no mapped burned area**. A positive coefficient indicates greater odds of that outcome.

The penalised logistic generalised estimating equations (GEE) use district clusters, working independence and the Morel–Bokossa–Neerchal covariance correction. Mondol and Rahman (2019) describe the penalty. Morel et al. (2003) describe the covariance correction. A one-unit change in a log₂ predictor represents a doubling. The focal predictors are detection count and the [mean of daily maximum fire radiative power (FRP)](frp_method.md). The model adjusts for fixed burnable area, month, year and zone. Active-fire days and MODIS co-detection are descriptive measures.

Compare adjusted odds ratios with standardised probabilities over observed covariates. Inspect the number of both outcomes by month. Sparse observations can leave estimates imprecise even with penalisation. Neither product independently establishes whether a fire occurred.

## Secondary analysis — Space-time concentration

The [three SaTScan models](satscan.md) identify windows of elevated activity and test sensitivity to excluding districts with small burnable areas. Recurrence counts distinct significant clusters containing a district. The count has no separate significance test.

The [detailed methods](../RP1_Project/rp1_analysis/docs/Analysis_Methods_Contract.md) and [method validation notes](../RP1_Project/rp1_analysis/docs/Reference_Method_Validation.md) specify the inferential assumptions, numerical settings and checks.

## References

Anselin, L. (1995). Local indicators of spatial association—LISA. *Geographical Analysis, 27*(2), 93–115. [https://doi.org/10.1111/j.1538-4632.1995.tb00338.x](https://doi.org/10.1111/j.1538-4632.1995.tb00338.x)

Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery rate: A practical and powerful approach to multiple testing. *Journal of the Royal Statistical Society: Series B (Methodological), 57*(1), 289–300. [https://doi.org/10.1111/j.2517-6161.1995.tb02031.x](https://doi.org/10.1111/j.2517-6161.1995.tb02031.x)

Mondol, M. H., & Rahman, M. S. (2019). Bias-reduced and separation-proof GEE with small or sparse longitudinal binary data. *Statistics in Medicine, 38*(14), 2544–2560. [https://doi.org/10.1002/sim.8126](https://doi.org/10.1002/sim.8126)

Moran, P. A. P. (1950). Notes on continuous stochastic phenomena. *Biometrika, 37*(1–2), 17–23. [https://doi.org/10.1093/biomet/37.1-2.17](https://doi.org/10.1093/biomet/37.1-2.17)

Morel, J. G., Bokossa, M. C., & Neerchal, N. K. (2003). Small sample correction for the variance of GEE estimators. *Biometrical Journal, 45*(4), 395–409. [https://doi.org/10.1002/bimj.200390021](https://doi.org/10.1002/bimj.200390021)

Romano, J. P., & Tirlea, M. A. (2026). Permutation testing for monotone “trend”. *Journal of Time Series Analysis, 47*(5), 952–966. [https://doi.org/10.1111/jtsa.12850](https://doi.org/10.1111/jtsa.12850) (First published online 11 June 2025. [Preprint dated 2024](https://arxiv.org/abs/2404.06239).)

Sen, P. K. (1968). Estimates of the regression coefficient based on Kendall’s tau. *Journal of the American Statistical Association, 63*(324), 1379–1389. [https://doi.org/10.1080/01621459.1968.10480934](https://doi.org/10.1080/01621459.1968.10480934)
