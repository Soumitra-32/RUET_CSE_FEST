"""Natural-language phrase dictionary for the deterministic rule compiler.

Data only: nothing here changes how app/rulecompiler.py parses. The dictionary records, for
every keyword the project supports (app/keywords.py), the ways the risk desk may say it, and
the exact meaning each wording must compile to. tests/test_phrase_dictionary.py turns every
entry into a semantic test, and tests/phrase_report.py measures compiler accuracy against it.

Principles (Rule Language §1.7 desk conventions):
* A wording maps to exactly ONE keyword, or to an explicit rejection/uncertain result.
* Similar words are not synonyms. Near-miss pairs (NEAR_MISS_PAIRS) record the wrong reading
  that must never be produced.
* Comparators keep their exact mathematical meaning: "at least" = gte, "more than" = gt,
  "no more than" = lte, "less than" = lt. They are never normalised into each other.
* Wordings the desk never uses (vague amounts, "unless", "block", a bare "A or B and C") are
  listed under AMBIGUOUS_PHRASES with an expected rejection or uncertain result, never a guess.
* Anything the keyword table does not define reads as the undefined fact (x.undefined), which
  is missing at evaluation time (Rule Language §1.6 item 5).
"""
from __future__ import annotations

from dataclasses import dataclass, field

UNDEF = "x.undefined"


def L(fact, op, value):
    return {"fact": fact, "op": op, "value": value}


# =============================================================================
# Comparators (COMPARISON_PHRASES)
# =============================================================================
# shape -> list of (template, op). "{n}" is the number. Templates follow §1.7 boundaries.
COMPARISON_PHRASES = {
    "count": [("is {n} or more", "gte"), ("is at least {n}", "gte"), ("is more than {n}", "gt"),
              ("is {n} or less", "lte"), ("is no more than {n}", "lte"), ("is less than {n}", "lt")],
    "taka": [("is {n} Taka or more", "gte"), ("is at least {n} Taka", "gte"), ("is more than {n} Taka", "gt"),
             ("is {n} Taka or less", "lte"), ("is no more than {n} Taka", "lte"), ("is less than {n} Taka", "lt")],
    "ago": [("{n} minutes ago or less", "lte"), ("no more than {n} minutes ago", "lte"), ("less than {n} minutes ago", "lt"),
            ("{n} minutes ago or more", "gte"), ("at least {n} minutes ago", "gte"), ("more than {n} minutes ago", "gt")],
    "days_ago": [("{n} days ago or less", "lte"), ("no more than {n} days ago", "lte"), ("less than {n} days ago", "lt"),
                 ("{n} days ago or more", "gte"), ("at least {n} days ago", "gte"), ("more than {n} days ago", "gt")],
    "days": [("{n} days or more", "gte"), ("at least {n} days", "gte"), ("more than {n} days", "gt"),
             ("{n} days or less", "lte"), ("no more than {n} days", "lte"), ("less than {n} days", "lt")],
}
# Wordings the desk never uses for a boundary (§1.7 "vague words are never used").
NON_SPEC_COMPARATORS = ["above", "below", "over", "under", "minimum", "maximum", "around", "about",
                        "roughly", "between", "exactly", "up to", "too much", "a lot"]


# =============================================================================
# Outcome wording (ACTION_PHRASES)
# =============================================================================
@dataclass(frozen=True)
class Frame:
    text: str           # full rule with "{c}" for the condition
    decision: str
    reason: str
    freeze: bool
    stop: bool
    category: str = "word_order"


ACTION_PHRASES = [
    Frame("If {c}, hold it for the analysts as mule activity, and keep checking the rest.", "HOLD", "MULE_ACTIVITY", False, False, "canonical"),
    Frame("Decline it as an account takeover and freeze the account when {c}. Don't check any further rules.", "DECLINE", "ACCOUNT_TAKEOVER", True, True),
    Frame("When {c}, hold it as a social engineering scam and keep checking the rest.", "HOLD", "SOCIAL_ENGINEERING_SCAM", False, False),
    Frame("If {c}, decline it as card testing, and don't check any further rules.", "DECLINE", "CARD_TESTING", False, True),
    Frame("Approve it with no fraud reason if {c}, and keep checking the rest.", "APPROVE", "NONE", False, False),
    Frame("Hold it for the analysts as a dormant reactivation whenever {c}, and keep checking the rest.", "HOLD", "DORMANT_REACTIVATION", False, False),
    Frame("If {c}, then decline it as mule activity, freeze the account, and don't check any further rules.", "DECLINE", "MULE_ACTIVITY", True, True),
]

# Outcome words the desk never uses (§1.7): a rule built only on them has no decision -> rejected.
FORBIDDEN_OUTCOME_WORDS = ["block it", "reject it", "flag it", "allow it", "stop the payment", "deny it", "let it through"]


# =============================================================================
# Keyword wordings (KEYWORD_PHRASES, KEYWORD_SYNONYMS, INFORMAL_PHRASES)
# =============================================================================
@dataclass(frozen=True)
class Phrase:
    """One wording of one keyword.

    shape  'count' | 'taka' | 'ago' | 'days_ago' | 'days': text has '{v}' for a comparator phrase,
           expected leaf is {fact, <comparator op>, n}.
    shape  'fixed': text is a complete condition; expected leaf is {fact, op, value}.
    """
    text: str
    fact: str
    shape: str
    n: int = 3
    op: str | None = None
    value: object = None
    category: str = "canonical"     # canonical | synonym | informal | banking
    note: str = ""


P = Phrase
OUT4 = "outgoing payments (transfers, MFS cash-outs, card payments or bill payments)"
OUT4_BARE = "transfers, MFS cash-outs, card payments or bill payments"

