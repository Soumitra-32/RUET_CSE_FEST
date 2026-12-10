"""Rule texts that read every keyword-table feature and built-in fact once.

None of these conditions is meant to match in the demo scenarios: each one uses
an impossible threshold (999999 / a sentinel string / ``eq 1`` on a boolean).
They exist so a response's projected ``facts`` become a readable fingerprint of
what the engine actually read.

``PROBES`` is the canonical list; ``edge_cases.feature_probe`` uses it with
hand-computed values and ``stress.py`` reuses it with higher thresholds.
"""
from __future__ import annotations

# (fact key, English condition phrase).  The phrase is used as the antecedent
# of a rule; see ``probe_rules`` below.
PROBES: list[tuple[str, str]] = [
    (
        "f.out_count_10m",
        "the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) "
        "from this account in the 10 minutes before this one is 999999 or more",
    ),
    (
        "f.out_count_15m",
        "the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) "
        "from this account in the 15 minutes before this one is 999999 or more",
    ),
    (
        "f.out_count_20m",
        "the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) "
        "from this account in the 20 minutes before this one is 999999 or more",
    ),
    (
        "f.out_count_25m",
        "the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) "
        "from this account in the 25 minutes before this one is 999999 or more",
    ),
    (
        "f.out_count_30m",
        "the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) "
        "from this account in the 30 minutes before this one is 999999 or more",
    ),
    (
        "f.out_cnt_60m",
        "the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) "
        "from this account in the 60 minutes before this one is 999999 or more",
    ),
    (
        "f.out_sum_15m",
        "the total amount of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) "
        "from this account in the 15 minutes before this one is 999999 or more",
    ),
    (
        "f.out_sum_30m",
        "the total amount of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) "
        "from this account in the 30 minutes before this one is 999999 or more",
    ),
    (
        "f.out_sum_30m_inc",
        "the total amount of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) "
        "from this account in the 30 minutes before this one, including this one, is 999999 or more",
    ),
    (
        "f.out_sum_60m",
        "the total amount of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) "
        "from this account in the 60 minutes before this one is 999999 or more",
    ),
    (
        "f.out_sum_90m",
        "the total amount of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) "
        "from this account in the 90 minutes before this one is 999999 or more",
    ),
    (
        "f.out_new_sum_90m",
        "the sum of the amounts of transfers from this account to payees it had never paid before "
        "in the 90 minutes before this one is 999999 or more",
    ),
    (
        "f.tr_max_60m",
        "the largest transfer from this account in the 60 minutes before this one is 999999 or more",
    ),
    (
        "f.cp_senders_30m",
        "the number of different accounts that sent transfers to this payee in the 30 minutes before "
        "this one, including this one, is 999999 or more",
    ),
    (
        "f.payers_60m",
        "the number of different accounts that sent transfers to this payee in the 60 minutes before "
        "this one is 999999 or more",
    ),
    (
        "f.senders_15m",
        "the number of different accounts that sent transfers to this payee in the 15 minutes before "
        "this one, including this one, is 999999 or more",
    ),
    (
        "f.senders_to_cp_60m",
        "the number of different accounts that sent transfers to this payee in the 60 minutes before "
        "this one, including this one, is 999999 or more",
    ),
    (
        "f.failed_25m",
        "the number of failed logins of this customer in the 25 minutes before this event is 999999 or more",
    ),
    (
        "f.failed_logins_20m",
        "the number of failed logins of this customer in the 20 minutes before this event is 999999 or more",
    ),
    (
        "f.failed_logins_30m",
        "the number of failed logins of this customer in the 30 minutes before this event is 999999 or more",
    ),
    (
        "f.failed_logins_45m",
        "the number of failed logins of this customer in the 45 minutes before this event is 999999 or more",
    ),
    (
        "f.failed_logins_60m",
        "the number of failed logins of this customer in the 60 minutes before this event is 999999 or more",
    ),
    (
        "f.mins_since_login",
        "the minutes since the customer's latest successful login are 999999 or more",
    ),
    (
        "f.mins_since_fail",
        "the minutes since the customer's latest failed login are 999999 or more",
    ),
    (
        "f.mins_since_sim_swap",
        "the minutes since the customer's latest SIM swap are 999999 or more",
    ),
    (
        "f.mins_since_out",
        "the minutes since the account's latest outgoing payment (a transfer, MFS cash-out, "
        "card payment or bill payment) are 999999 or more",
    ),
    (
        "f.mins_since_device_change",
        "the minutes since the customer's latest device change are 999999 or more",
    ),
    (
        "f.mins_since_reset",
        "the minutes since the customer's latest password reset are 999999 or more",
    ),
    (
        "f.agents_90m",
        "the number of different agents who paid MFS cash-outs from this account in the 90 minutes "
        "before this one is 999999 or more",
    ),
    (
        "f.card_max_120m",
        "the largest card payment of this card in the 120 minutes before this one is 999999 or more",
    ),
    (
        "f.card_max_30m",
        "the largest card payment of this card in the 30 minutes before this one is 999999 or more",
    ),
    (
        "f.card_count_10m",
        "the number of card payments on this card in the 10 minutes before this one is 999999 or more",
    ),
    (
        "f.card_30m",
        "the number of card payments of this card in the 30 minutes before this one is 999999 or more",
    ),
    (
        "f.card_txn_15m",
        "the number of card payments of this card in the 15 minutes before this one is 999999 or more",
    ),
    (
        "f.card_cnt_5m",
        "the number of card payments of this card in the 5 minutes before this one is 999999 or more",
    ),
    (
        "f.small_card_10m",
        "the number of card payments of 100 Taka or less on this card in the 10 minutes before "
        "this one is 999999 or more",
    ),
    (
        "f.dev_big_60m",
        "the number of transfers or MFS cash-outs of at least 10000 Taka from this device in the "
        "60 minutes before this one is 999999 or more",
    ),
    (
        "f.dev_fail_30m",
        "the number of failed logins from this device in the 30 minutes before this one is 999999 or more",
    ),
    (
        "f.dev_people_60m",
        "the number of different customers who logged in or sent transfers from this device in the "
        "60 minutes before this one is 999999 or more",
    ),
    (
        "f.devices_60m",
        "the number of different devices the customer logged in from in the 60 minutes before "
        "this one is 999999 or more",
    ),
    (
        "f.last_memo",
        'the memo of the latest earlier transfer is "NEVER"',
    ),
    (
        "f.last_out_memo",
        'the memo of the latest earlier transfer or MFS cash-out of this account is "NEVER"',
    ),
    (
        "f.last_reset_method",
        'the method of the customer\'s latest earlier password reset is "NEVER"',
    ),
    (
        "f.new_device",
        'the new device of the customer\'s most recent device change is "D-NEVER"',
    ),
    (
        "f.bills_20m",
        "the number of earlier bill payments of the same account in the 20 minutes before "
        "this event is 999999 or more",
    ),
    (
        "f.cash_max_45m",
        "the largest MFS cash-out of this account in the 45 minutes before this one is 999999 or more",
    ),
    (
        "f.cash_count_60m",
        "the number of MFS cash-outs of the same customer in the 60 minutes before this event "
        "is 999999 or more",
    ),
    (
        "f.cashouts_10m",
        "the number of MFS cash-outs of this account in the 10 minutes before this one is 999999 or more",
    ),
    (
        "f.cust_amt_60m",
        "the sum of the amounts of the earlier transfers or logins of the same customer in the "
        "60 minutes before this event is 999999 or more",
    ),
    (
        "counterparty.is_new",
        "whether the payee is new equals the number 1",
    ),
    (
        "counterparty.first_seen_days",
        "the payee was first seen 0 or fewer days ago",
    ),
    (
        "counterparty.confirmed_fraud",
        "whether the payee has been confirmed as a fraudster is true",
    ),
    (
        "counterparty.mins_since_beneficiary_add",
        "the customer added this payee as a beneficiary 999999 minutes ago or more",
    ),
    (
        "account.balance",
        "the available balance is 999999 or more",
    ),
    (
        "txn.hour",
        "the hour on the Dhaka clock when it happened is 999 or more",
    ),
    (
        "txn.geo_is_home",
        "the event was made outside the customer's home city",
    ),
    (
        "txn.amount_pct_of_monthly_avg",
        "the amount is more than 999999 percent of the customer's average monthly outgoing amount",
    ),
]


def probe_rules(prefix: str = "R-P") -> list[dict]:
    """One never-matching rule per fact, preserving the PROBES order."""
    out = []
    for i, (fact, text) in enumerate(PROBES):
        out.append(
            {
                "id": f"{prefix}{i:02d}",
                "priority": 100 + i,
                "enabled": True,
                "text": f"If {text}, hold it for the analysts as mule activity, and keep checking the rest.",
            }
        )
    return out
