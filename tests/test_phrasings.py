"""Regression: phrasings derived from the keyword table's own wording (verified by hand)."""
import pytest

from app.rulecompiler import parse_rule_text

OUTCOME = ", hold it for the analysts as mule activity, and keep checking the rest."
CASES = [
    ("the number of different agents among the earlier MFS cash-outs of this account in the 90 minutes before this event, the current one included, is 3 or more",
     {'fact': 'f.agents_90m', 'op': 'gte', 'value': 3}),
    ("the sum of the amounts of the earlier transfers or logins of the same customer in the 60 minutes before this event is 50000 or more",
     {'fact': 'f.cust_amt_60m', 'op': 'gte', 'value': 50000}),
    ("the method of the customer's latest earlier password reset is \"SMS_OTP\"",
     {'fact': 'f.last_reset_method', 'op': 'eq', 'value': 'SMS_OTP'}),
    ("the new device of the customer's most recent device change is \"D-77\"",
     {'fact': 'f.new_device', 'op': 'eq', 'value': 'D-77'}),
    ("the minutes since the customer's latest successful login are 3 or less",
     {'fact': 'f.mins_since_login', 'op': 'lte', 'value': 3}),
    ("the amount is more than 200 percent of the customer's average monthly outgoing amount",
     {'fact': 'txn.amount_pct_of_monthly_avg', 'op': 'gt', 'value': 200}),
    ("the hour on the Dhaka clock when it happened is 1 or more",
     {'fact': 'txn.hour', 'op': 'gte', 'value': 1}),
    ("it was made in the customer's home city or district",
     {'fact': 'txn.geo_is_home', 'op': 'eq', 'value': True}),
    ("the customer's usual city or district is \"Khulna\"",
     {'fact': 'event.customer.home_geo', 'op': 'eq', 'value': 'Khulna'}),
    ("the place where it was made is \"Dhaka\"",
     {'fact': 'event.geo', 'op': 'eq', 'value': 'Dhaka'}),
    ("the payee's bank is one of these: \"City Bank\", \"BRAC Bank\"",
     {'fact': 'event.counterparty.bank', 'op': 'in', 'value': ['City Bank', 'BRAC Bank']}),
    ("the payee's name contains any of these, ignoring case: \"traders\"",
     {'fact': 'event.counterparty.name', 'op': 'contains_any', 'value': ['traders']}),
    ("the cash-out agent is \"AG-1\"",
     {'fact': 'event.agent_id', 'op': 'eq', 'value': 'AG-1'}),
    ("the merchant sells \"ELECTRONICS\"",
     {'fact': 'event.merchant.category', 'op': 'eq', 'value': 'ELECTRONICS'}),
    ("the bill is for \"ELECTRICITY\"",
     {'fact': 'event.biller_category', 'op': 'eq', 'value': 'ELECTRICITY'}),
    ("the customer's account was opened 90 days ago or less",
     {'fact': 'event.customer.account_age_days', 'op': 'lte', 'value': 90}),
    ("the customer was last active 200 days ago or more",
     {'fact': 'event.customer.last_active_days', 'op': 'gte', 'value': 200}),
    ("the customer's average monthly outgoing amount is the number 0",
     {'fact': 'event.customer.avg_monthly_out', 'op': 'eq', 'value': 0}),
    ("it is a card payment",
     {'fact': 'event.type', 'op': 'eq', 'value': 'CARD_TXN'}),
    ("the rail is not equal to INTERNAL",
     {'fact': 'event.rail', 'op': 'neq', 'value': 'INTERNAL'}),
    ("the date this customer first paid this payee is missing or null",
     {'fact': 'event.counterparty.first_seen', 'op': 'is_missing', 'value': None}),
    ("the number of days since the customer first paid this payee is 30 or more",
     {'fact': 'counterparty.first_seen_days', 'op': 'gte', 'value': 30}),
    ("the customer added this payee as a beneficiary 10 minutes ago or less",
     {'fact': 'counterparty.mins_since_beneficiary_add', 'op': 'lte', 'value': 10}),
    ("the largest card payment on this card in the 30 minutes before this one is 500 or less",
     {'fact': 'f.card_max_30m', 'op': 'lte', 'value': 500}),
    ("this card has been used for 3 or more card payments in the 30 minutes before this one",
     {'fact': 'f.card_30m', 'op': 'gte', 'value': 3}),
    ("the customer has made 2 or more MFS cash-outs in the 60 minutes before this one",
     {'fact': 'f.cash_count_60m', 'op': 'gte', 'value': 2}),
    ("this payee has received transfers from 3 or more different accounts in the 15 minutes before this one, including this one",
     {'fact': 'f.senders_15m', 'op': 'gte', 'value': 3}),
    ("2 or more different customers have logged in or sent transfers from this device in the 60 minutes before this one",
     {'fact': 'f.dev_people_60m', 'op': 'gte', 'value': 2}),
    ("the customer has logged in from 3 or more different devices in the 60 minutes before this one",
     {'fact': 'f.devices_60m', 'op': 'gte', 'value': 3}),
    ("the device has had 2 or more failed logins in the 30 minutes before this one",
     {'fact': 'f.dev_fail_30m', 'op': 'gte', 'value': 2}),
    ("this device has been used for 2 or more transfers or MFS cash-outs of at least 10000 Taka in the 60 minutes before this one",
     {'fact': 'f.dev_big_60m', 'op': 'gte', 'value': 2}),
    ("the account's total outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 90 minutes before this one add up to 50000 or more",
     {'fact': 'f.out_sum_90m', 'op': 'gte', 'value': 50000}),
    ("the minutes since the account's latest outgoing payment (a transfer, MFS cash-out, card payment or bill payment) are 2 or less",
     {'fact': 'f.mins_since_out', 'op': 'lte', 'value': 2}),
    ("the memo of the account's latest earlier transfer is missing or null",
     {'fact': 'f.last_memo', 'op': 'is_missing', 'value': None}),
    ("what the customer could still spend from the account is less than 1000",
     {'fact': 'account.balance', 'op': 'lt', 'value': 1000}),
    ("the customer failed to log in 3 or more times in the 20 minutes before this event",
     {'fact': 'f.failed_logins_20m', 'op': 'gte', 'value': 3}),
    ("the customer's latest failed login was 5 minutes ago or less",
     {'fact': 'f.mins_since_fail', 'op': 'lte', 'value': 5}),
    ("the customer's password was last reset 15 minutes ago or less",
     {'fact': 'f.mins_since_reset', 'op': 'lte', 'value': 15}),
    ("the customer moved the account to a new device 30 minutes ago or less",
     {'fact': 'f.mins_since_device_change', 'op': 'lte', 'value': 30}),
    ("the card payment is at a point of sale",
     {'fact': 'event.entry_mode', 'op': 'eq', 'value': 'POS'}),
    ("the customer is in the elderly segment",
     {'fact': 'event.customer.segment', 'op': 'eq', 'value': 'ELDERLY'}),
    ("the customer's segment is \"EXPAT_FAMILY\"",
     {'fact': 'event.customer.segment', 'op': 'eq', 'value': 'EXPAT_FAMILY'}),
    ("the transfer was sent by BEFTN",
     {'fact': 'event.rail', 'op': 'eq', 'value': 'BEFTN'}),
    ("the account has made 3 or more bill payments in the 20 minutes before this one",
     {'fact': 'f.bills_20m', 'op': 'gte', 'value': 3}),
    ("the account has made 2 or more MFS cash-outs in the 10 minutes before this one",
     {'fact': 'f.cashouts_10m', 'op': 'gte', 'value': 2}),
    ("the largest MFS cash-out from this account in the 45 minutes before this one is 20000 Taka or more",
     {'fact': 'f.cash_max_45m', 'op': 'gte', 'value': 20000}),
    ("the account's outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 25 minutes before this one number 4 or more",
     {'fact': 'f.out_count_25m', 'op': 'gte', 'value': 4}),
    ("the payee has been confirmed by the analysts as a fraudster",
     {'fact': 'counterparty.confirmed_fraud', 'op': 'eq', 'value': True}),
    ("whether the payee has been confirmed as a fraudster is false",
     {'fact': 'counterparty.confirmed_fraud', 'op': 'eq', 'value': False}),
    ("the merchant's country is \"IN\"",
     {'fact': 'event.merchant.country', 'op': 'eq', 'value': 'IN'}),
    ("the merchant is \"M-1\"",
     {'fact': 'event.merchant.id', 'op': 'eq', 'value': 'M-1'}),
    ("the card used is \"K-9\"",
     {'fact': 'event.card_id', 'op': 'eq', 'value': 'K-9'}),
    ("the device used is one of these: \"D-1\", \"D-2\"",
     {'fact': 'event.device_id', 'op': 'in', 'value': ['D-1', 'D-2']}),
    ("the customer's age band is \"36-45\"",
     {'fact': 'event.customer.age_band', 'op': 'eq', 'value': '36-45'}),
    ("the account used is \"A-9\"",
     {'fact': 'event.account_id', 'op': 'eq', 'value': 'A-9'}),
    ("the customer is \"C-9\"",
     {'fact': 'event.customer.id', 'op': 'eq', 'value': 'C-9'}),
    ("the payee's account is \"X-1\"",
     {'fact': 'event.counterparty.account_id', 'op': 'eq', 'value': 'X-1'}),
]