KEYWORD_PHRASES: dict[str, list[Phrase]] = {
    # ---------------------------------------------------------------- features
    "f.agents_90m": [
        P("the number of different agents who paid MFS cash-outs from this account in the 90 minutes before this one, including this one, {v}", "f.agents_90m", "count"),
        P("the number of distinct MFS agents that paid out cash-outs from this account in the last 90 minutes, this one included, {v}", "f.agents_90m", "count", category="synonym"),
        P("how many different agents paid MFS cash-outs from this account in the 90 minutes before this one, counting this one, {v}", "f.agents_90m", "count", category="informal"),
    ],
    "f.bills_20m": [
        P("the number of bill payments from this account in the 20 minutes before this one {v}", "f.bills_20m", "count"),
        P("the number of bill payments this account made in the 20 minutes before this one, not counting this one, {v}", "f.bills_20m", "count", category="synonym"),
        P("the count of bill payments from this account in the previous 20 minutes {v}", "f.bills_20m", "count", category="banking"),
    ],
    "f.card_30m": [
        P("the number of card payments on this card in the 30 minutes before this one {v}", "f.card_30m", "count"),
        P("the number of card payments made with the same card in the 30 minutes before this one {v}", "f.card_30m", "count", category="synonym"),
    ],
    "f.card_cnt_5m": [
        P("the number of card payments on this card in the 5 minutes before this one {v}", "f.card_cnt_5m", "count", n=2),
        P("the number of card payments made with the same card in the last 5 minutes {v}", "f.card_cnt_5m", "count", n=2, category="synonym"),
    ],
    "f.card_count_10m": [
        P("the number of card payments on this card in the 10 minutes before this one {v}", "f.card_count_10m", "count"),
        P("the number of card payments made with the same card in the previous 10 minutes {v}", "f.card_count_10m", "count", category="synonym"),
    ],
    "f.card_txn_15m": [
        P("the number of card payments on this card in the 15 minutes before this one {v}", "f.card_txn_15m", "count", n=5),
        P("the number of card payments made with the same card in the 15 minutes leading up to this one {v}", "f.card_txn_15m", "count", n=5, category="synonym"),
    ],
    "f.card_max_120m": [
        P("the largest amount among the card payments of this card in the 120 minutes before this one, including this one, {v}", "f.card_max_120m", "taka", n=20000),
        P("the biggest card payment on this card in the last 120 minutes, this one included, {v}", "f.card_max_120m", "taka", n=20000, category="synonym"),
    ],
    "f.card_max_30m": [
        P("the largest amount among the card payments of this card in the 30 minutes before this one {v}", "f.card_max_30m", "taka", n=5000),
        P("the biggest card payment on this card in the 30 minutes before this one, not counting this one, {v}", "f.card_max_30m", "taka", n=5000, category="synonym"),
    ],
    "f.cash_count_60m": [
        P("the number of MFS cash-outs by the same customer in the 60 minutes before this one {v}", "f.cash_count_60m", "count"),
        P("the number of MFS cash-outs this customer made in the previous 60 minutes {v}", "f.cash_count_60m", "count", category="synonym"),
    ],
    "f.cash_max_45m": [
        P("the largest MFS cash-out amount from this account in the 45 minutes before this one {v}", "f.cash_max_45m", "taka", n=30000),
        P("the biggest MFS cash-out from this account in the last 45 minutes {v}", "f.cash_max_45m", "taka", n=30000, category="synonym"),
    ],
    "f.cashouts_10m": [
        P("the number of MFS cash-outs from this account in the 10 minutes before this one {v}", "f.cashouts_10m", "count"),
        P("the number of MFS cash-outs this account made in the previous 10 minutes {v}", "f.cashouts_10m", "count", category="synonym"),
    ],
    "f.cp_senders_30m": [
        P("the number of different accounts that sent transfers to this payee in the 30 minutes before this one, including this one, {v}", "f.cp_senders_30m", "count"),
        P("the number of distinct accounts that sent transfers to the same payee in the last 30 minutes, this one included, {v}", "f.cp_senders_30m", "count", category="synonym"),
        P("the number of different accounts that transferred money to this recipient in the 30 minutes before this one, counting this one, {v}", "f.cp_senders_30m", "count", category="banking"),
    ],
    "f.cust_amt_60m": [
        P("the total amount of transfers or logins by the same customer in the 60 minutes before this one {v}", "f.cust_amt_60m", "taka", n=100000),
        P("the sum of the amounts of transfers or logins of this customer in the previous 60 minutes {v}", "f.cust_amt_60m", "taka", n=100000, category="synonym"),
    ],
    "f.dev_big_60m": [
        P("the number of transfers or MFS cash-outs of at least 10000 Taka from the same device in the 60 minutes before this one {v}", "f.dev_big_60m", "count", n=2),
        P("the number of transfers or MFS cash-outs of 10000 Taka or more made on this device in the last 60 minutes {v}", "f.dev_big_60m", "count", n=2, category="synonym"),
    ],
    "f.dev_fail_30m": [
        P("the number of failed logins on the same device in the 30 minutes before this event {v}", "f.dev_fail_30m", "count"),
        P("the number of unsuccessful logins on this device in the previous 30 minutes {v}", "f.dev_fail_30m", "count", category="synonym"),
    ],
    "f.dev_people_60m": [
        P("the number of different customers who logged in or made transfers on the same device in the 60 minutes before this one {v}", "f.dev_people_60m", "count"),
        P("the number of distinct customers who logged in or made transfers on this device in the last 60 minutes {v}", "f.dev_people_60m", "count", category="synonym"),
    ],
    "f.devices_60m": [
        P("the number of different devices the customer logged in from in the 60 minutes before this one {v}", "f.devices_60m", "count"),
        P("the number of distinct devices this customer logged in from in the previous 60 minutes {v}", "f.devices_60m", "count", category="synonym"),
    ],
    "f.failed_25m": [
        P("the number of failed logins of the customer in the 25 minutes before this event {v}", "f.failed_25m", "count"),
        P("the number of unsuccessful logins by this customer in the last 25 minutes {v}", "f.failed_25m", "count", category="synonym"),
    ],
    "f.failed_logins_20m": [
        P("the number of failed logins of the customer in the 20 minutes before this event {v}", "f.failed_logins_20m", "count", n=2),
    ],
    "f.failed_logins_30m": [
        P("the number of failed logins of the customer in the 30 minutes before this event {v}", "f.failed_logins_30m", "count", n=2),
        P("the number of failed login attempts by this customer in the previous 30 minutes {v}", "f.failed_logins_30m", "count", n=2, category="synonym"),
    ],
    "f.failed_logins_45m": [
        P("the number of failed logins of the customer in the 45 minutes before this event {v}", "f.failed_logins_45m", "count", n=2),
        P("the number of unsuccessful logins by the customer in the last 45 minutes {v}", "f.failed_logins_45m", "count", n=2, category="synonym"),
    ],
    "f.failed_logins_60m": [
        P("the number of failed logins of the customer in the 60 minutes before this event {v}", "f.failed_logins_60m", "count", n=2),
    ],
    "f.last_memo": [
        P("the memo of this account's latest earlier transfer contains any of these, ignoring case: \"gift\", \"lottery\"", "f.last_memo", "fixed", op="contains_any", value=["gift", "lottery"]),
        P("the memo of the most recent earlier transfer from this account is \"loan\"", "f.last_memo", "fixed", op="eq", value="loan", category="synonym"),
    ],
    "f.last_out_memo": [
        P("the memo of the latest earlier transfer or MFS cash-out of this account is \"loan\"", "f.last_out_memo", "fixed", op="eq", value="loan"),
        P("the memo of this account's most recent earlier transfer or MFS cash-out contains any of these, ignoring case: \"ধার\"", "f.last_out_memo", "fixed", op="contains_any", value=["ধার"], category="synonym"),
    ],
    "f.last_reset_method": [
        P("the method of the customer's latest password reset is \"CALL_CENTER\"", "f.last_reset_method", "fixed", op="eq", value="CALL_CENTER"),
        P("the method of the customer's most recent password reset is one of these: \"CALL_CENTER\", \"EMAIL\"", "f.last_reset_method", "fixed", op="in", value=["CALL_CENTER", "EMAIL"], category="synonym"),
    ],
    "f.new_device": [
        P("the new device of the customer's latest device change is \"D-77\"", "f.new_device", "fixed", op="eq", value="D-77"),
        P("the new device of the customer's most recent device change is not equal to \"D-1\"", "f.new_device", "fixed", op="neq", value="D-1", category="synonym"),
    ],
    "f.mins_since_device_change": [
        P("the customer's latest device change was {v}", "f.mins_since_device_change", "ago", n=20),
        P("the customer changed their device {v}", "f.mins_since_device_change", "ago", n=20, category="synonym"),
    ],
    "f.mins_since_fail": [
        P("the customer's latest failed login was {v}", "f.mins_since_fail", "ago", n=10),
        P("the customer's most recent unsuccessful login was {v}", "f.mins_since_fail", "ago", n=10, category="synonym"),
    ],
    "f.mins_since_login": [
        P("the customer's last successful login was {v}", "f.mins_since_login", "ago", n=5),
        P("the customer's most recent successful login was {v}", "f.mins_since_login", "ago", n=5, category="synonym"),
    ],
    "f.mins_since_out": [
        P("this account's latest outgoing payment (a transfer, MFS cash-out, card payment or bill payment) was {v}", "f.mins_since_out", "ago", n=1),
        P("the account's most recent outgoing payment (a transfer, MFS cash-out, card payment or bill payment) was made {v}", "f.mins_since_out", "ago", n=1, category="synonym"),
    ],
    "f.mins_since_reset": [
        P("the customer's password was reset {v}", "f.mins_since_reset", "ago", n=30),
        P("the customer's latest password reset was {v}", "f.mins_since_reset", "ago", n=30, category="synonym"),
    ],
    "f.mins_since_sim_swap": [
        P("the customer's SIM was swapped {v}", "f.mins_since_sim_swap", "ago", n=60),
        P("the customer's latest SIM swap was {v}", "f.mins_since_sim_swap", "ago", n=60, category="synonym"),
        P("the customer's SIM card was replaced {v}", "f.mins_since_sim_swap", "ago", n=60, category="informal",
          note="'replaced' is only a synonym when the subject is the SIM card"),
    ],
    "f.out_cnt_60m": [
        P(f"the number of {OUT4} from this account in the 60 minutes before this one {{v}}", "f.out_cnt_60m", "count", n=5),
        P(f"the number of {OUT4} this account made in the previous 60 minutes {{v}}", "f.out_cnt_60m", "count", n=5, category="synonym"),
    ],
    "f.out_count_10m": [
        P(f"the number of {OUT4} from this account in the 10 minutes before this one {{v}}", "f.out_count_10m", "count", n=2),
        P(f"the number of {OUT4} this account made in the last 10 minutes {{v}}", "f.out_count_10m", "count", n=2, category="synonym"),
        P(f"the number of {OUT4} from this account in the 10 minutes before this one, not counting this one, {{v}}", "f.out_count_10m", "count", n=2, category="banking"),
    ],
    "f.out_count_15m": [
        P(f"the number of {OUT4} from this account in the 15 minutes before this one {{v}}", "f.out_count_15m", "count"),
    ],
    "f.out_count_20m": [
        P(f"the number of {OUT4} from this account in the 20 minutes before this one {{v}}", "f.out_count_20m", "count"),
    ],
    "f.out_count_25m": [
        P(f"the number of {OUT4} from this account in the 25 minutes before this one {{v}}", "f.out_count_25m", "count"),
    ],
    "f.out_count_30m": [
        P(f"the number of {OUT4} from this account in the 30 minutes before this one {{v}}", "f.out_count_30m", "count", n=4),
    ],
    "f.out_new_sum_90m": [
        P("the total amount of transfers from this account to payees it had never paid before, in the 90 minutes before this one, {v}", "f.out_new_sum_90m", "taka", n=50000),
        P("the sum of transfers from this account to new payees in the previous 90 minutes {v}", "f.out_new_sum_90m", "taka", n=50000, category="synonym"),
    ],
    "f.out_sum_15m": [
        P(f"the total amount of {OUT4} from this account in the 15 minutes before this one {{v}}", "f.out_sum_15m", "taka", n=20000),
    ],
    "f.out_sum_30m": [
        P(f"the total amount of {OUT4} from this account in the 30 minutes before this one {{v}}", "f.out_sum_30m", "taka", n=40000),
        P(f"the total amount of {OUT4} from this account in the 30 minutes before this one, not counting this one, {{v}}", "f.out_sum_30m", "taka", n=40000, category="synonym"),
    ],
    "f.out_sum_30m_inc": [
        P(f"the total amount of {OUT4} from this account in the 30 minutes before this one, including this one, {{v}}", "f.out_sum_30m_inc", "taka", n=40000),
        P(f"the total amount of {OUT4} from this account in the last 30 minutes, this one included, {{v}}", "f.out_sum_30m_inc", "taka", n=40000, category="synonym"),
    ],
    "f.out_sum_60m": [
        P(f"the total amount of {OUT4} from this account in the 60 minutes before this one {{v}}", "f.out_sum_60m", "taka", n=20000),
        P(f"the combined amount of {OUT4} this account made in the previous 60 minutes {{v}}", "f.out_sum_60m", "taka", n=20000, category="synonym"),
    ],
    "f.out_sum_90m": [
        P(f"the total amount of {OUT4} from this account in the 90 minutes before this one {{v}}", "f.out_sum_90m", "taka", n=60000),
    ],
    "f.payers_60m": [
        P("the number of different accounts that sent transfers to the same payee account in the 60 minutes before this one, not counting this one, {v}", "f.payers_60m", "count", n=4),
        P("the number of distinct accounts that sent transfers to this payee in the previous 60 minutes, excluding this one, {v}", "f.payers_60m", "count", n=4, category="synonym"),
    ],
    "f.senders_15m": [
        P("the number of different accounts that sent transfers to this payee in the 15 minutes before this one, including this one, {v}", "f.senders_15m", "count"),
        P("the number of distinct accounts that sent transfers to the same payee in the last 15 minutes, this one included, {v}", "f.senders_15m", "count", category="synonym"),
    ],
    "f.senders_to_cp_60m": [
        P("the number of different accounts that sent transfers to this payee in the 60 minutes before this one, this one included, {v}", "f.senders_to_cp_60m", "count", n=2),
        P("the number of distinct accounts that sent transfers to the same payee in the previous 60 minutes, including this one, {v}", "f.senders_to_cp_60m", "count", n=2, category="synonym"),
    ],
    "f.small_card_10m": [
        P("the number of card payments of 100 Taka or less on the same card in the 10 minutes before this one {v}", "f.small_card_10m", "count"),
        P("the number of card payments of no more than 100 Taka made with this card in the last 10 minutes {v}", "f.small_card_10m", "count", category="synonym"),
    ],
    "f.tr_max_60m": [
        P("the largest transfer from this account in the 60 minutes before this one {v}", "f.tr_max_60m", "taka", n=50000),
        P("the biggest transfer this account made in the previous 60 minutes {v}", "f.tr_max_60m", "taka", n=50000, category="synonym"),
    ],
    # ---------------------------------------------------------------- built-ins
    "account.balance": [
        P("the available balance {v}", "account.balance", "taka", n=5000),
        P("the account's available balance {v}", "account.balance", "taka", n=5000, category="synonym"),
        P("the money the customer could still spend {v}", "account.balance", "taka", n=5000, category="informal"),
    ],
    "txn.hour": [
        P("the hour in Dhaka {v}", "txn.hour", "count", n=2),
        P("the hour on a clock in Dhaka {v}", "txn.hour", "count", n=2, category="synonym"),
    ],
    "txn.geo_is_home": [
        P("the payment was made in the customer's home city or district", "txn.geo_is_home", "fixed", op="eq", value=True),
        P("the event was made outside the customer's home city or district", "txn.geo_is_home", "fixed", op="eq", value=False, category="synonym"),
        P("whether the payment was made in the customer's home city or district equals false", "txn.geo_is_home", "fixed", op="eq", value=False, category="banking"),
    ],
    "txn.amount_pct_of_monthly_avg": [
        P("the amount as a percentage of the customer's average monthly outgoing amount is more than 250", "txn.amount_pct_of_monthly_avg", "fixed", op="gt", value=250),
        P("the amount is 300 percent or more of the customer's average monthly outgoing amount", "txn.amount_pct_of_monthly_avg", "fixed", op="gte", value=300, category="synonym"),
    ],
    "counterparty.is_new": [
        P("it's a transfer to a payee they have never paid before", "counterparty.is_new", "fixed", op="eq", value=True),
        P("the payee is new", "counterparty.is_new", "fixed", op="eq", value=True, category="synonym"),
        P("the customer has never paid this payee before", "counterparty.is_new", "fixed", op="eq", value=True, category="informal"),
    ],
    "counterparty.first_seen_days": [
        P("the customer first paid this payee {v}", "counterparty.first_seen_days", "days_ago", n=2),
    ],
    "counterparty.confirmed_fraud": [
        P("the payee has been confirmed as a fraudster by the bank's analysts", "counterparty.confirmed_fraud", "fixed", op="eq", value=True),
        P("the payee is a confirmed fraudster", "counterparty.confirmed_fraud", "fixed", op="eq", value=True, category="synonym"),
    ],
    "counterparty.mins_since_beneficiary_add": [
        P("the payee was added as a beneficiary {v}", "counterparty.mins_since_beneficiary_add", "ago", n=30),
        P("the customer added this payee as a beneficiary {v}", "counterparty.mins_since_beneficiary_add", "ago", n=30, category="synonym"),
    ],
    # ---------------------------------------------------------------- event fields
    "event.amount": [
        P("the amount {v}", "event.amount", "taka", n=50000),
        P("the payment amount {v}", "event.amount", "taka", n=50000, category="synonym"),
    ],
    "event.rail": [
        P("the transfer is sent by RTGS", "event.rail", "fixed", op="eq", value="RTGS"),
        P("the rail is one of these: RTGS, BEFTN", "event.rail", "fixed", op="in", value=["RTGS", "BEFTN"], category="synonym"),
        P("the rail is not equal to \"INTERNAL\"", "event.rail", "fixed", op="neq", value="INTERNAL", category="banking"),
    ],
    "event.memo": [
        P("the memo contains any of these, ignoring case: \"lottery\", \"prize\"", "event.memo", "fixed", op="contains_any", value=["lottery", "prize"]),
        P("the memo is missing or null", "event.memo", "fixed", op="is_missing", value=None, category="synonym"),
    ],
    "event.customer.segment": [
        P("the customer's segment is one of \"ELDERLY\", \"STUDENT\"", "event.customer.segment", "fixed", op="in", value=["ELDERLY", "STUDENT"]),
        P("the customer's segment is \"BUSINESS\"", "event.customer.segment", "fixed", op="eq", value="BUSINESS", category="synonym"),
    ],
    "event.customer.age_band": [
        P("the customer is aged 60 or more", "event.customer.age_band", "fixed", op="eq", value="60+"),
        P("the customer's age band is \"18-25\"", "event.customer.age_band", "fixed", op="eq", value="18-25", category="synonym"),
    ],
    "event.customer.account_age_days": [
        P("the account was opened {v}", "event.customer.account_age_days", "days_ago", n=30),
    ],
    "event.customer.last_active_days": [
        P("the customer was last active {v} before tonight", "event.customer.last_active_days", "days", n=180),
    ],
    "event.customer.avg_monthly_out": [
        P("the customer's average monthly outgoing amount {v}", "event.customer.avg_monthly_out", "taka", n=10000),
    ],
    "event.customer.home_geo": [
        P("the customer's home city or district is \"Dhaka\"", "event.customer.home_geo", "fixed", op="eq", value="Dhaka"),
        P("the customer's usual city or district is \"Khulna\"", "event.customer.home_geo", "fixed", op="eq", value="Khulna", category="synonym"),
    ],
    "event.geo": [
        P("the place where it was made is \"Dhaka\"", "event.geo", "fixed", op="eq", value="Dhaka"),
        P("the city or district where it was made is one of these: \"Chattogram\", \"Sylhet\"", "event.geo", "fixed", op="in", value=["Chattogram", "Sylhet"], category="synonym"),
    ],
    "event.device_id": [
        P("the device used is not equal to \"D-1\"", "event.device_id", "fixed", op="neq", value="D-1"),
    ],
    "event.merchant.category": [
        P("the merchant's category is \"JEWELLERY\"", "event.merchant.category", "fixed", op="eq", value="JEWELLERY"),
        P("the merchant sells \"ELECTRONICS\"", "event.merchant.category", "fixed", op="eq", value="ELECTRONICS", category="synonym"),
    ],
    "event.merchant.country": [
        P("the merchant's country is none of these: \"BD\"", "event.merchant.country", "fixed", op="not_in", value=["BD"]),
    ],
    "event.entry_mode": [
        P("the card payment was made online", "event.entry_mode", "fixed", op="eq", value="ONLINE"),
        P("the card was used at a point of sale", "event.entry_mode", "fixed", op="eq", value="POS", category="synonym"),
    ],
    "event.biller_category": [
        P("the biller category is \"GAS\"", "event.biller_category", "fixed", op="eq", value="GAS"),
        P("the bill is for \"ELECTRICITY\"", "event.biller_category", "fixed", op="eq", value="ELECTRICITY", category="synonym"),
    ],
    "event.agent_id": [
        P("the agent is \"AG-7\"", "event.agent_id", "fixed", op="eq", value="AG-7"),
        P("the cash-out agent is \"AG-1\"", "event.agent_id", "fixed", op="eq", value="AG-1", category="synonym"),
    ],
    "event.counterparty.bank": [
        P("the payee's bank is one of these: \"City Bank\", \"BRAC Bank\"", "event.counterparty.bank", "fixed", op="in", value=["City Bank", "BRAC Bank"]),
    ],
    "event.counterparty.name": [
        P("the payee's name contains any of these, ignoring case: \"traders\"", "event.counterparty.name", "fixed", op="contains_any", value=["traders"]),
    ],
}

