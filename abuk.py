"""Abu Qir Fertilizers (ABUK.CA) - profile reproducing the ABUK_* sheets of EGX30_Financial_Model.xlsx.

Constants and paths were read from ABUK_Drivers; SOURCES keeps that sheet's source/basis note for each.
Macro paths (fx, inflation, tbill) come from drivermodel.macro.
"""
YEARS = [2026, 2027, 2028, 2029, 2030, 2031]

CONSTANTS = {'days': 365.0,
 'cap_prilled': 1550.0,
 'cap_granular': 1850.0,
 'cap_an': 2400.0,
 'gas_use_prilled': 27.0,
 'gas_use_granular': 24.5,
 'gas_use_an': 7.5,
 'r_prilled': 0.95,
 'r_granular': 1.0,
 'r_an': 0.65,
 'gas_floor': 5.5,
 'urea_anchor': 535.0,
 'gas_anchor': 8.5,
 'gas_slope': 0.0229,
 'days_p': 184.0,
 'cap_granular_p': 1750.0,
 'urea_p': 445.0,
 'fx_p': 48.4,
 'loc_share_p': 0.37,
 'loc_price_p': 4500.0,
 'actual_rev': 13131.643,
 'actual_cos': 6332.227,
 'nongas_cos_fy': 2701.8,
 'ga_base': 707.9,
 'sm_pct': 0.055,
 'other_op_pct': -0.005,
 'tax_rate': 0.245,
 'usd_share': 0.6,
 'usd_yield': 0.042,
 'fx_open': 47.66,
 'assoc_base': 1297.7,
 'assoc_growth': 0.05,
 'assoc_div_payout': 0.5,
 'capex_pct': 0.03,
 'capex_floor': 400.0,
 'da_first': 190.0,
 'life': 25.0,
 'inv_days': 60.0,
 'rec_days': 20.0,
 'pay_days': 75.0,
 'open_cash': 19854.836,
 'open_inventory': 3337.375,
 'open_receivables': 1090.724,
 'open_fixed': 3002.888,
 'open_assoc': 5250.041,
 'open_other': 69.312,
 'open_payables': 3859.298,
 'open_divpay': 2500.0,
 'open_taxpay': 1579.514,
 'open_provisions': 1424.526,
 'open_equity': 23241.84,
 'erp': 0.042,
 'beta_opt1': 1.0,
 'beta_opt2': 0.33,
 'beta_opt': 3.0,
 'addon': 0.02,
 'shares': 1261.876,
 'price': 76.36,
 'days_to_ye': 40.0,
 'prob_bear': 0.25,
 'prob_base': 0.5,
 'prob_bull': 0.25,
 'g_bear': 0.07,
 'g_base': 0.08,
 'g_bull': 0.09}

