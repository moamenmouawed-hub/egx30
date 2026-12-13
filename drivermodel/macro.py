"""Shared Egypt macro scenario paths (Bear / Base / Bull), calendar years 2026E-2031E.

Source: ABUK_Drivers section 8 of EGX30_Financial_Model.xlsx (each row there cites its basis:
CBE, Ahram Online, bne, see.news, Damodaran...). Entities share these unless a profile overrides them.
Variables with no sourced path yet are listed in PENDING so the UI can show them as 'input required'
instead of silently assuming a number.
"""
YEARS = [2026, 2027, 2028, 2029, 2030, 2031]

PATHS = {
    "fx": {  # EGP per USD, period average
        "bear": [52, 53, 54.5, 56, 58, 60],
        "base": [52, 56.5, 60, 63, 66, 69],
        "bull": [52.5, 59, 64, 69, 74, 79]},
    "inflation": {
        "bear": [0.14, 0.12, 0.10, 0.09, 0.08, 0.08],
        "base": [0.13, 0.10, 0.08, 0.07, 0.07, 0.07],
        "bull": [0.125, 0.09, 0.07, 0.06, 0.06, 0.06]},
    "tbill": {  # EGP 1-year T-bill yield
        "bear": [0.265, 0.26, 0.24, 0.22, 0.20, 0.18],
        "base": [0.255, 0.24, 0.20, 0.17, 0.15, 0.14],
        "bull": [0.25, 0.21, 0.17, 0.14, 0.12, 0.11]},
}
LABELS = {"fx": "EGP per USD (average)", "inflation": "Egypt inflation", "tbill": "EGP 1-year T-bill yield"}

# Macro variables the entity catalog refers to that still need a sourced path.
PENDING = {
    "gdp_growth": "Real GDP growth",
    "policy_rate": "CBE overnight deposit rate",
    "usd_rate": "US policy / USD deposit yield",
    "population_growth": "Population growth",
    "wage_growth": "Wage growth",
    "tourism_arrivals": "Tourist arrivals",
    "gas_price_local": "Domestic gas / fuel price policy",
    "electricity_tariff": "Electricity tariff policy",
    "suez_revenue": "Suez Canal receipts",
    "remittances": "Remittances",
}