# Short reference of term synonyms and the contexts where they are safe (BANKING_TERMINOLOGY).
KEYWORD_SYNONYMS = {
    "payee": {"safe": ["recipient", "receiving account", "counterparty", "the same payee account"],
              "unsafe": {"beneficiary": "only means payee in 'added as a beneficiary' (BENEFICIARY_ADD); elsewhere it is ambiguous"}},
    "SIM swapped": {"safe": ["SIM swap", "SIM card was replaced", "SIM was changed"],
                    "unsafe": {"new SIM detected": "no event says 'detected'; say when the swap happened"}},
    "failed login": {"safe": ["unsuccessful login", "failed login attempt"],
                     "unsafe": {"login": "all logins, a different (undefined) count"}},
    "outgoing payments": {"safe": [OUT4, OUT4_BARE],
                          "unsafe": {"payments": "must list the four kinds (§1.7)", "transfers": "transfers only, a different feature"}},
    "including this one": {"safe": ["this one included", "counting this one", "up to and including this one"],
                           "unsafe": {"before this one": "says nothing about inclusion; the default is NOT included"}},
    "available balance": {"safe": ["the account's available balance", "the money the customer could still spend"],
                          "unsafe": {"amount": "the payment amount, not the balance"}},
}
BANKING_TERMINOLOGY = KEYWORD_SYNONYMS

