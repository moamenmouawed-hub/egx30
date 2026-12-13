"""Driver catalog for every EGX 30 entity: archetype, proposed revenue segmentation and the economic variables
that should drive each segment.

IMPORTANT: this is the *structure* of the model, not data. Segment lists are the proposed basis and must be
confirmed against the segment note of the latest annual report (Data Center upload) before a profile is
calibrated. No numeric input is assumed here; an entity gets a fair value only when its profile is
'calibrated' (see profiles/__init__.py).

Variable tuples: (key, label, how it enters the model). A key present in macro.PATHS has a sourced
Bear/Base/Bull path already; a key in macro.PENDING is a macro series still to be sourced; anything
else is an entity/sector input to be sourced from filings or market data.
"""
from . import macro

COMMON = [
    ("fx", "EGP per USD", "translates USD prices/costs; USD cash revaluation"),
    ("inflation", "Egypt inflation", "wage and overhead cost growth; price pass-through"),
    ("tbill", "EGP 1-year T-bill yield", "interest on cash, cost of debt, and cost of equity (T-bill + premium)"),
    ("gdp_growth", "Real GDP growth", "demand backdrop for domestic volumes"),
]

ARCHETYPES = {
    "capacity_commodity": "Capacity x utilisation x (local price + export price x FX); feedstock cost linked to the product price",
    "volume_price_consumer": "Volume x net price per product line; input-cost pass-through with a lag",
    "real_estate": "Contract sales recognised over construction progress; land bank, price per sqm, delivery schedule",
    "subscribers_arpu": "Subscribers x ARPU by service; regulated tariffs; wholesale volumes",
    "capacity_utilisation_service": "Beds/seats/capacity x occupancy x revenue per unit",
    "transactions_take_rate": "Transactions x average value x take rate; float income at T-bill rates",
    "backlog_conversion": "Backlog burn rate + new awards x margin by region",
    "metal_passthrough_industrial": "Tonnes x (metal price + conversion premium); order backlog",
    "financial_holding": "Fee/commission pools by business line (turnover, AUM, loan book spreads)",
    "diversified_holding": "Sum of subsidiaries by segment (equity method for associates)",
    "bank": "Earning assets by segment x yield minus funding by type x cost; fees; cost of risk; capital",
}