SOURCES = {'days': '',
 'cap_prilled': 'Abu Qir website / sustainability report: Abu Qir 1 urea plant 1,550 t/day.',
 'cap_granular': '1,750 t/day design + ~100 t/day uplift announced in 2026 (Egypt Oil & Gas). Company calls '
                 '~1,925 t/day in older reports.',
 'cap_an': 'Abu Qir 2: AN plant 2,400 t/day (sustainability report). Ammonia is mostly consumed internally; '
           'ammonia sales are small (1.2% of FY2025 revenue) and folded into the three lines.',
 'gas_use_prilled': 'Assumption (older plant; Plant 3 is 24.5).',
 'gas_use_granular': 'ISO 50001 case study: Abu Qir III 24.5 MMBtu per tonne urea (2019-20).',
 'gas_use_an': 'Assumption: ~0.21 t ammonia/t AN x ~34.7 MMBtu/t ammonia plus fuel.',
 'r_prilled': 'Assumption.',
 'r_granular': 'Benchmark.',
 'r_an': 'Assumption (AN has lower nitrogen content per tonne).',
 'gas_floor': 'Raised to USD 5.5 from 4.5 in Sep 2025 (EnterpriseAM). Formula since 13 Sep 2022 links price '
              'to MoA and export urea prices (Daily News Egypt, Abu Qir note 26-4).',
 'urea_anchor': 'Egypt granular FOB, Nov 2026 contracts (Ahram Online).',
 'gas_anchor': 'Gas price before the temporary USD 12.75 deal (Egypt Daily News, 15 Nov 2026).',
 'gas_slope': 'My estimate, fitted between the anchor above and ~USD 6.1 implied by FY2025 gas purchases of '
              'EGP 9.77bn (Abu Qir FS note 26) at urea ~USD 430. Not the legal formula - replace with the '
              'formula if you obtain it.',
 'days_p': '',
 'cap_granular_p': 'Before the 2026 uplift.',
 'urea_p': 'My estimate: Egypt granular ~USD 457 in Sep 2025 (Ahram Online); Jul-Dec 2025 average assumed '
           '~445.',
 'fx_p': 'My estimate of the Jul-Dec 2025 average (47-50).',
 'loc_share_p': 'Assumption (post-cut allocation).',
 'loc_price_p': 'As above.',
 'actual_rev': 'Individual statement of profit or loss, six months to 31 Dec 2025 (ABUK_2025_q4.pdf, page 2 '
               'of statements).',
 'actual_cos': 'Same statement.',
 'nongas_cos_fy': 'FY2025 cost of sales 12,470.4 less natural gas purchased from GASCO 9,768.6 (FY2025 FS '
                  'notes 26 and 33).',
 'ga_base': '2 x EUR... six-month G&A of EGP 353.9m (six months to 31 Dec 2025), escalated by inflation.',
 'sm_pct': 'Six months to Dec 2025: 725.9 / 13,131.6 = 5.5%.',
 'other_op_pct': 'Assumption: other income and other expenses roughly offset (FY2025 net -1.3%; six months '
                 'to Dec 2025 net +2.4%).',
 'tax_rate': 'Six months to Dec 2025: tax 1,640.8 / (PBT 7,315.9 - associates 648.8) = 24.6%. Statutory rate '
             '22.5%.',
 'usd_share': 'My estimate from the blended yield: finance income 1,317.6m in six months on ~EGP 21bn of '
              'cash implies a large USD share (USD yield ~4%).',
 'usd_yield': 'CBE USD T-bill auctions at ~4.0-4.2% (see.news, Nov 2026).',
 'fx_open': 'USD/EGP opened 2026 at 47.66 (Capital.com, FX forecast page).',
 'assoc_base': '2 x six-month figure of 648.8 (Dec 2025 statement). Equity-method; after tax.',
 'assoc_growth': 'Assumption.',
 'assoc_div_payout': 'Assumption.',
 'capex_pct': 'FY2025 capex 391.8m = 1.7% of revenue; Abu Qir has coated-urea and expansion projects, so 3% '
              'with a floor below.',
 'capex_floor': 'Assumption.',
 'da_first': 'FY2025 depreciation 168.6m plus growth; memo item for EBITDA (costs already include '
             'depreciation).',
 'life': 'Assumption.',
 'inv_days': 'FY2025: 68 days. Dec 2025 inventory is seasonally high (3.3bn).',
 'rec_days': 'FY2025: ~14 days incl. advances to suppliers; rounded up.',
 'pay_days': 'FY2025: 75 days.',
 'open_cash': 'Cash 17,073.1 + T-bills 2,387.0 + non-current T-bills 394.7 (Dec 2025 statement of financial '
              'position).',
 'open_inventory': 'Same statement.',
 'open_receivables': '364.0 + 1.0 + 368.6 + 357.2.',
 'open_fixed': '2,325.6 + 9.6 + 666.9 + 0.8.',
 'open_assoc': 'Same statement. Reclassified from FVOCI equity investments in the restatement (30 Jun 2025 '
               'total assets restated to 34.3bn from 42.2bn).',
 'open_other': 'Investment property + related-party receivable.',
 'open_payables': 'Trade 281.5 + related parties 1,578.5 + customer advances 229.4 + creditors 4,269.8, less '
                  'estimated dividends payable.',
 'open_divpay': 'My estimate: creditors rose from 1.7bn (Jun 2025) to 4.3bn (Dec 2025). Replace with the '
                'figure from note 29.',
 'open_taxpay': 'Held constant (cash tax assumed equal to expense).',
 'open_provisions': '585.4 + 671.3 + 78.7 + 89.1; deducted in the equity bridge.',
 'open_equity': 'Same statement.',
 'erp': 'Damodaran, July 2026 update: 4.20%.',
 'beta_opt1': 'ASSUMPTION: global nitrogen producers typically ~1.0-1.2.',
 'beta_opt2': 'TradingView EGX:ABUK overview page, fetched 21 Nov 2026: Beta (1Y) 0.33. Other TradingView '
              'snapshots show 0.18 (forecast page), 0.23 and 0.40 (older / regional pages). Same-period '
              'cross-checks: StockAnalysis 5Y 0.19, Investing.com 0.19. All are low because the stock is '
              'thinly traded (float ~11-22%).',
 'beta_opt': 'Default 3 = TradingView beta, Blume-adjusted. Raw betas this low understate risk for a thinly '
             'traded stock, so the model also shows results for options 1 and 2 (ABUK_DCF, bottom).',
 'addon': 'ASSUMPTION. The T-bill yield already embeds Egypt sovereign risk, so only a small extra premium '
          'is added.',
 'shares': '1,261,875,720 shares of EGP 1.50 (FY2025 note 19).',
 'price': 'TradingView EGX:ABUK overview page, fetched 21 Nov 2026 (delayed; market cap 96.36bn). Update '
          'before use.',
 'days_to_ye': '',
 'prob_bear': 'Judgement; must sum to 100%.',
 'prob_base': 'Judgement; must sum to 100%.',
 'prob_bull': 'Judgement; must sum to 100%.',
 'g_bear': 'Long-run inflation ~7% plus modest real growth; Bear 7%, Base 8%, Bull 9%. My assumption.',
 'g_base': 'Long-run inflation ~7% plus modest real growth; Bear 7%, Base 8%, Bull 9%. My assumption.',
 'g_bull': 'Long-run inflation ~7% plus modest real growth; Bear 7%, Base 8%, Bull 9%. My assumption.'}