TEMPORAL_PHRASES = [
    # (window wording, minutes, include_current) on f.out_count_10m-style subjects
    ("in the {w} minutes before this one", None),
    ("in the last {w} minutes", None),
    ("in the previous {w} minutes", None),
    ("in the {w} minutes leading up to this one", None),
    ("in the {w} minutes before this one, including this one", True),
    ("in the {w} minutes before this one, not counting this one", False),
]


# =============================================================================
# Exact cases: logic, negation, values, Bangla (LOGICAL_PHRASES, NEGATION_PHRASES, BANGLA_PHRASES)
# =============================================================================
@dataclass(frozen=True)
class Case:
    text: str                       # full rule text
    when: object                    # exact expected compiled condition, or None for a rejection
    outcome: tuple = ("HOLD", "MULE_ACTIVITY", False, False)
    category: str = "logic"
    note: str = ""
    must_not: object = None         # a wrong reading that must never be produced
    expect: str = "exact"           # exact | reject_or_uncertain


HOLD_TAIL = ", hold it for the analysts as mule activity, and keep checking the rest."
AMT = lambda op, n: L("event.amount", op, n)            # noqa: E731
NEW = L("counterparty.is_new", "eq", True)
SIM60 = L("f.mins_since_sim_swap", "lte", 60)
HOME = L("event.customer.home_geo", "eq", "Dhaka")

