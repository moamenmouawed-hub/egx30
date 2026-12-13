"""Standard statement schema: line items, units, period types and the mapping
to the yfinance-style names that the existing valuation code reads.

Sign convention (standardised store): every figure is entered as presented in
the filing's *meaning*, with expenses and cash outflows as POSITIVE magnitudes
(cost of sales, operating expenses, interest expense, tax, capex, dividends
paid). Only credit-loss provisions and profit lines may be negative.
"""
from __future__ import annotations

from dataclasses import dataclass

STMT_TYPES = {
    "income": "Income statement",
    "balance": "Balance sheet",
    "cashflow": "Cash flow statement",
}
PERIOD_TYPES = {
    "annual": "Annual (12 months)",
    "nine_month": "Nine months (cumulative)",
    "semiannual": "Semi-annual (6 months)",
    "quarterly": "Quarterly (3 months)",
}
# Allowed day-span between period_start and period_end for flow statements.
PERIOD_DAYS = {
    "annual": (350, 380),
    "nine_month": (260, 285),
    "semiannual": (170, 195),
    "quarterly": (80, 100),
}
CONSOLIDATION = {"consolidated": "Consolidated", "standalone": "Standalone (separate)"}
UNITS = {"EGP": 1.0, "thousands": 1e3, "millions": 1e6}
DOC_TYPES = {
    "annual": "Annual report / annual financial statements",
    "semiannual": "Semi-annual financial statements",
    "quarterly": "Quarterly financial statements",
    "nine_month": "Nine-month financial statements",
    "other": "Other / supporting document",
}


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    stmt: str
    yf_name: str | None = None      # name used by the existing model code
    applies: str = "both"           # both | corp | bank
    req: str = "none"               # both | corp | bank | none  (required to verify)
    hint: str = ""


F = Field
FIELDS: list[Field] = [
    # ---------------- income statement
    F("revenue", "Revenue (banks: total operating income)", "income", "Total Revenue", req="both"),
    F("cogs", "Cost of sales", "income", "Cost Of Revenue", "corp"),
    F("gross_profit", "Gross profit", "income", "Gross Profit", "corp", "corp"),
    F("operating_expenses", "Operating expenses (SG&A; banks: admin expenses)", "income", "Operating Expense", req="bank"),
    F("operating_income", "Operating profit (EBIT)", "income", "Operating Income", "corp", "corp"),
    F("interest_income", "Interest income", "income", None, "bank"),
    F("net_interest_income", "Net interest income", "income", "Net Interest Income", "bank", "bank"),
    F("fee_income", "Net fee & commission income", "income", None, "bank"),
    F("interest_expense", "Finance costs / interest expense", "income", "Interest Expense", req="corp"),
    F("provisions", "Credit loss provisions (impairment charge)", "income", "Credit Losses Provision", "bank", "bank"),
    F("pretax_income", "Profit before tax", "income", "Pretax Income", req="both"),
    F("tax_expense", "Income tax expense", "income", "Tax Provision", req="both"),
    F("profit_for_period", "Profit for the period (incl. minority interest)", "income",
      "Net Income Including Noncontrolling Interests", req="both"),
    F("net_income", "Profit attributable to owners of the parent", "income", "Net Income", req="both",
      hint="Standalone statements: same as profit for the period."),
    F("eps", "Earnings per share (EGP)", "income", "Basic EPS"),
    # ---------------- balance sheet
    F("cash", "Cash and cash equivalents", "balance", "Cash And Cash Equivalents", req="corp"),
    F("receivables", "Trade & other receivables", "balance", "Accounts Receivable", "corp", "corp"),
    F("inventory", "Inventories", "balance", "Inventory", "corp", "corp", "Enter 0 if the company holds none."),
    F("current_assets", "Total current assets", "balance", "Current Assets", "corp", "corp"),
    F("ppe_net", "Property, plant & equipment (net)", "balance", "Net PPE", "corp", "corp"),
    F("loans_net", "Net loans and advances to customers", "balance", None, "bank"),
    F("total_assets", "Total assets", "balance", "Total Assets", req="both"),
    F("payables", "Trade & other payables", "balance", "Accounts Payable", "corp", "corp"),
    F("current_liabilities", "Total current liabilities", "balance", "Current Liabilities", "corp", "corp"),
    F("short_term_debt", "Short-term borrowings (incl. current portion)", "balance", None, "corp", "corp",
      "Enter 0 if none - a blank is not treated as zero."),
    F("long_term_debt", "Long-term borrowings", "balance", None, "corp", "corp",
      "Enter 0 if none - a blank is not treated as zero."),
    F("customer_deposits", "Customer deposits", "balance", None, "bank"),
    F("total_liabilities", "Total liabilities", "balance", "Total Liabilities Net Minority Interest", req="both"),
    F("equity", "Equity attributable to owners of the parent", "balance", "Stockholders Equity", req="both"),
    F("total_equity", "Total equity (incl. minority interest)", "balance", "Total Equity Gross Minority Interest", req="both"),
    # ---------------- cash flow
    F("cfo", "Net cash from operating activities", "cashflow", "Operating Cash Flow", req="both"),
    F("cfi", "Net cash from investing activities", "cashflow", "Investing Cash Flow", req="both"),
    F("cff", "Net cash from financing activities", "cashflow", "Financing Cash Flow", req="both"),
    F("fx_effect", "Effect of exchange-rate changes on cash", "cashflow", "Effect Of Exchange Rate Changes"),
    F("net_change_cash", "Net change in cash and equivalents", "cashflow", "Changes In Cash", req="both"),
    F("cash_end", "Cash and equivalents at end of period", "cashflow", "End Cash Position"),
    F("depreciation_amortization", "Depreciation & amortisation", "cashflow", "Depreciation And Amortization", req="corp"),
    F("capex", "Purchase of PPE / capex (enter as positive)", "cashflow", "Capital Expenditure", req="corp"),
    F("dividends_paid", "Dividends paid (enter as positive; 0 if none)", "cashflow", "Cash Dividends Paid", req="corp"),
]
FIELD_BY_KEY = {f.key: f for f in FIELDS}
# The model code reads these as negative outflows (it applies abs(), but we follow yfinance).
NEGATE_ON_EXPORT = {"capex", "dividends_paid"}
NON_NEGATIVE = {"cogs", "operating_expenses", "interest_expense", "tax_expense", "capex", "dividends_paid",
                "cash", "receivables", "inventory", "ppe_net", "payables", "short_term_debt", "long_term_debt",
                "total_assets", "total_liabilities", "current_assets", "current_liabilities"}


def kind_of(is_bank: bool) -> str:
    return "bank" if is_bank else "corporate"


def _applies(f: Field, kind: str) -> bool:
    return f.applies == "both" or (f.applies == "bank") == (kind == "bank")


def fields_for(stmt_type: str, kind: str) -> list[Field]:
    return [f for f in FIELDS if f.stmt == stmt_type and _applies(f, kind)]


def required_keys(stmt_type: str, kind: str) -> list[str]:
    out = []
    for f in fields_for(stmt_type, kind):
        if f.req == "both" or (f.req == "bank" and kind == "bank") or (f.req == "corp" and kind != "bank"):
            out.append(f.key)
    return out