@pytest.mark.parametrize("text,when", CASES, ids=[c[0][:50] for c in CASES])
def test_phrasing(text, when):
    got = parse_rule_text("If " + text + OUTCOME)
    assert got[0] == when
    assert got[1:5] == ("HOLD", "MULE_ACTIVITY", False, False)


# Official-style wordings from Rule Language §1.7 (added 10 Dec)
import json as _json
from app.rulecompiler import parse_rule_text as _p
_OFFICIAL = [
 ('If it is not the case that both the amount is 50000 Taka or more and it is sent by RTGS, then approve it with no fraud reason and keep checking the rest.',
  {"not": {"all": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "event.rail", "op": "eq", "value": "RTGS"}]}}),
 ('Hold it for the analysts as a social engineering scam. This applies when the amount is less than 20000 Taka and the customer is aged 60 or more. Keep checking the rest.',
  {"all": [{"fact": "event.amount", "op": "lt", "value": 20000}, {"fact": "event.customer.age_band", "op": "eq", "value": "60+"}]}),
 ('Approve it with no fraud reason and keep checking the rest if the customer is elderly.',
  {"fact": "event.customer.segment", "op": "eq", "value": "ELDERLY"}),
 ('Hold a transfer to a payee this customer has never paid before when the amount is at least 20000 Taka, as a social engineering scam, and keep checking the rest.',
  None),
]

import pytest as _pt
@_pt.mark.parametrize("text,want", _OFFICIAL)
def test_official_style(text, want):
    w, d, r, f, s, conf = _p(text)
    assert conf
    if want is not None:
        assert w == want