LOGICAL_PHRASES = [
    Case("If both the amount is 1000 or more and the payee is new" + HOLD_TAIL, {"all": [AMT("gte", 1000), NEW]}),
    Case("If either the amount is 50000 Taka or more or the payee is new" + HOLD_TAIL, {"any": [AMT("gte", 50000), NEW]}),
    Case("If all of these hold: the amount is 1000 or more; the merchant's category is \"JEWELLERY\"; and the card was used online, decline it as card testing and keep checking the rest.",
         {"all": [AMT("gte", 1000), L("event.merchant.category", "eq", "JEWELLERY"), L("event.entry_mode", "eq", "ONLINE")]},
         ("DECLINE", "CARD_TESTING", False, False)),
    Case("Hold it as mule activity and keep checking the rest if any one of these is true: the amount is 90000 or more, the biller category is \"GAS\", or the agent is \"AG-7\".",
         {"any": [AMT("gte", 90000), L("event.biller_category", "eq", "GAS"), L("event.agent_id", "eq", "AG-7")]}),
    Case("If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer to a payee they have never paid before, and on top of both of those either the amount is 50000 Taka or more or the account has already sent 1 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one, then decline it as an account takeover, freeze the account, and don't check any further rules.",
         {"all": [SIM60, NEW, {"any": [AMT("gte", 50000), L("f.out_count_10m", "gte", 1)]}]},
         ("DECLINE", "ACCOUNT_TAKEOVER", True, True), note="Night 0 rule, 3 levels"),
    Case("If all of an empty list of conditions are met, which is always true" + HOLD_TAIL, {"all": []}, note="empty all = true"),
    Case("If any of an empty list of conditions is met, which is never true" + HOLD_TAIL, {"any": []}, note="empty any = false"),
    Case("If both the payee is new and either the amount is 50000 Taka or more or the memo contains any of these, ignoring case: \"lottery\"" + HOLD_TAIL,
         {"all": [NEW, {"any": [AMT("gte", 50000), L("event.memo", "contains_any", ["lottery"])]}]}),
    Case("If either both the amount is 50000 Taka or more and the payee is new, or the payee has been confirmed as a fraudster by the bank's analysts" + HOLD_TAIL,
         {"any": [{"all": [AMT("gte", 50000), NEW]}, L("counterparty.confirmed_fraud", "eq", True)]}),
]

NEGATION_PHRASES = [
    Case("If it is not the case that both the customer's home city or district is \"Dhaka\" and the amount is less than 1000, approve it with no fraud reason and keep checking the rest.",
         {"not": {"all": [HOME, AMT("lt", 1000)]}}, ("APPROVE", "NONE", False, False), "negation"),
    Case("If it is not the case that the payee is new" + HOLD_TAIL, {"not": NEW}, category="negation"),
    Case("If the device used is not equal to \"D-1\"" + HOLD_TAIL, L("event.device_id", "neq", "D-1"), category="negation"),
    Case("If the merchant's country is something other than \"BD\"" + HOLD_TAIL, L("event.merchant.country", "neq", "BD"), category="negation"),
    Case("If the rail is none of these: NPSB, INTERNAL" + HOLD_TAIL, L("event.rail", "not_in", ["NPSB", "INTERNAL"]), category="negation"),
    Case("If it is not the case that any one of these is true: the payee is new, or the amount is 50000 or more" + HOLD_TAIL,
         {"not": {"any": [NEW, AMT("gte", 50000)]}}, category="negation", note="none of the following = not(any)"),
]

BANGLA_PHRASES = [
    Case("If the memo contains any of these, ignoring case: \"lottery\", \"prize\", \"বিকাশ\", and the customer is aged 60 or more, hold it for the analysts as a social engineering scam, and keep checking the rest.",
         {"all": [L("event.memo", "contains_any", ["lottery", "prize", "বিকাশ"]), L("event.customer.age_band", "eq", "60+")]},
         ("HOLD", "SOCIAL_ENGINEERING_SCAM", False, False), "bangla"),
    Case("If the memo contains any of these, ignoring case: \"টাকা পাঠাও\", \"Bhai URGENT\"" + HOLD_TAIL,
         L("event.memo", "contains_any", ["টাকা পাঠাও", "Bhai URGENT"]), category="bangla", note="case and spacing kept exactly"),
    Case("If the payee's name is \"রহিম ট্রেডার্স\"" + HOLD_TAIL, L("event.counterparty.name", "eq", "রহিম ট্রেডার্স"), category="bangla"),
    Case("If the customer's home city or district is \"চট্টগ্রাম\"" + HOLD_TAIL, L("event.customer.home_geo", "eq", "চট্টগ্রাম"), category="bangla"),
]

