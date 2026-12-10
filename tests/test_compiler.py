"""Rule-text -> compiled rule tests: many phrasings following Rule Language §1.7."""
import pytest

from app.rulecompiler import parse_rule_text

L = lambda f, o, v: {"fact": f, "op": o, "value": v}  # noqa: E731

CASES = [
    # --- Night 0 texts
    ("If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer to a payee they have never paid before, "
     "and on top of both of those either the amount is 50000 Taka or more or the account has already sent 1 or more outgoing "
     "payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one, then decline it "
     "as an account takeover, freeze the account, and don't check any further rules.",
     {"all": [L("f.mins_since_sim_swap", "lte", 60), L("counterparty.is_new", "eq", True),
              {"any": [L("event.amount", "gte", 50000), L("f.out_count_10m", "gte", 1)]}]},
     "DECLINE", "ACCOUNT_TAKEOVER", True, True),
    ("If the customer has failed to log in 2 or more times in the 45 minutes before this event, and their SIM was swapped "
     "60 minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest.",
     {"all": [L("f.failed_logins_45m", "gte", 2), L("f.mins_since_sim_swap", "lte", 60)]},
     "HOLD", "ACCOUNT_TAKEOVER", False, False),
    # --- mule
    ("Hold it for the analysts as mule activity when the number of different accounts that sent transfers to this payee "
     "in the 30 minutes before this one, including this one, is 3 or more. Keep checking the rest.",
     L("f.cp_senders_30m", "gte", 3), "HOLD", "MULE_ACTIVITY", False, False),
    ("If 4 or more different accounts have sent transfers to the same payee account in the 60 minutes before this one, "
     "not counting this one, decline it as mule activity and keep checking the rest.",
     L("f.payers_60m", "gte", 4), "DECLINE", "MULE_ACTIVITY", False, False),
    ("If the number of different accounts that sent transfers to this payee in the 60 minutes before this one, this one "
     "included, is more than 2, decline it as mule activity and freeze the account, and don't check any further rules.",
     L("f.senders_to_cp_60m", "gt", 2), "DECLINE", "MULE_ACTIVITY", True, True),
    ("If the number of different agents who paid MFS cash-outs from this account in the 90 minutes before this one, "
     "including this one, is at least 3, hold it as mule activity, and keep checking the rest.",
     L("f.agents_90m", "gte", 3), "HOLD", "MULE_ACTIVITY", False, False),
    # --- card testing
    ("If the same card was used for 3 or more card payments of 100 Taka or less in the 10 minutes before this one, "
     "decline it as card testing and freeze the account, and don't check any further rules.",
     L("f.small_card_10m", "gte", 3), "DECLINE", "CARD_TESTING", True, True),
    ("Decline it as card testing when both the card was used for at least 5 card payments in the 15 minutes before this one "
     "and the card payment was made online. Keep checking the rest.",
     {"all": [L("f.card_txn_15m", "gte", 5), L("event.entry_mode", "eq", "ONLINE")]},
     "DECLINE", "CARD_TESTING", False, False),
    ("If the number of card payments on this card in the 5 minutes before this one is 2 or more, hold it for the analysts as card testing and keep checking the rest.",
     L("f.card_cnt_5m", "gte", 2), "HOLD", "CARD_TESTING", False, False),
    ("If the largest amount among the card payments of this card in the 120 minutes before this one, including this one, "
     "is 20000 Taka or more, hold it as card testing, and keep checking the rest.",
     L("f.card_max_120m", "gte", 20000), "HOLD", "CARD_TESTING", False, False),
    ("If the merchant's country is none of these: \"BD\", and the card was used at a point of sale, decline it as card testing, and keep checking the rest.",
     {"all": [L("event.merchant.country", "not_in", ["BD"]), L("event.entry_mode", "eq", "POS")]},
     "DECLINE", "CARD_TESTING", False, False),
    # --- social engineering
    ("If the memo contains any of these, ignoring case: \"lottery\", \"prize\", \"বিকাশ\", and the customer is aged 60 or more, "
     "hold it for the analysts as a social engineering scam, and keep checking the rest.",
     {"all": [L("event.memo", "contains_any", ["lottery", "prize", "বিকাশ"]), L("event.customer.age_band", "eq", "60+")]},
     "HOLD", "SOCIAL_ENGINEERING_SCAM", False, False),
    ("For elderly customers, if the amount is 300 percent or more of their monthly average and the transfer is sent by RTGS, "
     "hold it as a social engineering scam and keep checking the rest.",
     None, "HOLD", "SOCIAL_ENGINEERING_SCAM", False, False),
    ("If the customer's segment is one of \"ELDERLY\", \"STUDENT\" and the amount as a percentage of the customer's average "
     "monthly outgoing amount is more than 250, hold it for the analysts as a social engineering scam, and keep checking the rest.",
     {"all": [L("event.customer.segment", "in", ["ELDERLY", "STUDENT"]), L("txn.amount_pct_of_monthly_avg", "gt", 250)]},
     "HOLD", "SOCIAL_ENGINEERING_SCAM", False, False),
    # --- dormant
    ("If the customer was last active 180 days or more before tonight, and the total amount of outgoing payments (transfers, "
     "MFS cash-outs, card payments or bill payments) from this account in the 60 minutes before this one is at least 20000 Taka, "
     "decline it as a dormant reactivation, freeze the account, and don't check any further rules.",
     {"all": [L("event.customer.last_active_days", "gte", 180), L("f.out_sum_60m", "gte", 20000)]},
     "DECLINE", "DORMANT_REACTIVATION", True, True),
    ("If the total amount of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from this account in the "
     "30 minutes before this one, including this one, is 40000 or more, hold it as a dormant reactivation and keep checking the rest.",
     L("f.out_sum_30m_inc", "gte", 40000), "HOLD", "DORMANT_REACTIVATION", False, False),
    # --- not / missing / types
    ("If it is not the case that both the customer's home city or district is \"Dhaka\" and the amount is less than 1000, "
     "approve it with no fraud reason and keep checking the rest.",
     {"not": {"all": [L("event.customer.home_geo", "eq", "Dhaka"), L("event.amount", "lt", 1000)]}},
     "APPROVE", "NONE", False, False),
    ("If the memo is missing or null, approve it with no fraud reason, and don't check any further rules.",
     L("event.memo", "is_missing", None), "APPROVE", "NONE", False, True),
    ("If whether the payee is new equals the number 1, decline it as mule activity and keep checking the rest.",
     L("counterparty.is_new", "eq", 1), "DECLINE", "MULE_ACTIVITY", False, False),
    ("If the amount is equal to the string \"7000\", decline it as mule activity and keep checking the rest.",
     L("event.amount", "eq", "7000"), "DECLINE", "MULE_ACTIVITY", False, False),
    ("If the payee has been confirmed as a fraudster by the bank's analysts, decline it as mule activity, freeze the account, and don't check any further rules.",
     L("counterparty.confirmed_fraud", "eq", True), "DECLINE", "MULE_ACTIVITY", True, True),
    ("If the payee was added as a beneficiary 30 minutes ago or less and the amount is 20000 Taka or more, hold it for the analysts as a social engineering scam and keep checking the rest.",
     {"all": [L("counterparty.mins_since_beneficiary_add", "lte", 30), L("event.amount", "gte", 20000)]},
     "HOLD", "SOCIAL_ENGINEERING_SCAM", False, False),
    ("If the customer first paid this payee 2 days ago or less, hold it as mule activity and keep checking the rest.",
     L("counterparty.first_seen_days", "lte", 2), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the customer's password was reset 30 minutes ago or less and the method of the customer's latest password reset is "
     "\"CALL_CENTER\", decline it as an account takeover, and keep checking the rest.",
     {"all": [L("f.mins_since_reset", "lte", 30), L("f.last_reset_method", "eq", "CALL_CENTER")]},
     "DECLINE", "ACCOUNT_TAKEOVER", False, False),
    ("If the customer changed their device 20 minutes ago or less, and either the hour in Dhaka is 1 or more and 4 or less... "
     "", None, None, None, None, None),
    ("If the customer's latest device change was 20 minutes ago or less, and the device used is not equal to \"D-1\", hold it as an account takeover and keep checking the rest.",
     {"all": [L("f.mins_since_device_change", "lte", 20), L("event.device_id", "neq", "D-1")]},
     "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If the available balance is less than 5000 Taka, hold it for the analysts with no fraud reason, and keep checking the rest.",
     L("account.balance", "lt", 5000), "HOLD", "NONE", False, False),
    ("If the event was made outside the customer's home city, and the hour on a clock in Dhaka is 2 or less, hold it as an account takeover and keep checking the rest.",
     {"all": [L("txn.geo_is_home", "eq", False), L("txn.hour", "lte", 2)]}, "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If whether the payment was made in the customer's home city or district equals false, hold it as an account takeover and keep checking the rest.",
     L("txn.geo_is_home", "eq", False), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If the customer's risk score is 80 or more, decline it as an account takeover and keep checking the rest.",
     L("x.undefined", "gte", 80), "DECLINE", "ACCOUNT_TAKEOVER", False, False),
    ("If the customer has failed to log in 2 or more times in the 15 minutes before this event, decline it as an account takeover and keep checking the rest.",
     L("x.undefined", "gte", 2), "DECLINE", "ACCOUNT_TAKEOVER", False, False),
    ("If the number of failed logins of the customer in the 25 minutes before this event is 3 or more, decline it as an account takeover and keep checking the rest.",
     L("f.failed_25m", "gte", 3), "DECLINE", "ACCOUNT_TAKEOVER", False, False),
    ("If the number of failed logins on the same device in the 30 minutes before this event is 3 or more, decline it as an account takeover and keep checking the rest.",
     L("f.dev_fail_30m", "gte", 3), "DECLINE", "ACCOUNT_TAKEOVER", False, False),
    ("Hold it for the analysts as mule activity, and keep checking the rest, when the number of transfers or MFS cash-outs of at least 10000 Taka from the same device in the 60 minutes before this one is 2 or more.",
     L("f.dev_big_60m", "gte", 2), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the number of different customers who logged in or made transfers on the same device in the 60 minutes before this one is 3 or more, hold it as an account takeover and keep checking the rest.",
     L("f.dev_people_60m", "gte", 3), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If the number of different devices the customer logged in from in the 60 minutes before this one is 3 or more, hold it as an account takeover and keep checking the rest.",
     L("f.devices_60m", "gte", 3), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If the memo of this account's latest earlier transfer contains any of these, ignoring case: \"gift\", decline it as a social engineering scam and keep checking the rest.",
     L("f.last_memo", "contains_any", ["gift"]), "DECLINE", "SOCIAL_ENGINEERING_SCAM", False, False),
    ("If the memo of the latest earlier transfer or MFS cash-out of this account is \"loan\", decline it as a social engineering scam and keep checking the rest.",
     L("f.last_out_memo", "eq", "loan"), "DECLINE", "SOCIAL_ENGINEERING_SCAM", False, False),
    ("If the total amount of transfers from this account to payees it had never paid before, in the 90 minutes before this one, is 50000 or more, hold it as mule activity and keep checking the rest.",
     L("f.out_new_sum_90m", "gte", 50000), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the number of MFS cash-outs by the same customer in the 60 minutes before this one is 3 or more, hold it as mule activity and keep checking the rest.",
     L("f.cash_count_60m", "gte", 3), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the largest MFS cash-out amount from this account in the 45 minutes before this one is 30000 or more, hold it as mule activity and keep checking the rest.",
     L("f.cash_max_45m", "gte", 30000), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the largest transfer from this account in the 60 minutes before this one is less than 1000, hold it as mule activity and keep checking the rest.",
     L("f.tr_max_60m", "lt", 1000), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the number of bill payments from this account in the 20 minutes before this one is 3 or more, hold it as an account takeover and keep checking the rest.",
     L("f.bills_20m", "gte", 3), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If the minutes since this account's latest outgoing payment (a transfer, MFS cash-out, card payment or bill payment) is 1 or less, hold it as an account takeover and keep checking the rest.",
     L("f.mins_since_out", "lte", 1), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If the customer's last successful login was 5 minutes ago or less, hold it as an account takeover and keep checking the rest.",
     L("f.mins_since_login", "lte", 5), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If the customer's latest failed login was 10 minutes ago or less, hold it as an account takeover and keep checking the rest.",
     L("f.mins_since_fail", "lte", 10), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If the total amount of transfers or logins by the same customer in the 60 minutes before this one is more than 100000, hold it as mule activity and keep checking the rest.",
     L("f.cust_amt_60m", "gt", 100000), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the rail is one of these: RTGS, BEFTN, and the account was opened 30 days ago or less, decline it as mule activity and keep checking the rest.",
     {"all": [L("event.rail", "in", ["RTGS", "BEFTN"]), L("event.customer.account_age_days", "lte", 30)]},
     "DECLINE", "MULE_ACTIVITY", False, False),
    ("If all of these hold: the amount is 1000 or more; the merchant's category is \"JEWELLERY\"; and the card was used online, decline it as card testing and keep checking the rest.",
     {"all": [L("event.amount", "gte", 1000), L("event.merchant.category", "eq", "JEWELLERY"), L("event.entry_mode", "eq", "ONLINE")]},
     "DECLINE", "CARD_TESTING", False, False),
    ("Hold it as mule activity and keep checking the rest if any one of these is true: the amount is 90000 or more, the biller category is \"GAS\", or the agent is \"AG-7\".",
     {"any": [L("event.amount", "gte", 90000), L("event.biller_category", "eq", "GAS"), L("event.agent_id", "eq", "AG-7")]},
     "HOLD", "MULE_ACTIVITY", False, False),
    ("If the amount is one of an empty list of values, which is never true, decline it as mule activity and keep checking the rest.",
     L("event.amount", "in", []), "DECLINE", "MULE_ACTIVITY", False, False),
    ("If all of an empty list of conditions are met, which is always true, hold it as mule activity and keep checking the rest.",
     {"all": []}, "HOLD", "MULE_ACTIVITY", False, False),
    ("If the hour in Dhaka is more than -5, decline it as mule activity and keep checking the rest.",
     L("txn.hour", "gt", -5), "DECLINE", "MULE_ACTIVITY", False, False),
]


@pytest.mark.parametrize("case", [c for c in CASES if c[1] is not None and c[2] is not None],
                         ids=lambda c: c[0][:60])
def test_compile(case):
    text, when, d, r, fr, st = case
    got = parse_rule_text(text)
    assert got[0] == when
    assert got[1:5] == (d, r, fr, st)