CATALOG = {
 # ------------------------------------------------------------------ banks
 "COMI.CA": dict(sector="Banking", archetype="bank", segments=["Corporate loans", "SME loans", "Retail loans (cards, personal, mortgage)", "Treasury bills & bonds", "Placements with CBE/banks"],
   variables=[("policy_rate", "CBE overnight deposit rate", "repricing of loans and deposits"), ("loan_growth", "Loan growth by segment", "earning-asset volume"),
              ("deposit_growth", "Deposit growth (EGP / FX; current-savings-time mix)", "funding volume and cost"), ("cost_of_risk", "Cost of risk / NPL formation", "provisions"),
              ("fee_growth", "Fee & commission growth", "non-interest income"), ("cost_income", "Cost-to-income and wage inflation", "opex"),
              ("reserve_requirement", "CBE reserve requirement", "non-earning share of deposits"), ("car", "Capital adequacy ratio", "dividend capacity")]),
 "ADIB.CA": dict(sector="Banking (Islamic)", archetype="bank", segments=["Corporate financing", "SME financing", "Retail financing", "Sukuk & T-bills", "Placements"],
   variables=[("policy_rate", "CBE overnight deposit rate", "profit rates on financing and deposits"), ("loan_growth", "Financing growth by segment", "earning assets"),
              ("deposit_growth", "Deposit growth and mix", "funding"), ("cost_of_risk", "Cost of risk", "provisions"), ("fee_growth", "Fee growth", "non-profit income"),
              ("cost_income", "Cost-to-income", "opex"), ("car", "Capital adequacy", "dividends")]),
 "HDBK.CA": dict(sector="Banking (housing & development)", archetype="bank", segments=["Mortgage / housing finance", "Corporate loans", "Retail & other loans", "Treasury bills & bonds", "Placements"],
   variables=[("policy_rate", "CBE overnight deposit rate", "repricing"), ("mortgage_initiative", "Subsidised housing-finance programmes and volumes", "mortgage book growth and yield"),
              ("loan_growth", "Loan growth by segment", "earning assets"), ("deposit_growth", "Deposit growth", "funding"), ("cost_of_risk", "Cost of risk", "provisions"),
              ("cost_income", "Cost-to-income", "opex"), ("car", "Capital adequacy", "dividends")]),
 # ------------------------------------------------------------ fertilisers / materials
 "ABUK.CA": dict(sector="Fertilisers", archetype="capacity_commodity", segments=["Prilled urea (Plant 1)", "Granular urea (Plant 3)", "Ammonium nitrate (Plant 2)"],
   variables=[("urea", "Urea benchmark FOB (USD/t)", "export price"), ("util", "Plant utilisation (gas availability)", "volume"), ("local_share", "Local (MoA) share of volume", "price mix"),
              ("moa_price", "MoA farm-gate price (EGP/t)", "local price"), ("export_duty", "Export duty", "export revenue"), ("gas_adj", "Gas price policy adjustment", "feedstock cost")]),
 "MFPC.CA": dict(sector="Fertilisers", archetype="capacity_commodity", segments=["Urea", "Ammonia / other (confirm in segment note)"],
   variables=[("urea", "Urea benchmark FOB (USD/t)", "export price"), ("ammonia", "Ammonia price (USD/t)", "merchant ammonia"), ("util", "Utilisation (gas availability)", "volume"),
              ("local_share", "Local (MoA) allocation share", "price mix"), ("moa_price", "MoA price (EGP/t)", "local price"), ("export_duty", "Export duty", "export revenue"),
              ("gas_price", "Gas price formula (USD/MMBtu)", "feedstock cost")]),
 "ESRS.CA": dict(sector="Steel", archetype="capacity_commodity", segments=["Long products (rebar, wire rod)", "Flat products (HRC / coated)", "Other (billets, DRI sales)"],
   variables=[("rebar_price", "Local rebar price (EGP/t)", "long-products price"), ("hrc_price", "HRC price (USD/t)", "flat-products price"), ("iron_ore", "Iron ore / pellets / scrap cost (USD/t)", "cost of sales"),
              ("industrial_gas", "Industrial gas price and electricity tariff", "energy cost"), ("import_protection", "Import duties / safeguards", "local price floor"),
              ("construction_activity", "Construction and real-estate activity", "domestic volume"), ("util", "Utilisation", "volume")]),
 "EGAL.CA": dict(sector="Aluminium", archetype="capacity_commodity", segments=["Primary aluminium (ingots, billets, slabs)", "Value-added products (confirm)"],
   variables=[("lme_aluminium", "LME aluminium (USD/t) and premium", "price"), ("alumina", "Alumina cost (USD/t)", "cost of sales"), ("electricity_tariff", "Industrial electricity tariff", "energy cost (largest cost line)"),
              ("util", "Smelter utilisation / power availability", "volume"), ("export_share", "Export share", "USD exposure")]),
 "SKPC.CA": dict(sector="Petrochemicals", archetype="capacity_commodity", segments=["Ethylene", "Polyethylene", "Other products (confirm in segment note)"],
   variables=[("pe_price", "Polyethylene price (USD/t)", "price"), ("ethylene_price", "Ethylene price (USD/t)", "price"), ("feedstock", "Ethane / gas feedstock price (USD/MMBtu)", "cost of sales"),
              ("util", "Plant utilisation / feedstock availability", "volume")]),
 "AMOC.CA": dict(sector="Lube oils & refining", archetype="capacity_commodity", segments=["Lube base oils", "Waxes and by-products (confirm)"],
   variables=[("base_oil_price", "Base-oil price (USD/t)", "price"), ("feedstock", "Feedstock (vacuum residue/crude) price (USD/bbl)", "cost of sales"), ("util", "Throughput / utilisation", "volume")]),
 "SWDY.CA": dict(sector="Electrical & infrastructure", archetype="metal_passthrough_industrial", segments=["Wires & cables", "Electrical products", "Infrastructure / turnkey projects", "Other (confirm in segment note)"],
   variables=[("copper", "LME copper (USD/t)", "cable price pass-through and cost"), ("lme_aluminium", "LME aluminium (USD/t)", "cable cost"), ("backlog", "Order backlog and new awards", "project revenue"),
              ("public_capex", "Public/utility capex in Egypt, Gulf, Africa", "demand"), ("export_share", "Export share of sales", "USD exposure")]),
 "ORWE.CA": dict(sector="Carpets & textiles", archetype="volume_price_consumer", segments=["Machine-made carpets and rugs", "Polypropylene yarn / fibre", "Other (confirm)"],
   variables=[("polymer", "Polypropylene / polymer price (USD/t)", "cost of sales"), ("export_demand", "US/EU housing and export demand", "volume"), ("freight", "Freight cost", "cost"),
              ("export_share", "Export share of sales", "USD exposure"), ("wage_growth", "Wage growth", "conversion cost")]),
 # ---------------------------------------------------------------- consumer
 "EAST.CA": dict(sector="Tobacco", archetype="volume_price_consumer", segments=["Cigarettes (domestic)", "Other tobacco / exports (confirm)"],
   variables=[("cigarette_price", "Retail price increases (policy-approved)", "net price"), ("tobacco_tax", "Excise/tobacco tax rate", "revenue net of tax"), ("volume", "Volume / illicit-trade share", "units"),
              ("leaf_cost", "Tobacco leaf cost (USD/t)", "cost of sales"), ("population_growth", "Population / adult smokers", "volume")]),
 "JUFO.CA": dict(sector="Dairy & juice", archetype="volume_price_consumer",
   segments=["Dairy", "Fermented", "Juice", "Concentrates & Agri", "3rd Party Distribution"],
   reported_history=dict(unit="EGP mn", source="Juhayna FY25 Earnings Release (12 March 2026), 'Revenue By Segment' - read by the Data Center extractor from the English and Arabic PDFs",
                         periods=["FY24", "FY25"],
                         segments={"Dairy": [11644, 15310], "Fermented": [4822, 6929], "Juice": [4526, 6254],
                                   "Concentrates & Agri": [3152, 1401], "3rd Party Distribution": [159, 90]},
                         total=[24303, 29984]),
   variables=[("orange_concentrate", "Global orange-concentrate price (USD/t)", "Concentrates & Agri revenue and juice input cost; the release attributes FY25 margin compression to its normalisation"),
              ("raw_milk", "Raw milk price (EGP/kg) and own-farm share", "dairy and fermented cost of sales"),
              ("packaging_sugar", "Packaging and sugar costs", "cost of sales"),
              ("volume", "Volume growth by segment (release: double-digit in dairy, fermented and juice)", "units"),
              ("price_passthrough", "Price increases and pass-through lag (release: single-digit price adjustments)", "net price"),
              ("export_finished_goods", "Finished-goods exports (USD) - growth of 54% in FY25 per the release", "export revenue and USD exposure"),
              ("capex_net_debt", "Capex programme (EGP 2.98bn in FY25) and net debt (EGP 5.96bn)", "interest cost and free cash flow")]),
 "EFID.CA": dict(sector="Packaged foods", archetype="volume_price_consumer", segments=["Cakes", "Croissants", "Rusks, wafers and bake rolls", "Exports"],
   variables=[("wheat_flour", "Wheat/flour price", "cost of sales"), ("sugar_palm_oil", "Sugar and palm oil prices", "cost of sales"), ("volume", "Volume by brand", "units"),
              ("price_passthrough", "Price increases", "net price"), ("export_share", "Export share", "USD exposure")]),
 "ISPH.CA": dict(sector="Pharma distribution", archetype="volume_price_consumer", segments=["Wholesale distribution", "Other channels (confirm)"],
   variables=[("drug_pricing", "EDA drug-price increases and regulated margins", "net price and margin"), ("volume", "Distribution volume growth", "units"),
              ("working_capital_days", "Receivable/payable days", "financing cost"), ("import_content", "Imported share of products", "FX exposure")]),
 "CLHO.CA": dict(sector="Healthcare", archetype="capacity_utilisation_service", segments=["Inpatient (beds x occupancy x revenue per bed-day)", "Outpatient and clinics", "Other (confirm)"],
   variables=[("beds", "Operational beds / new hospitals", "capacity"), ("occupancy", "Occupancy rate", "volume"), ("arpob", "Revenue per occupied bed-day", "price"),
              ("payor_mix", "Insurance / government payor mix and pricing", "price"), ("doctor_costs", "Doctor and staff cost inflation", "cost"), ("health_insurance", "Universal health insurance roll-out", "demand")]),
 "TALM.CA": dict(sector="Education", archetype="capacity_utilisation_service", segments=["Schools (students x tuition)", "Other services (confirm)"],
   variables=[("enrolment", "Enrolment and capacity of schools", "volume"), ("tuition", "Tuition increases", "price"), ("teacher_wages", "Teacher wage growth", "cost"), ("new_schools", "New school openings", "capacity")]),
 # --------------------------------------------------------- telecom / fintech
 "ETEL.CA": dict(sector="Telecom", archetype="subscribers_arpu", segments=["Data / fixed broadband (subscribers x ARPU)", "Wholesale and international", "Voice and other fixed", "Enterprise", "Associates (Vodafone Egypt, equity method)"],
   variables=[("broadband_subs", "Broadband subscribers", "volume"), ("arpu", "ARPU / tariff regulation (NTRA)", "price"), ("international_traffic", "International wholesale traffic and USD rates", "wholesale revenue"),
              ("network_capex", "Network capex intensity", "capex"), ("associate_profit", "Associate profit growth", "equity income")]),
 "FWRY.CA": dict(sector="Fintech", archetype="transactions_take_rate", segments=["B2B payments", "B2C payments / consumer", "Consumer & micro finance"],
   variables=[("transactions", "Transaction count and average value", "volume"), ("take_rate", "Average fee / take rate", "price"), ("merchants", "Merchants and POS base", "volume"),
              ("credit_book", "Lending book growth and cost of risk", "finance revenue and provisions")]),
 "EFIH.CA": dict(sector="Fintech", archetype="transactions_take_rate", segments=["Payments and collections", "Digital transformation / government contracts", "Investments and other"],
   variables=[("transactions", "Government and private transaction volumes", "volume"), ("take_rate", "Fee per transaction", "price"), ("government_contracts", "Digital-transformation contract awards", "project revenue")]),
 # ------------------------------------------------------------ real estate
 "TMGH.CA": dict(sector="Real estate", archetype="real_estate", segments=["Residential projects (by project)", "Commercial / retail", "Hospitality and services", "Land sales"],
   variables=[("contract_sales", "Contract sales (EGP bn) and launches", "revenue recognition pipeline"), ("price_sqm", "Price per sqm growth (inflation + real)", "price"), ("delivery", "Delivery / construction progress", "timing"),
              ("construction_cost", "Construction cost inflation (steel, cement)", "cost"), ("collections", "Instalment collections", "cash flow"), ("mortgage_rate", "Mortgage / financing rates", "demand")]),
 "PHDC.CA": dict(sector="Real estate", archetype="real_estate", segments=["Residential (by project)", "Commercial and hospitality", "Land sales"],
   variables=[("contract_sales", "Contract sales and launches", "pipeline"), ("price_sqm", "Price per sqm growth", "price"), ("delivery", "Delivery schedule", "timing"), ("construction_cost", "Construction cost inflation", "cost"), ("collections", "Collections", "cash flow")]),
 "EMFD.CA": dict(sector="Real estate", archetype="real_estate", segments=["Residential (by project)", "Commercial / hospitality", "Land sales"],
   variables=[("contract_sales", "Contract sales (USD-linked demand) and launches", "pipeline"), ("price_sqm", "Price per sqm growth", "price"), ("delivery", "Delivery schedule", "timing"), ("construction_cost", "Construction cost inflation", "cost"), ("fx", "EGP per USD", "foreign demand")]),
 "OCDI.CA": dict(sector="Real estate", archetype="real_estate", segments=["Residential (by project)", "Commercial and retail", "Land sales"],
   variables=[("contract_sales", "Contract sales and launches", "pipeline"), ("price_sqm", "Price per sqm growth", "price"), ("delivery", "Delivery schedule", "timing"), ("construction_cost", "Construction cost inflation", "cost"), ("collections", "Collections", "cash flow")]),
 "MNHD.CA": dict(sector="Real estate", archetype="real_estate", segments=["Residential (by project)", "Commercial", "Land sales"],
   variables=[("contract_sales", "Contract sales and launches", "pipeline"), ("price_sqm", "Price per sqm growth", "price"), ("delivery", "Delivery schedule", "timing"), ("construction_cost", "Construction cost inflation", "cost"), ("collections", "Collections", "cash flow")]),
 "HELI.CA": dict(sector="Real estate", archetype="real_estate", segments=["Land and plot sales", "Residential / commercial development", "Other (confirm)"],
   variables=[("land_bank", "Land bank and release schedule", "supply"), ("price_sqm", "Land price per sqm growth", "price"), ("delivery", "Delivery schedule", "timing"), ("collections", "Collections", "cash flow")]),
 # ------------------------------------------------------------ construction / holdings
 "ORAS.CA": dict(sector="Engineering & construction", archetype="backlog_conversion", segments=["Construction - Egypt", "Construction - Middle East and Africa", "Construction - international / other (confirm)", "Industrial / investments (confirm)"],
   variables=[("backlog", "Backlog and annual burn rate", "revenue"), ("new_awards", "New awards", "backlog replenishment"), ("margin", "Contract margin by region", "profit"),
              ("commodity_costs", "Steel/cement/fuel costs", "cost"), ("public_capex", "Public infrastructure spending", "demand"), ("fx", "EGP per USD", "USD-denominated contracts")]),
 "HRHO.CA": dict(sector="Financial services holding", archetype="financial_holding", segments=["Investment banking", "Brokerage (market turnover x commission)", "Asset management (AUM x fee)", "Non-bank finance (loan book x spread)"],
   variables=[("market_turnover", "EGX value traded", "brokerage revenue"), ("aum", "Assets under management", "fee revenue"), ("loan_book", "NBFI loan book growth and spread", "finance income"),
              ("ipo_activity", "IPO / M&A deal flow", "investment-banking fees"), ("cost_of_risk", "Credit cost on NBFI book", "provisions")]),
 "CCAP.CA": dict(sector="Diversified holding", archetype="diversified_holding", segments=["Energy distribution", "Cement", "Transport and logistics", "Agri-food and mining (confirm all segments in annual report)"],
   variables=[("fuel_volumes", "Energy distribution volumes and regulated margins", "segment revenue"), ("cement_price", "Cement price and volume", "segment revenue"), ("fx", "EGP per USD", "USD debt and revenue"), ("debt_cost", "Cost of debt (T-bill + spread)", "interest")]),
 "EKHO.CA": dict(sector="Diversified holding", archetype="diversified_holding", segments=["Segments to be taken from the latest annual report (not asserted here)"],
   variables=[("segment_drivers", "Per-subsidiary drivers once segments are confirmed", "segment revenue"), ("fx", "EGP per USD", "USD assets"), ("debt_cost", "Cost of debt", "interest")]),
}


def variable_status(key: str) -> str:
    if key in macro.PATHS:
        return "macro path available"
    if key in macro.PENDING:
        return "macro series needed"
    return "input needed"


def entity(ticker: str) -> dict | None:
    e = CATALOG.get(ticker)
    if not e:
        return None
    seen = {k for k, _, _ in e["variables"]}
    common = [c for c in COMMON if c[0] not in seen]
    return dict(e, archetype_text=ARCHETYPES[e["archetype"]], variables=common + list(e["variables"]))