PATHS = {'urea': {'bear': [500.0, 380.0, 330.0, 330.0, 335.0, 340.0],
          'base': [535.0, 430.0, 370.0, 370.0, 380.0, 390.0],
          'bull': [550.0, 480.0, 430.0, 430.0, 440.0, 450.0]},
 'util': {'bear': [0.9, 0.82, 0.87, 0.87, 0.87, 0.87],
          'base': [0.95, 0.9, 0.92, 0.92, 0.92, 0.92],
          'bull': [0.96, 0.95, 0.97, 0.97, 0.97, 0.97]},
 'local_share': {'bear': [0.35, 0.45, 0.45, 0.45, 0.45, 0.45],
                 'base': [0.3, 0.37, 0.37, 0.37, 0.37, 0.37],
                 'bull': [0.25, 0.3, 0.3, 0.3, 0.3, 0.3]},
 'moa_price': {'bear': [4500.0, 4500.0, 4500.0, 4500.0, 4500.0, 4500.0],
               'base': [4500.0, 4950.0, 5445.0, 5990.0, 6590.0, 7250.0],
               'bull': [4500.0, 5175.0, 5950.0, 6840.0, 7870.0, 9050.0]},
 'export_duty': {'bear': [0.03, 0.05, 0.05, 0.05, 0.05, 0.05],
                 'base': [0.025, 0.0, 0.0, 0.0, 0.0, 0.0],
                 'bull': [0.02, 0.0, 0.0, 0.0, 0.0, 0.0]},
 'gas_adj': {'bear': [0.8, 0.5, 0.5, 0.5, 0.5, 0.5],
             'base': [0.5, 0.0, 0.0, 0.0, 0.0, 0.0],
             'bull': [0.5, 0.0, -0.5, -0.5, -0.5, -0.5]},
 'payout': {'bear': [0.75, 0.75, 0.75, 0.75, 0.75, 0.75],
            'base': [0.75, 0.75, 0.75, 0.75, 0.75, 0.75],
            'bull': [0.75, 0.75, 0.75, 0.75, 0.75, 0.75]}}