VALUE_PHRASES = [
    Case("If the amount is equal to the string \"7000\", decline it as mule activity and keep checking the rest.",
         L("event.amount", "eq", "7000"), ("DECLINE", "MULE_ACTIVITY", False, False), "types", must_not=L("event.amount", "eq", 7000)),
    Case("If whether the payee is new equals the number 1, decline it as mule activity and keep checking the rest.",
         L("counterparty.is_new", "eq", 1), ("DECLINE", "MULE_ACTIVITY", False, False), "types", must_not=L("counterparty.is_new", "eq", True)),
    Case("If the amount is one of an empty list of values, which is never true, decline it as mule activity and keep checking the rest.",
         L("event.amount", "in", []), ("DECLINE", "MULE_ACTIVITY", False, False), "types"),
    Case("If the memo contains any of these, ignoring case: \"\"" + HOLD_TAIL, L("event.memo", "contains_any", [""]), category="types",
         note="empty-string element matches any present memo"),
    Case("If the hour in Dhaka is more than -5" + HOLD_TAIL, L("txn.hour", "gt", -5), category="types", note="negative number"),
    Case("If the available balance is less than 0" + HOLD_TAIL, L("account.balance", "lt", 0), category="types", note="zero"),
    Case("If the amount is 99999999999 or more" + HOLD_TAIL, AMT("gte", 99999999999), category="types", note="beyond 32 bits"),
    Case("If the payee's name contains any of these, ignoring case: \"A&B (Pvt.) Ltd.\"" + HOLD_TAIL,
         L("event.counterparty.name", "contains_any", ["A&B (Pvt.) Ltd."]), category="types", note="special characters inside quotes"),
]


# =============================================================================
# Near-miss pairs (FALSE_POSITIVE_PHRASES / NEAR_MISS_PAIRS) - highest priority
# =============================================================================
@dataclass(frozen=True)
class NearMiss:
    distinction: str
    a: Case
    b: Case


def _h(cond_text, when, must_not=None, note="", expect="exact"):
    return Case("If " + cond_text + HOLD_TAIL, when, category="near_miss", must_not=must_not, note=note, expect=expect)


