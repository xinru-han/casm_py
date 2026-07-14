# CASM Value-Chain Module: Technical Report

**Base year: 2023; audited version: 2026-07-14; B layer: 221 sectors**

## 1. Scope and inputs

The module calculates FAH/FAFH food dollars, 17 farm-sector profiles, farm
shares for 28 final foods, five group comparisons, quintile multipliers, and
IO/survey reconciliation. It is fixed-coefficient accounting, not a general
equilibrium counterfactual. Inputs include 2023 IO, the 70-product SUT, CASM,
cost panels, census employment, household/price yearbooks, and SAM4. The sibling
`io_impact` is default; paths use `CASM_IO_IMPACT_DIR`, `CASM_RUNS_PKL`,
and `CASM_MACRO_DATA_DIR`. Pickle input must be trusted.

## 2. Food scope

Feed `13018` is a farm input and processing destination, not final food.
Processed food covers `13017`, `13019`-`13024`, `14025`-`14028`,
and `15029`-`15031`; tobacco is excluded. Cotton, forestry, farm services,
and residual other crops are excluded. The set has **28 products**. Processing
destinations include food, feed, and food-service intermediate use.

## 3. Method

The competitive IO is domesticated and farm imports are removed by use. Farm
parents are split with CASM value/use and costs; RAS restores controls.
`SUGA` proxies sugar crops when `SUGC` is absent. With $L=(I-A)^{-1}$:

$$w=v\odot(Lf),\qquad share_s=\frac{\sum_{i\in s}w_i}{\sum_i f_i}.$$

Ghosh/SAM4 use linear solves. v1 is the 21.2% IO rate; v2 has three raw pairs
and diagnostic `beta=0.323`; v3 uses SUT structure and `kappa=1.760`.
Required denominators, mappings, expenditure, attribution, weights, and CSV
numbers are validated.

## 4. Results and validation

The basket is CNY 13.459 trillion: FAH 10.028 and FAFH 3.431. All-spending
shares are farm production 0.38466, processing 0.10918, transport/storage
0.03263, wholesale 0.04290, retail 0.07579, food service 0.09573, and leakage
0.08701. Processing destinations are 0.662 for grains, 0.201 specialty crops,
0.393 oilseeds/soybean, 0.289 livestock, and 0.353 fisheries. Old 52%/14%
figures omitted feed and are obsolete.

Survey food/tobacco is CNY 11.6605 trillion; IO food is 13.4588 and tobacco
0.4655, giving **1.1941**. Strict execution produces 72 food-dollar rows, 17
profiles, three 28-row farm-share tables, 14 quintile rows, one reconciliation,
and five group rows. CSV replacement is atomic and `--allow-partial` is
diagnostic only.

Fixed coefficients do not identify price or welfare effects; SUT groups are
broad, v2 has three pairs, employment is homogeneous within census classes,
sugar crops use a proxy, and results depend on domestication/disaggregation.
