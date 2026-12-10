"""Keyword table of the Night Watch rule language (Rule Language §2).

Every feature is described declaratively by a FeatureSpec. The rule compiler uses
the same specs to map spoken English onto exactly one keyword, and the feature
engine (features.py) uses them to compute values. One source of truth.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

OUT_TYPES = ("TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY")
IN_TYPES = ("SALARY_CREDIT", "REMITTANCE_IN")
MONEY_TYPES = OUT_TYPES + IN_TYPES

EVENT_TYPES = (
    "ANALYST_VERDICT", "BENEFICIARY_ADD", "BILL_PAY", "CARD_TXN", "DEVICE_CHANGE",
    "LOGIN", "MFS_CASHOUT", "PASSWORD_RESET", "REMITTANCE_IN", "RULES_UPDATE",
    "SALARY_CREDIT", "SESSION_END", "SESSION_START", "SIM_SWAP", "TRANSFER",
)

# Key name -> path inside an event
KEY_PATHS = {
    "account": ("account_id",),
    "customer": ("customer", "id"),
    "card": ("card_id",),
    "device": ("device_id",),
    "payee": ("counterparty", "account_id"),
}


@dataclass(frozen=True)
class FeatureSpec:
    name: str
    agg: str                 # count | distinct | sum | max | last | mins_since
    types: tuple             # event types that count
    key: str                 # account | customer | card | device | payee
    window: Optional[int] = None      # minutes; None = whole night (last / mins_since)
    include_current: bool = False
    filt: Optional[tuple] = None      # (path, op, value) e.g. (("success",), "eq", False)
    attr: Optional[tuple] = None      # path read by distinct/sum/max/last
    missing_if_none: bool = False     # max/last/mins_since -> missing when nothing counts


def _f(name, agg, types, key, window=None, inc=False, filt=None, attr=None):
    missing = agg in ("max", "last", "mins_since")
    return FeatureSpec(name, agg, tuple(types), key, window, inc, filt, attr, missing)


AMOUNT = ("amount",)
FAILED = (("success",), "eq", False)
SUCCESS = (("success",), "eq", True)

FEATURES: dict[str, FeatureSpec] = {}


def _add(spec: FeatureSpec):
    FEATURES[spec.name] = spec


_add(_f("f.agents_90m", "distinct", ["MFS_CASHOUT"], "account", 90, True, attr=("agent_id",)))
_add(_f("f.bills_20m", "count", ["BILL_PAY"], "account", 20))
_add(_f("f.card_30m", "count", ["CARD_TXN"], "card", 30))
_add(_f("f.card_cnt_5m", "count", ["CARD_TXN"], "card", 5))
_add(_f("f.card_count_10m", "count", ["CARD_TXN"], "card", 10))
_add(_f("f.card_max_120m", "max", ["CARD_TXN"], "card", 120, True, attr=AMOUNT))
_add(_f("f.card_max_30m", "max", ["CARD_TXN"], "card", 30, False, attr=AMOUNT))
_add(_f("f.card_txn_15m", "count", ["CARD_TXN"], "card", 15))
_add(_f("f.cash_count_60m", "count", ["MFS_CASHOUT"], "customer", 60))
_add(_f("f.cash_max_45m", "max", ["MFS_CASHOUT"], "account", 45, False, attr=AMOUNT))
_add(_f("f.cashouts_10m", "count", ["MFS_CASHOUT"], "account", 10))
_add(_f("f.cp_senders_30m", "distinct", ["TRANSFER"], "payee", 30, True, attr=("account_id",)))
_add(_f("f.cust_amt_60m", "sum", ["TRANSFER", "LOGIN"], "customer", 60, False, attr=AMOUNT))
_add(_f("f.dev_big_60m", "count", ["TRANSFER", "MFS_CASHOUT"], "device", 60, False,
        filt=(AMOUNT, "gte", 10000)))
_add(_f("f.dev_fail_30m", "count", ["LOGIN"], "device", 30, False, filt=FAILED))
_add(_f("f.dev_people_60m", "distinct", ["LOGIN", "TRANSFER"], "device", 60, False,
        attr=("customer", "id")))
_add(_f("f.devices_60m", "distinct", ["LOGIN"], "customer", 60, False, attr=("device_id",)))
_add(_f("f.failed_25m", "count", ["LOGIN"], "customer", 25, False, filt=FAILED))
for _n in (20, 30, 45, 60):
    _add(_f(f"f.failed_logins_{_n}m", "count", ["LOGIN"], "customer", _n, False, filt=FAILED))
_add(_f("f.last_memo", "last", ["TRANSFER"], "account", attr=("memo",)))
_add(_f("f.last_out_memo", "last", ["TRANSFER", "MFS_CASHOUT"], "account", attr=("memo",)))
_add(_f("f.last_reset_method", "last", ["PASSWORD_RESET"], "customer", attr=("method",)))
_add(_f("f.mins_since_device_change", "mins_since", ["DEVICE_CHANGE"], "customer"))
_add(_f("f.mins_since_fail", "mins_since", ["LOGIN"], "customer", filt=FAILED))
_add(_f("f.mins_since_login", "mins_since", ["LOGIN"], "customer", filt=SUCCESS))
_add(_f("f.mins_since_out", "mins_since", OUT_TYPES, "account"))
_add(_f("f.mins_since_reset", "mins_since", ["PASSWORD_RESET"], "customer"))
_add(_f("f.mins_since_sim_swap", "mins_since", ["SIM_SWAP"], "customer"))
_add(_f("f.new_device", "last", ["DEVICE_CHANGE"], "customer", attr=("new_device_id",)))
_add(_f("f.out_cnt_60m", "count", OUT_TYPES, "account", 60))
for _n in (10, 15, 20, 25, 30):
    _add(_f(f"f.out_count_{_n}m", "count", OUT_TYPES, "account", _n))
_add(_f("f.out_new_sum_90m", "sum", ["TRANSFER"], "account", 90, False,
        filt=(("counterparty", "first_seen"), "is_missing", None), attr=AMOUNT))
_add(_f("f.out_sum_30m_inc", "sum", OUT_TYPES, "account", 30, True, attr=AMOUNT))
for _n in (15, 30, 60, 90):
    _add(_f(f"f.out_sum_{_n}m", "sum", OUT_TYPES, "account", _n, False, attr=AMOUNT))
_add(_f("f.payers_60m", "distinct", ["TRANSFER"], "payee", 60, False, attr=("account_id",)))
_add(_f("f.senders_15m", "distinct", ["TRANSFER"], "payee", 15, True, attr=("account_id",)))
_add(_f("f.senders_to_cp_60m", "distinct", ["TRANSFER"], "payee", 60, True, attr=("account_id",)))
_add(_f("f.small_card_10m", "count", ["CARD_TXN"], "card", 10, False, filt=(AMOUNT, "lte", 100)))
_add(_f("f.tr_max_60m", "max", ["TRANSFER"], "account", 60, False, attr=AMOUNT))

BUILTIN_FACTS = (
    "account.balance",
    "txn.hour",
    "txn.geo_is_home",
    "txn.amount_pct_of_monthly_avg",
    "counterparty.is_new",
    "counterparty.first_seen_days",
    "counterparty.confirmed_fraud",
    "counterparty.mins_since_beneficiary_add",
)

EVENT_FIELDS = (
    "event.type", "event.amount", "event.account_id", "event.customer.id",
    "event.customer.segment", "event.customer.age_band", "event.customer.account_age_days",
    "event.customer.last_active_days", "event.customer.avg_monthly_out",
    "event.customer.home_geo", "event.geo", "event.device_id", "event.rail", "event.memo",
    "event.counterparty.account_id", "event.counterparty.bank", "event.counterparty.name",
    "event.counterparty.first_seen", "event.agent_id", "event.card_id", "event.merchant.id",
    "event.merchant.category", "event.merchant.country", "event.entry_mode",
    "event.biller_category", "event.source", "event.source_country", "event.success",
    "event.old_device_id", "event.new_device_id", "event.method",
    "event.beneficiary.account_id", "event.beneficiary.bank", "event.beneficiary.name",
    "event.ref_seq", "event.verdict",
)

DECISIONS = ("APPROVE", "HOLD", "DECLINE")
REASONS = ("ACCOUNT_TAKEOVER", "MULE_ACTIVITY", "SOCIAL_ENGINEERING_SCAM", "CARD_TESTING",
           "DORMANT_REACTIVATION", "NONE")
OPERATORS = ("eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "contains_any", "is_missing")

SEGMENTS = ("STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL")
AGE_BANDS = ("18-25", "26-35", "36-45", "46-59", "60+")
RAILS = ("NPSB", "BEFTN", "RTGS", "INTERNAL")
ENTRY_MODES = ("ONLINE", "POS")
VERDICTS = ("FRAUD", "LEGIT")


def is_known_fact(name: str) -> bool:
    """True if the keyword table defines this name (event.* paths are open-ended)."""
    if name in FEATURES or name in BUILTIN_FACTS:
        return True
    return name.startswith("event.") and len(name) > 6


def is_graded_fact(name: str) -> bool:
    """Facts echoed in responses: built-ins and features, never event.* fields."""
    return name in FEATURES or name in BUILTIN_FACTS