_OS30 = f"the total amount of {OUT4} from this account in the 30 minutes before this one"
NEAR_MISS_PAIRS = [
    NearMiss("Inclusion vs exclusion of the current event",
             _h(_OS30 + ", including this one, is 40000 or more", L("f.out_sum_30m_inc", "gte", 40000), L("f.out_sum_30m", "gte", 40000)),
             _h(_OS30 + ", not counting this one, is 40000 or more", L("f.out_sum_30m", "gte", 40000), L("f.out_sum_30m_inc", "gte", 40000))),
    NearMiss("Inclusion vs exclusion (payee senders, 60 minutes)",
             _h("the number of different accounts that sent transfers to this payee in the 60 minutes before this one, including this one, is 3 or more",
                L("f.senders_to_cp_60m", "gte", 3), L("f.payers_60m", "gte", 3)),
             _h("the number of different accounts that sent transfers to this payee in the 60 minutes before this one, not counting this one, is 3 or more",
                L("f.payers_60m", "gte", 3), L("f.senders_to_cp_60m", "gte", 3))),
    NearMiss("gte vs gt (minutes)",
             _h("the customer's SIM was swapped 30 minutes ago or more", L("f.mins_since_sim_swap", "gte", 30), L("f.mins_since_sim_swap", "gt", 30)),
             _h("the customer's SIM was swapped more than 30 minutes ago", L("f.mins_since_sim_swap", "gt", 30), L("f.mins_since_sim_swap", "gte", 30))),
    NearMiss("gte vs gt (count)",
             _h("the number of card payments on this card in the 15 minutes before this one is at least 5", L("f.card_txn_15m", "gte", 5), L("f.card_txn_15m", "gt", 5)),
             _h("the number of card payments on this card in the 15 minutes before this one is more than 5", L("f.card_txn_15m", "gt", 5), L("f.card_txn_15m", "gte", 5))),
    NearMiss("lte vs lt",
             _h("the available balance is no more than 5000 Taka", L("account.balance", "lte", 5000), L("account.balance", "lt", 5000)),
             _h("the available balance is less than 5000 Taka", L("account.balance", "lt", 5000), L("account.balance", "lte", 5000))),
    NearMiss("Same card vs same account (no account-keyed card count exists)",
             _h("the number of card payments on this card in the 10 minutes before this one is 3 or more", L("f.card_count_10m", "gte", 3)),
             _h("the number of card payments from this account in the 10 minutes before this one is 3 or more", L(UNDEF, "gte", 3),
                L("f.card_count_10m", "gte", 3), note="undefined -> missing, must not borrow the card feature")),
    NearMiss("Accounts that sent to this payee vs payees this account sent to (direction)",
             _h("the number of different accounts that sent transfers to this payee in the 30 minutes before this one, including this one, is 3 or more",
                L("f.cp_senders_30m", "gte", 3)),
             _h("the number of different payees this account sent transfers to in the 30 minutes before this one, including this one, is 3 or more",
                L(UNDEF, "gte", 3), L("f.cp_senders_30m", "gte", 3), note="no such feature")),
    NearMiss("Failed logins vs all logins",
             _h("the number of failed logins of the customer in the 45 minutes before this event is 2 or more", L("f.failed_logins_45m", "gte", 2)),
             _h("the number of logins of the customer in the 45 minutes before this event is 2 or more", L(UNDEF, "gte", 2),
                L("f.failed_logins_45m", "gte", 2), note="all logins are not a feature")),
    NearMiss("Failed logins: same device vs same customer",
             _h("the number of failed logins on the same device in the 30 minutes before this event is 3 or more", L("f.dev_fail_30m", "gte", 3), L("f.failed_logins_30m", "gte", 3)),
             _h("the number of failed logins of the customer in the 30 minutes before this event is 3 or more", L("f.failed_logins_30m", "gte", 3), L("f.dev_fail_30m", "gte", 3))),
    NearMiss("Undefined window vs defined window",
             _h("the customer has failed to log in 2 or more times in the 45 minutes before this event", L("f.failed_logins_45m", "gte", 2)),
             _h("the customer has failed to log in 2 or more times in the 15 minutes before this event", L(UNDEF, "gte", 2),
                L("f.failed_logins_20m", "gte", 2), note="no 15-minute failed-login feature")),
    NearMiss("Any of these (OR) vs all of these (AND)",
             Case("If any one of these is true: the amount is 50000 or more, or the payee is new" + HOLD_TAIL, {"any": [AMT("gte", 50000), NEW]},
                  category="near_miss", must_not={"all": [AMT("gte", 50000), NEW]}),
             Case("If all of these hold: the amount is 50000 or more; and the payee is new" + HOLD_TAIL, {"all": [AMT("gte", 50000), NEW]},
                  category="near_miss", must_not={"any": [AMT("gte", 50000), NEW]})),
    NearMiss("Negation scope: not (A and B) vs (not A) and B",
             Case("If it is not the case that both the payee is new and the amount is 50000 or more" + HOLD_TAIL,
                  {"not": {"all": [NEW, AMT("gte", 50000)]}}, category="near_miss", must_not={"all": [{"not": NEW}, AMT("gte", 50000)]}),
             Case("If both it is not the case that the payee is new, and the amount is 50000 or more" + HOLD_TAIL,
                  {"all": [{"not": NEW}, AMT("gte", 50000)]}, category="near_miss", must_not={"not": {"all": [NEW, AMT("gte", 50000)]}})),
    NearMiss("Grouping: (A or B) and C spoken explicitly",
             Case("If both either the amount is 50000 or more or the payee is new, and the customer's SIM was swapped 60 minutes ago or less" + HOLD_TAIL,
                  {"all": [{"any": [AMT("gte", 50000), NEW]}, SIM60]}, category="near_miss", must_not={"any": [AMT("gte", 50000), {"all": [NEW, SIM60]}]}),
             Case("If either the amount is 50000 or more, or both the payee is new and the customer's SIM was swapped 60 minutes ago or less" + HOLD_TAIL,
                  {"any": [AMT("gte", 50000), {"all": [NEW, SIM60]}]}, category="near_miss", must_not={"all": [{"any": [AMT("gte", 50000), NEW]}, SIM60]})),
    NearMiss("Within (recent) vs after (long ago)",
             _h("the customer's SIM was swapped 30 minutes ago or less", L("f.mins_since_sim_swap", "lte", 30), L("f.mins_since_sim_swap", "gt", 30)),
             _h("the customer's SIM was swapped more than 30 minutes ago", L("f.mins_since_sim_swap", "gt", 30), L("f.mins_since_sim_swap", "lte", 30))),
    NearMiss("Outgoing vs incoming payments",
             _h(f"the total amount of {OUT4} from this account in the 60 minutes before this one is 20000 or more", L("f.out_sum_60m", "gte", 20000)),
             _h("the total amount of salary credits or remittances into this account in the 60 minutes before this one is 20000 or more",
                L(UNDEF, "gte", 20000), L("f.out_sum_60m", "gte", 20000), note="money in is not a feature")),
    NearMiss("Defined window vs a window the table does not have (24 hours)",
             _h(f"the number of {OUT4} from this account in the 10 minutes before this one is 2 or more", L("f.out_count_10m", "gte", 2)),
             _h(f"the number of {OUT4} from this account in the 1440 minutes before this one is 2 or more", L(UNDEF, "gte", 2),
                L("f.out_count_10m", "gte", 2), note="no 1440-minute window")),
    NearMiss("SIM swap happened vs no SIM swap tonight",
             _h("the customer's SIM was swapped 60 minutes ago or less", SIM60),
             _h("it is not the case that the customer's SIM was swapped 60 minutes ago or less", {"not": SIM60}, SIM60)),
    NearMiss("Window 30 vs 60 minutes (same subject)",
             _h(f"the total amount of {OUT4} from this account in the 30 minutes before this one is 40000 or more", L("f.out_sum_30m", "gte", 40000), L("f.out_sum_60m", "gte", 40000)),
             _h(f"the total amount of {OUT4} from this account in the 60 minutes before this one is 40000 or more", L("f.out_sum_60m", "gte", 40000), L("f.out_sum_30m", "gte", 40000))),
    NearMiss("Largest card payment: 120 minutes including vs 30 minutes excluding",
             _h("the largest amount among the card payments of this card in the 120 minutes before this one, including this one, is 20000 Taka or more", L("f.card_max_120m", "gte", 20000)),
             _h("the largest amount among the card payments of this card in the 30 minutes before this one is 20000 Taka or more", L("f.card_max_30m", "gte", 20000), L("f.card_max_120m", "gte", 20000))),
    NearMiss("Latest memo: transfers only vs transfers or MFS cash-outs",
             _h("the memo of this account's latest earlier transfer is \"loan\"", L("f.last_memo", "eq", "loan"), L("f.last_out_memo", "eq", "loan")),
             _h("the memo of this account's latest earlier transfer or MFS cash-out is \"loan\"", L("f.last_out_memo", "eq", "loan"), L("f.last_memo", "eq", "loan"))),
    NearMiss("Successful login vs failed login (minutes since)",
             _h("the customer's last successful login was 5 minutes ago or less", L("f.mins_since_login", "lte", 5), L("f.mins_since_fail", "lte", 5)),
             _h("the customer's latest failed login was 5 minutes ago or less", L("f.mins_since_fail", "lte", 5), L("f.mins_since_login", "lte", 5))),
    NearMiss("Payee new vs payee paid before",
             _h("the customer has never paid this payee before", L("counterparty.is_new", "eq", True), L("counterparty.is_new", "eq", False)),
             _h("the customer has already paid this payee before", L("counterparty.is_new", "eq", False), L("counterparty.is_new", "eq", True))),
    NearMiss("Percent of monthly average vs plain amount",
             _h("the amount is 300 percent or more of the customer's average monthly outgoing amount", L("txn.amount_pct_of_monthly_avg", "gte", 300), AMT("gte", 300)),
             _h("the amount is 300 Taka or more", AMT("gte", 300), L("txn.amount_pct_of_monthly_avg", "gte", 300))),
    NearMiss("Available balance vs payment amount",
             _h("the available balance is less than 5000 Taka", L("account.balance", "lt", 5000), AMT("lt", 5000)),
             _h("the amount is less than 5000 Taka", AMT("lt", 5000), L("account.balance", "lt", 5000))),
    NearMiss("Account age vs inactivity",
             _h("the account was opened 30 days ago or less", L("event.customer.account_age_days", "lte", 30), L("event.customer.last_active_days", "lte", 30)),
             _h("the customer was last active 30 days or more before tonight", L("event.customer.last_active_days", "gte", 30), L("event.customer.account_age_days", "gte", 30))),
    NearMiss("Age band 60+ vs elderly segment",
             _h("the customer is aged 60 or more", L("event.customer.age_band", "eq", "60+"), L("event.customer.segment", "eq", "ELDERLY")),
             _h("the customer's segment is \"ELDERLY\"", L("event.customer.segment", "eq", "ELDERLY"), L("event.customer.age_band", "eq", "60+"))),
    NearMiss("Home geo flag vs home city value",
             _h("the event was made outside the customer's home city or district", L("txn.geo_is_home", "eq", False), L("event.customer.home_geo", "neq", "Dhaka")),
             _h("the customer's home city or district is \"Dhaka\"", HOME, L("txn.geo_is_home", "eq", True))),
    NearMiss("Online vs point of sale",
             _h("the card payment was made online", L("event.entry_mode", "eq", "ONLINE"), L("event.entry_mode", "eq", "POS")),
             _h("the card was used at a point of sale", L("event.entry_mode", "eq", "POS"), L("event.entry_mode", "eq", "ONLINE"))),
    NearMiss("Explicit string vs number",
             _h("the amount is equal to the string \"7000\"", L("event.amount", "eq", "7000"), AMT("eq", 7000)),
             _h("the amount is one of 7000, 8000", AMT("in", [7000, 8000]), L("event.amount", "in", ["7000", "8000"]))),
    NearMiss("MFS cash-outs: same customer 60 minutes vs this account 10 minutes",
             _h("the number of MFS cash-outs by the same customer in the 60 minutes before this one is 3 or more", L("f.cash_count_60m", "gte", 3), L("f.cashouts_10m", "gte", 3)),
             _h("the number of MFS cash-outs from this account in the 10 minutes before this one is 3 or more", L("f.cashouts_10m", "gte", 3), L("f.cash_count_60m", "gte", 3))),
]
FALSE_POSITIVE_PHRASES = [c for p in NEAR_MISS_PAIRS for c in (p.a, p.b) if c.must_not is not None]