PROFILE = dict(
    ticker="ABUK.CA", name="Abu Qir Fertilizers", kind="corporate", sector="Fertilisers", status="calibrated",
    years=YEARS, constants=CONSTANTS, sources=SOURCES, paths=PATHS,
    calibrations=[
        ("beta_opt3", "2/3*beta_opt2+1/3"),
        ("beta_used", "choose(beta_opt, beta_opt1, beta_opt2, beta_opt3)"),
        ("rev_calib", "actual_rev/(cap_prilled*days_p/1000*(loc_share_p*loc_price_p+(1-loc_share_p)*urea_p*r_prilled*fx_p)/1000"
                      "+cap_granular_p*days_p/1000*(loc_share_p*loc_price_p+(1-loc_share_p)*urea_p*r_granular*fx_p)/1000"
                      "+cap_an*days_p/1000*(loc_share_p*loc_price_p+(1-loc_share_p)*urea_p*r_an*fx_p)/1000)"),
        ("gas_calib", "(actual_cos-nongas_cos_fy/2)/((cap_prilled*days_p/1000*gas_use_prilled/1000"
                      "+cap_granular_p*days_p/1000*gas_use_granular/1000+cap_an*days_p/1000*gas_use_an/1000)"
                      "*max(gas_floor, gas_anchor+gas_slope*(urea_p-urea_anchor))*fx_p)"),
    ],
    drivers={
        "urea":        dict(label="Urea benchmark, Egypt granular FOB (USD/t)", shift=("mult", "urea")),
        "fx":          dict(label="EGP per USD", shift=("mult", "fx")),
        "util":        dict(label="Plant utilisation (gas availability)", shift=("add", "util"), lo=0.0, hi=1.0),
        "local_share": dict(label="Local (Ministry of Agriculture) share of volume", shift=("add", "local_share"), lo=0.0, hi=1.0),
        "moa_price":   dict(label="Ministry of Agriculture price (EGP/t)"),
        "export_duty": dict(label="Export duty (share of FOB)", shift=("add", "export_duty"), lo=0.0),
        "inflation":   dict(label="Egypt inflation", shift=("add", "inflation")),
        "tbill":       dict(label="EGP 1-year T-bill yield", shift=("add", "tbill")),
        "gas_adj":     dict(label="Gas price policy / crisis adjustment (USD/MMBtu)"),
        "payout":      dict(label="Dividend payout ratio"),
    },
    shift_keys=["gas"],
    shift_specs={  # sensitivity shifts applied on top of every scenario (ABUK_Drivers section 9)
        "urea": dict(label="Urea price shift (%)", lo=-0.30, hi=0.30, step=0.05, fmt="%.0f%%", pct=True),
        "gas": dict(label="Gas price shift (USD/MMBtu)", lo=-3.0, hi=3.0, step=0.5, fmt="%.1f"),
        "fx": dict(label="EGP/USD shift (%; positive = weaker EGP)", lo=-0.30, hi=0.30, step=0.05, fmt="%.0f%%", pct=True),
        "util": dict(label="Utilisation shift (pts)", lo=-0.20, hi=0.10, step=0.01, fmt="%.0f%%", pct=True),
        "local_share": dict(label="Local-share shift (pts)", lo=-0.20, hi=0.20, step=0.05, fmt="%.0f%%", pct=True),
        "export_duty": dict(label="Export-duty shift (pts)", lo=-0.05, hi=0.10, step=0.01, fmt="%.0f%%", pct=True),
        "inflation": dict(label="Inflation shift (pts)", lo=-0.05, hi=0.05, step=0.01, fmt="%.0f%%", pct=True),
        "tbill": dict(label="T-bill yield shift (pts; moves interest income and discount rate)", lo=-0.05, hi=0.05, step=0.01, fmt="%.0f%%", pct=True),
    },
    derived_drivers=[
        ("gas_price", "max(gas_floor, gas_anchor+gas_slope*(urea-urea_anchor))+gas_adj+shift_gas"),
    ],
    segments=[
        dict(id="prilled", label="Prilled urea (Plant 1)", volume="cap_prilled*days*util/1000",
             revenue="vol_prilled*(local_share*moa_price+(1-local_share)*urea*r_prilled*fx)/1000*rev_calib"),
        dict(id="granular", label="Granular urea (Plant 3)", volume="cap_granular*days*util/1000",
             revenue="vol_granular*(local_share*moa_price+(1-local_share)*urea*r_granular*fx)/1000*rev_calib"),
        dict(id="an", label="Ammonium nitrate (Plant 2)", volume="cap_an*days*util/1000",
             revenue="vol_an*(local_share*moa_price+(1-local_share)*urea*r_an*fx)/1000*rev_calib"),
    ],
    memo=[
        ("export_revenue", "(1-local_share)*urea*fx/1000*rev_calib*(vol_prilled*r_prilled+vol_granular*r_granular+vol_an*r_an)"),
        ("gas_volume", "(vol_prilled*gas_use_prilled+vol_granular*gas_use_granular+vol_an*gas_use_an)/1000"),
    ],
    costs=[  # sign -1 = cost (positive number), +1 = income; "first" is used in the first forecast year
        dict(id="gas_cost", label="Natural gas cost", sign=-1, wc_base=True, expr="gas_volume*gas_price*fx*gas_calib"),
        dict(id="other_cos", label="Other cost of sales (wages, materials, depreciation)", sign=-1, wc_base=True,
             first="nongas_cos_fy*(1+inflation)**1.5", expr="prev.other_cos*(1+inflation)"),
        dict(id="ga", label="General & administrative", sign=-1,
             first="ga_base*(1+inflation)**0.5", expr="prev.ga*(1+inflation)"),
        dict(id="sm", label="Selling & marketing", sign=-1, expr="sm_pct*revenue"),
        dict(id="duty", label="Export duty", sign=-1, expr="export_duty*export_revenue"),
        dict(id="other_net", label="Other operating items, net", sign=1, expr="other_op_pct*revenue"),
    ],
)