# =============================================================================
# Ambiguous / out-of-convention wording (AMBIGUOUS_PHRASES, INFORMAL_PHRASES)
# Expected: rejected, flagged not-confident, or compiled to the undefined (missing) fact.
# Never a confident guess at a real keyword.
# =============================================================================
def _amb(text, note, must_not=None):
    return Case(text, None, category="ambiguous", note=note, must_not=must_not, expect="reject_or_uncertain")


AMBIGUOUS_PHRASES = [
    _amb("If the customer is sending too much money" + HOLD_TAIL, "no threshold"),
    _amb("If this account keeps sending money to different people" + HOLD_TAIL, "no window, no count"),
    _amb("If someone changed the SIM recently" + HOLD_TAIL, "'recently' is vague", L("f.mins_since_sim_swap", "lte", 60)),
    _amb("If the amount is large" + HOLD_TAIL, "vague amount"),
    _amb("If the account has been inactive for a while" + HOLD_TAIL, "no number of days"),
    _amb("Hold it for the analysts as mule activity unless the payee is known, and keep checking the rest.", "'unless' is never used (§1.7)"),
    _amb("If the amount is 50000 or more or the payee is new and the SIM was swapped 60 minutes ago or less" + HOLD_TAIL,
         "bare 'A or B and C' is never used (§1.7); grouping unknown"),
    _amb("Block it if the same recipient gets repeated payments.", "'block' is not an outcome word; no number"),
    _amb("If the customer's SIM was swapped 60 minutes ago or less, reject the payment.", "'reject' is not an outcome word"),
    _amb("If the amount is above 50000" + HOLD_TAIL, "'above' is not a §1.7 boundary word", AMT("gt", 50000)),
    _amb("If the amount is between 1000 and 5000" + HOLD_TAIL, "'between' is not a §1.7 form; bounds' inclusion unknown"),
    _amb("If the number of transfers from this account in the last 24 hours is 3 or more" + HOLD_TAIL, "24-hour window is not a feature"),
    _amb("If the number of payments to the beneficiary in the 30 minutes before this one is 3 or more" + HOLD_TAIL,
         "'payments' without the four kinds, and 'beneficiary' as payee: no single keyword fits", L("f.cp_senders_30m", "gte", 3)),
    _amb("If the customer's risk score is 80 or more" + HOLD_TAIL, "undefined thing: must read as missing", L("txn.hour", "gte", 80)),
]
INFORMAL_PHRASES = [p for ps in KEYWORD_PHRASES.values() for p in ps if p.category == "informal"]


# =============================================================================
# Case generation
# =============================================================================
@dataclass
class GenCase:
    id: str
    keyword: str | None
    category: str
    text: str
    when: object
    outcome: tuple
    expect: str = "exact"
    must_not: object = None
    note: str = ""
    pair: str = ""


def _render(p: Phrase, k: int):
    """Return (condition text, expected leaf) for comparator index k."""
    if p.shape == "fixed":
        return p.text, L(p.fact, p.op, p.value)
    tpl, op = COMPARISON_PHRASES[p.shape][k % len(COMPARISON_PHRASES[p.shape])]
    return p.text.replace("{v}", tpl.format(n=p.n)), L(p.fact, op, p.n)


def generate_cases() -> list[GenCase]:
    out: list[GenCase] = []
    fi = 0
    for kw, phrases in KEYWORD_PHRASES.items():
        for pi, p in enumerate(phrases):
            ks = [0] if p.shape == "fixed" else [pi * 2, pi * 2 + 2, pi * 2 + 5]
            for k in ks:
                cond, leaf = _render(p, k)
                fr = ACTION_PHRASES[fi % len(ACTION_PHRASES)]
                fi += 1
                out.append(GenCase(f"KW-{kw}-{pi}-{k}", kw, p.category, fr.text.replace("{c}", cond), leaf,
                                   (fr.decision, fr.reason, fr.freeze, fr.stop), note=p.note))
    # every outcome frame on one fixed condition
    for i, fr in enumerate(ACTION_PHRASES):
        out.append(GenCase(f"ACT-{i}", None, "action", fr.text.replace("{c}", "the amount is 50000 Taka or more"),
                           AMT("gte", 50000), (fr.decision, fr.reason, fr.freeze, fr.stop)))
    for i, w in enumerate(FORBIDDEN_OUTCOME_WORDS):
        out.append(GenCase(f"ACT-X{i}", None, "ambiguous", f"If the amount is 50000 Taka or more, {w}.", None, None,
                           expect="reject_or_uncertain", note="outcome word the desk never uses"))
    # temporal wording on f.out_count_10m / f.out_sum_30m(_inc)
    for i, (tw, inc) in enumerate(TEMPORAL_PHRASES):
        fact = "f.out_count_10m"
        cond = f"the number of {OUT4} from this account {tw.format(w=10)} is 2 or more"
        if inc is True:
            cond = f"the total amount of {OUT4} from this account {tw.format(w=30)} is 40000 or more"
            out.append(GenCase(f"TMP-{i}", "f.out_sum_30m_inc", "temporal", "If " + cond + HOLD_TAIL,
                               L("f.out_sum_30m_inc", "gte", 40000), ("HOLD", "MULE_ACTIVITY", False, False)))
            continue
        out.append(GenCase(f"TMP-{i}", fact, "temporal", "If " + cond + HOLD_TAIL, L(fact, "gte", 2),
                           ("HOLD", "MULE_ACTIVITY", False, False)))
    groups = [("LOG", LOGICAL_PHRASES), ("NEG", NEGATION_PHRASES), ("BN", BANGLA_PHRASES), ("VAL", VALUE_PHRASES),
              ("AMB", AMBIGUOUS_PHRASES)]
    for prefix, cases in groups:
        for i, c in enumerate(cases):
            out.append(GenCase(f"{prefix}-{i}", _fact_of(c.when), c.category, c.text, c.when, c.outcome, c.expect,
                               c.must_not, c.note))
    for i, pr in enumerate(NEAR_MISS_PAIRS):
        for side, c in (("a", pr.a), ("b", pr.b)):
            out.append(GenCase(f"NM-{i}{side}", _fact_of(c.when), "near_miss", c.text, c.when, c.outcome, c.expect,
                               c.must_not, c.note, pair=pr.distinction))
    return out


def _fact_of(when):
    if isinstance(when, dict) and "fact" in when:
        return when["fact"]
    return None
