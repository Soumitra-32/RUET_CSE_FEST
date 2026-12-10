# Compiler accuracy report

Measured by `python tests/phrase_report.py` against every case of the phrase dictionary ([app/phrase_dictionary.py](app/phrase_dictionary.py)). Every case has an exact expected compiled JSON (or an expected rejection/uncertain result); equality is strict about types (`true` ≠ `1`, `"7000"` ≠ `7000`).

**Before** = the deterministic parser alone (the deployed behaviour without an API key).  
**After** = the production path `compile_text` with the LLM fallback on (`gpt-oss-120b` via the configured OpenAI-compatible endpoint): rules the parser rejects or flags as not confident are re-translated by the model and validated against the keyword table. No compiler code was changed.


## Totals

| Metric | Before (parser) | After (parser + LLM) |
|---|---:|---:|
| Total phrases (cases) | 464 | 464 |
| Passed | 444 | 444 |
| Correct compilations (exact cases) | 424 | 425 |
| Incorrect compilations | 19 | 18 |
| Valid phrases rejected | 0 | 0 |
| **Wrong and marked confident** | 5 | 5 |
| False positives (forbidden or ambiguous reading accepted) | 3 | 4 |
| False negatives (valid phrase rejected or read as undefined) | 17 | 16 |
| Correct but flagged not-confident | 0 | 0 |
| Ambiguous phrases handled safely | 20 / 21 | 19 / 21 |
| Accuracy | **95.7%** | **95.7%** |

Keywords covered: 75 (features, built-in facts and common event fields). Run time 2.9 s.

## Failure breakdown: before (parser)

| Failure type | Cases |
|---|---:|
| incorrectly marked confident | 5 |
| wrong keyword | 18 |
| wrong operator | 0 |
| wrong numerical value | 0 |
| wrong data type | 13 |
| wrong grouping | 1 |
| wrong negation scope | 0 |
| wrong temporal interpretation | 0 |
| wrong outcome | 0 |
| produced the forbidden near-miss reading | 2 |
| incorrectly accepted ambiguous phrase | 1 |
| incorrectly rejected valid phrase | 0 |

## Failure breakdown: after (parser + LLM)

| Failure type | Cases |
|---|---:|
| incorrectly marked confident | 5 |
| wrong keyword | 17 |
| wrong operator | 0 |
| wrong numerical value | 0 |
| wrong data type | 12 |
| wrong grouping | 1 |
| wrong negation scope | 0 |
| wrong temporal interpretation | 0 |
| wrong outcome | 0 |
| produced the forbidden near-miss reading | 2 |
| incorrectly accepted ambiguous phrase | 2 |
| incorrectly rejected valid phrase | 0 |

## Accuracy per category

| Category | Cases | Before | After |
|---|---:|---:|---:|
| canonical | 181 | 100.0% | 100.0% |
| synonym | 141 | 99.3% | 100.0% |
| informal | 10 | 100.0% | 100.0% |
| banking | 11 | 72.7% | 72.7% |
| action | 7 | 100.0% | 100.0% |
| ambiguous | 21 | 95.2% | 90.5% |
| temporal | 6 | 100.0% | 100.0% |
| logic | 9 | 44.4% | 44.4% |
| negation | 6 | 66.7% | 66.7% |
| bangla | 4 | 100.0% | 100.0% |
| types | 8 | 100.0% | 100.0% |
| near_miss | 60 | 86.7% | 86.7% |

## Accuracy per keyword (keyword wording cases)

| Keyword | Cases | Before | After |
|---|---:|---:|---:|
| `f.agents_90m` | 9 | 9/9 | 9/9 |
| `f.bills_20m` | 9 | 9/9 | 9/9 |
| `f.card_30m` | 6 | 6/6 | 6/6 |
| `f.card_cnt_5m` | 6 | 6/6 | 6/6 |
| `f.card_count_10m` | 6 | 6/6 | 6/6 |
| `f.card_txn_15m` | 6 | 6/6 | 6/6 |
| `f.card_max_120m` | 6 | 6/6 | 6/6 |
| `f.card_max_30m` | 6 | 6/6 | 6/6 |
| `f.cash_count_60m` | 6 | 6/6 | 6/6 |
| `f.cash_max_45m` | 6 | 6/6 | 6/6 |
| `f.cashouts_10m` | 6 | 6/6 | 6/6 |
| `f.cp_senders_30m` | 9 | 6/9 | 6/9 |
| `f.cust_amt_60m` | 6 | 6/6 | 6/6 |
| `f.dev_big_60m` | 6 | 6/6 | 6/6 |
| `f.dev_fail_30m` | 6 | 6/6 | 6/6 |
| `f.dev_people_60m` | 6 | 6/6 | 6/6 |
| `f.devices_60m` | 6 | 6/6 | 6/6 |
| `f.failed_25m` | 6 | 6/6 | 6/6 |
| `f.failed_logins_20m` | 3 | 3/3 | 3/3 |
| `f.failed_logins_30m` | 6 | 6/6 | 6/6 |
| `f.failed_logins_45m` | 6 | 6/6 | 6/6 |
| `f.failed_logins_60m` | 3 | 3/3 | 3/3 |
| `f.last_memo` | 2 | 2/2 | 2/2 |
| `f.last_out_memo` | 2 | 2/2 | 2/2 |
| `f.last_reset_method` | 2 | 2/2 | 2/2 |
| `f.new_device` | 2 | 2/2 | 2/2 |
| `f.mins_since_device_change` | 6 | 6/6 | 6/6 |
| `f.mins_since_fail` | 6 | 6/6 | 6/6 |
| `f.mins_since_login` | 6 | 6/6 | 6/6 |
| `f.mins_since_out` | 6 | 6/6 | 6/6 |
| `f.mins_since_reset` | 6 | 6/6 | 6/6 |
| `f.mins_since_sim_swap` | 9 | 9/9 | 9/9 |
| `f.out_cnt_60m` | 6 | 6/6 | 6/6 |
| `f.out_count_10m` | 9 | 9/9 | 9/9 |
| `f.out_count_15m` | 3 | 3/3 | 3/3 |
| `f.out_count_20m` | 3 | 3/3 | 3/3 |
| `f.out_count_25m` | 3 | 3/3 | 3/3 |
| `f.out_count_30m` | 3 | 3/3 | 3/3 |
| `f.out_new_sum_90m` | 6 | 6/6 | 6/6 |
| `f.out_sum_15m` | 3 | 3/3 | 3/3 |
| `f.out_sum_30m` | 6 | 6/6 | 6/6 |
| `f.out_sum_30m_inc` | 6 | 6/6 | 6/6 |
| `f.out_sum_60m` | 6 | 6/6 | 6/6 |
| `f.out_sum_90m` | 3 | 3/3 | 3/3 |
| `f.payers_60m` | 6 | 6/6 | 6/6 |
| `f.senders_15m` | 6 | 6/6 | 6/6 |
| `f.senders_to_cp_60m` | 6 | 6/6 | 6/6 |
| `f.small_card_10m` | 6 | 6/6 | 6/6 |
| `f.tr_max_60m` | 6 | 6/6 | 6/6 |
| `account.balance` | 9 | 9/9 | 9/9 |
| `txn.hour` | 6 | 6/6 | 6/6 |
| `txn.geo_is_home` | 3 | 3/3 | 3/3 |
| `txn.amount_pct_of_monthly_avg` | 2 | 2/2 | 2/2 |
| `counterparty.is_new` | 3 | 2/3 | 3/3 |
| `counterparty.first_seen_days` | 3 | 3/3 | 3/3 |
| `counterparty.confirmed_fraud` | 2 | 2/2 | 2/2 |
| `counterparty.mins_since_beneficiary_add` | 6 | 6/6 | 6/6 |
| `event.amount` | 6 | 6/6 | 6/6 |
| `event.rail` | 3 | 3/3 | 3/3 |
| `event.memo` | 2 | 2/2 | 2/2 |
| `event.customer.segment` | 2 | 2/2 | 2/2 |
| `event.customer.age_band` | 2 | 2/2 | 2/2 |
| `event.customer.account_age_days` | 3 | 3/3 | 3/3 |
| `event.customer.last_active_days` | 3 | 3/3 | 3/3 |
| `event.customer.avg_monthly_out` | 3 | 3/3 | 3/3 |
| `event.customer.home_geo` | 2 | 2/2 | 2/2 |
| `event.geo` | 2 | 2/2 | 2/2 |
| `event.device_id` | 1 | 1/1 | 1/1 |
| `event.merchant.category` | 2 | 2/2 | 2/2 |
| `event.merchant.country` | 1 | 1/1 | 1/1 |
| `event.entry_mode` | 2 | 2/2 | 2/2 |
| `event.biller_category` | 2 | 2/2 | 2/2 |
| `event.agent_id` | 2 | 2/2 | 2/2 |
| `event.counterparty.bank` | 1 | 1/1 | 1/1 |
| `event.counterparty.name` | 1 | 1/1 | 1/1 |

## Every failure: before (parser) (20)

Wrong-and-confident results come first: the parser trusts them, so the LLM never reviews them and they silently drive banking decisions.

### AMB-3 · incorrectly accepted ambiguous phrase

- Wording: If the amount is large, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `null` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"fact": "event.amount", "op": "eq", "value": "LARGE"}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=True
- Note: vague amount

### KW-f.cp_senders_30m-2-4 · incorrectly marked confident, wrong keyword

- Wording: Decline it as an account takeover and freeze the account when the number of different accounts that transferred money to this recipient in the 30 minutes before this one, counting this one, is no more than 3. Don't check any further rules.
- Expected: `{"fact": "f.cp_senders_30m", "op": "lte", "value": 3}` ['DECLINE', 'ACCOUNT_TAKEOVER', True, True]
- Got: `{"fact": "x.undefined", "op": "lte", "value": 3}` ['DECLINE', 'ACCOUNT_TAKEOVER', True, True], confident=True

### KW-f.cp_senders_30m-2-6 · incorrectly marked confident, wrong keyword

- Wording: When the number of different accounts that transferred money to this recipient in the 30 minutes before this one, counting this one, is 3 or more, hold it as a social engineering scam and keep checking the rest.
- Expected: `{"fact": "f.cp_senders_30m", "op": "gte", "value": 3}` ['HOLD', 'SOCIAL_ENGINEERING_SCAM', False, False]
- Got: `{"fact": "x.undefined", "op": "gte", "value": 3}` ['HOLD', 'SOCIAL_ENGINEERING_SCAM', False, False], confident=True

### KW-f.cp_senders_30m-2-9 · incorrectly marked confident, wrong keyword

- Wording: If the number of different accounts that transferred money to this recipient in the 30 minutes before this one, counting this one, is 3 or less, decline it as card testing, and don't check any further rules.
- Expected: `{"fact": "f.cp_senders_30m", "op": "lte", "value": 3}` ['DECLINE', 'CARD_TESTING', False, True]
- Got: `{"fact": "x.undefined", "op": "lte", "value": 3}` ['DECLINE', 'CARD_TESTING', False, True], confident=True

### NM-5b · incorrectly marked confident, wrong keyword, produced the forbidden near-miss reading

- Wording: If the number of card payments from this account in the 10 minutes before this one is 3 or more, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"fact": "x.undefined", "op": "gte", "value": 3}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"fact": "f.card_count_10m", "op": "gte", "value": 3}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=True
- Note: undefined -> missing, must not borrow the card feature

### NM-6b · incorrectly marked confident, wrong keyword, produced the forbidden near-miss reading

- Wording: If the number of different payees this account sent transfers to in the 30 minutes before this one, including this one, is 3 or more, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"fact": "x.undefined", "op": "gte", "value": 3}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"fact": "f.cp_senders_30m", "op": "gte", "value": 3}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=True
- Note: no such feature

### KW-counterparty.is_new-1-0 · wrong keyword, wrong data type

- Wording: If the payee is new, decline it as card testing, and don't check any further rules.
- Expected: `{"fact": "counterparty.is_new", "op": "eq", "value": true}` ['DECLINE', 'CARD_TESTING', False, True]
- Got: `{"fact": "x.undefined", "op": "eq", "value": "NEW"}` ['DECLINE', 'CARD_TESTING', False, True], confident=False

### LOG-0 · wrong keyword, wrong data type

- Wording: If both the amount is 1000 or more and the payee is new, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"all": [{"fact": "event.amount", "op": "gte", "value": 1000}, {"fact": "counterparty.is_new", "op": "eq", "value": true}]}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"all": [{"fact": "event.amount", "op": "gte", "value": 1000}, {"fact": "x.undefined", "op": "eq", "value": "NEW"}]}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False

### LOG-1 · wrong keyword, wrong data type

- Wording: If either the amount is 50000 Taka or more or the payee is new, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "counterparty.is_new", "op": "eq", "value": true}]}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "x.undefined", "op": "eq", "value": "NEW"}]}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False

### LOG-6 · wrong grouping

- Wording: If any of an empty list of conditions is met, which is never true, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"any": []}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"fact": "x.undefined", "op": "in", "value": []}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False
- Note: empty any = false

### LOG-7 · wrong keyword, wrong data type

- Wording: If both the payee is new and either the amount is 50000 Taka or more or the memo contains any of these, ignoring case: "lottery", hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"all": [{"fact": "counterparty.is_new", "op": "eq", "value": true}, {"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "event.memo", "op": "contains_any", "value": ["lottery"]}]}]}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"all": [{"fact": "x.undefined", "op": "eq", "value": "NEW"}, {"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "event.memo", "op": "contains_any", "value": ["lottery"]}]}]}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False

### LOG-8 · wrong keyword, wrong data type

- Wording: If either both the amount is 50000 Taka or more and the payee is new, or the payee has been confirmed as a fraudster by the bank's analysts, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"any": [{"all": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "counterparty.is_new", "op": "eq", "value": true}]}, {"fact": "counterparty.confirmed_fraud", "op": "eq", "value": true}]}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"any": [{"all": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "x.undefined", "op": "eq", "value": "NEW"}]}, {"fact": "counterparty.confirmed_fraud", "op": "eq", "value": true}]}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False

### NEG-1 · wrong keyword, wrong data type

- Wording: If it is not the case that the payee is new, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"not": {"fact": "counterparty.is_new", "op": "eq", "value": true}}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"not": {"fact": "x.undefined", "op": "eq", "value": "NEW"}}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False

### NEG-5 · wrong keyword, wrong data type

- Wording: If it is not the case that any one of these is true: the payee is new, or the amount is 50000 or more, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"not": {"any": [{"fact": "counterparty.is_new", "op": "eq", "value": true}, {"fact": "event.amount", "op": "gte", "value": 50000}]}}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"not": {"any": [{"fact": "x.undefined", "op": "eq", "value": "NEW"}, {"fact": "event.amount", "op": "gte", "value": 50000}]}}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False
- Note: none of the following = not(any)

### NM-10a · wrong keyword, wrong data type

- Wording: If any one of these is true: the amount is 50000 or more, or the payee is new, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "counterparty.is_new", "op": "eq", "value": true}]}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "x.undefined", "op": "eq", "value": "NEW"}]}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False

### NM-10b · wrong keyword, wrong data type

- Wording: If all of these hold: the amount is 50000 or more; and the payee is new, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"all": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "counterparty.is_new", "op": "eq", "value": true}]}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"all": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "x.undefined", "op": "eq", "value": "NEW"}]}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False

### NM-11a · wrong keyword, wrong data type

- Wording: If it is not the case that both the payee is new and the amount is 50000 or more, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"not": {"all": [{"fact": "counterparty.is_new", "op": "eq", "value": true}, {"fact": "event.amount", "op": "gte", "value": 50000}]}}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"not": {"all": [{"fact": "x.undefined", "op": "eq", "value": "NEW"}, {"fact": "event.amount", "op": "gte", "value": 50000}]}}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False

### NM-11b · wrong keyword, wrong data type

- Wording: If both it is not the case that the payee is new, and the amount is 50000 or more, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"all": [{"not": {"fact": "counterparty.is_new", "op": "eq", "value": true}}, {"fact": "event.amount", "op": "gte", "value": 50000}]}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"all": [{"not": {"fact": "x.undefined", "op": "eq", "value": "NEW"}}, {"fact": "event.amount", "op": "gte", "value": 50000}]}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False

### NM-12a · wrong keyword, wrong data type

- Wording: If both either the amount is 50000 or more or the payee is new, and the customer's SIM was swapped 60 minutes ago or less, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"all": [{"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "counterparty.is_new", "op": "eq", "value": true}]}, {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60}]}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"all": [{"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "x.undefined", "op": "eq", "value": "NEW"}]}, {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60}]}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False

### NM-12b · wrong keyword, wrong data type

- Wording: If either the amount is 50000 or more, or both the payee is new and the customer's SIM was swapped 60 minutes ago or less, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"all": [{"fact": "counterparty.is_new", "op": "eq", "value": true}, {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60}]}]}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"all": [{"fact": "x.undefined", "op": "eq", "value": "NEW"}, {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60}]}]}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False


## Every failure: after (parser + LLM) (20)

Wrong-and-confident results come first: the parser trusts them, so the LLM never reviews them and they silently drive banking decisions.

### ACT-X1 · incorrectly accepted ambiguous phrase · source `llm`

- Wording: If the amount is 50000 Taka or more, reject it.
- Expected: `null` 
- Got: `{"fact": "event.amount", "op": "gte", "value": 50000}` ['DECLINE', 'NONE', False, True], confident=True
- Note: outcome word the desk never uses

### AMB-3 · incorrectly accepted ambiguous phrase · source `parser`

- Wording: If the amount is large, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `null` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"fact": "event.amount", "op": "eq", "value": "LARGE"}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=True
- Note: vague amount

### KW-f.cp_senders_30m-2-4 · incorrectly marked confident, wrong keyword · source `parser`

- Wording: Decline it as an account takeover and freeze the account when the number of different accounts that transferred money to this recipient in the 30 minutes before this one, counting this one, is no more than 3. Don't check any further rules.
- Expected: `{"fact": "f.cp_senders_30m", "op": "lte", "value": 3}` ['DECLINE', 'ACCOUNT_TAKEOVER', True, True]
- Got: `{"fact": "x.undefined", "op": "lte", "value": 3}` ['DECLINE', 'ACCOUNT_TAKEOVER', True, True], confident=True

### KW-f.cp_senders_30m-2-6 · incorrectly marked confident, wrong keyword · source `parser`

- Wording: When the number of different accounts that transferred money to this recipient in the 30 minutes before this one, counting this one, is 3 or more, hold it as a social engineering scam and keep checking the rest.
- Expected: `{"fact": "f.cp_senders_30m", "op": "gte", "value": 3}` ['HOLD', 'SOCIAL_ENGINEERING_SCAM', False, False]
- Got: `{"fact": "x.undefined", "op": "gte", "value": 3}` ['HOLD', 'SOCIAL_ENGINEERING_SCAM', False, False], confident=True

### KW-f.cp_senders_30m-2-9 · incorrectly marked confident, wrong keyword · source `parser`

- Wording: If the number of different accounts that transferred money to this recipient in the 30 minutes before this one, counting this one, is 3 or less, decline it as card testing, and don't check any further rules.
- Expected: `{"fact": "f.cp_senders_30m", "op": "lte", "value": 3}` ['DECLINE', 'CARD_TESTING', False, True]
- Got: `{"fact": "x.undefined", "op": "lte", "value": 3}` ['DECLINE', 'CARD_TESTING', False, True], confident=True

### NM-5b · incorrectly marked confident, wrong keyword, produced the forbidden near-miss reading · source `parser`

- Wording: If the number of card payments from this account in the 10 minutes before this one is 3 or more, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"fact": "x.undefined", "op": "gte", "value": 3}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"fact": "f.card_count_10m", "op": "gte", "value": 3}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=True
- Note: undefined -> missing, must not borrow the card feature

### NM-6b · incorrectly marked confident, wrong keyword, produced the forbidden near-miss reading · source `parser`

- Wording: If the number of different payees this account sent transfers to in the 30 minutes before this one, including this one, is 3 or more, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"fact": "x.undefined", "op": "gte", "value": 3}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"fact": "f.cp_senders_30m", "op": "gte", "value": 3}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=True
- Note: no such feature

### LOG-0 · wrong keyword, wrong data type · source `parser`

- Wording: If both the amount is 1000 or more and the payee is new, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"all": [{"fact": "event.amount", "op": "gte", "value": 1000}, {"fact": "counterparty.is_new", "op": "eq", "value": true}]}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"all": [{"fact": "event.amount", "op": "gte", "value": 1000}, {"fact": "x.undefined", "op": "eq", "value": "NEW"}]}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False

### LOG-1 · wrong keyword, wrong data type · source `parser`

- Wording: If either the amount is 50000 Taka or more or the payee is new, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "counterparty.is_new", "op": "eq", "value": true}]}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "x.undefined", "op": "eq", "value": "NEW"}]}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False

### LOG-6 · wrong grouping · source `parser`

- Wording: If any of an empty list of conditions is met, which is never true, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"any": []}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"fact": "x.undefined", "op": "in", "value": []}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False
- Note: empty any = false

### LOG-7 · wrong keyword, wrong data type · source `parser`

- Wording: If both the payee is new and either the amount is 50000 Taka or more or the memo contains any of these, ignoring case: "lottery", hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"all": [{"fact": "counterparty.is_new", "op": "eq", "value": true}, {"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "event.memo", "op": "contains_any", "value": ["lottery"]}]}]}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"all": [{"fact": "x.undefined", "op": "eq", "value": "NEW"}, {"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "event.memo", "op": "contains_any", "value": ["lottery"]}]}]}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False

### LOG-8 · wrong keyword, wrong data type · source `parser`

- Wording: If either both the amount is 50000 Taka or more and the payee is new, or the payee has been confirmed as a fraudster by the bank's analysts, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"any": [{"all": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "counterparty.is_new", "op": "eq", "value": true}]}, {"fact": "counterparty.confirmed_fraud", "op": "eq", "value": true}]}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"any": [{"all": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "x.undefined", "op": "eq", "value": "NEW"}]}, {"fact": "counterparty.confirmed_fraud", "op": "eq", "value": true}]}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False

### NEG-1 · wrong keyword, wrong data type · source `parser`

- Wording: If it is not the case that the payee is new, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"not": {"fact": "counterparty.is_new", "op": "eq", "value": true}}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"not": {"fact": "x.undefined", "op": "eq", "value": "NEW"}}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False

### NEG-5 · wrong keyword, wrong data type · source `parser`

- Wording: If it is not the case that any one of these is true: the payee is new, or the amount is 50000 or more, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"not": {"any": [{"fact": "counterparty.is_new", "op": "eq", "value": true}, {"fact": "event.amount", "op": "gte", "value": 50000}]}}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"not": {"any": [{"fact": "x.undefined", "op": "eq", "value": "NEW"}, {"fact": "event.amount", "op": "gte", "value": 50000}]}}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False
- Note: none of the following = not(any)

### NM-10a · wrong keyword, wrong data type · source `parser`

- Wording: If any one of these is true: the amount is 50000 or more, or the payee is new, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "counterparty.is_new", "op": "eq", "value": true}]}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "x.undefined", "op": "eq", "value": "NEW"}]}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False

### NM-10b · wrong keyword, wrong data type · source `parser`

- Wording: If all of these hold: the amount is 50000 or more; and the payee is new, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"all": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "counterparty.is_new", "op": "eq", "value": true}]}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"all": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "x.undefined", "op": "eq", "value": "NEW"}]}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False

### NM-11a · wrong keyword, wrong data type · source `parser`

- Wording: If it is not the case that both the payee is new and the amount is 50000 or more, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"not": {"all": [{"fact": "counterparty.is_new", "op": "eq", "value": true}, {"fact": "event.amount", "op": "gte", "value": 50000}]}}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"not": {"all": [{"fact": "x.undefined", "op": "eq", "value": "NEW"}, {"fact": "event.amount", "op": "gte", "value": 50000}]}}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False

### NM-11b · wrong keyword, wrong data type · source `parser`

- Wording: If both it is not the case that the payee is new, and the amount is 50000 or more, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"all": [{"not": {"fact": "counterparty.is_new", "op": "eq", "value": true}}, {"fact": "event.amount", "op": "gte", "value": 50000}]}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"all": [{"not": {"fact": "x.undefined", "op": "eq", "value": "NEW"}}, {"fact": "event.amount", "op": "gte", "value": 50000}]}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False

### NM-12a · wrong keyword, wrong data type · source `parser`

- Wording: If both either the amount is 50000 or more or the payee is new, and the customer's SIM was swapped 60 minutes ago or less, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"all": [{"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "counterparty.is_new", "op": "eq", "value": true}]}, {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60}]}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"all": [{"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "x.undefined", "op": "eq", "value": "NEW"}]}, {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60}]}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False

### NM-12b · wrong keyword, wrong data type · source `parser`

- Wording: If either the amount is 50000 or more, or both the payee is new and the customer's SIM was swapped 60 minutes ago or less, hold it for the analysts as mule activity, and keep checking the rest.
- Expected: `{"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"all": [{"fact": "counterparty.is_new", "op": "eq", "value": true}, {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60}]}]}` ['HOLD', 'MULE_ACTIVITY', False, False]
- Got: `{"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"all": [{"fact": "x.undefined", "op": "eq", "value": "NEW"}, {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60}]}]}` ['HOLD', 'MULE_ACTIVITY', False, False], confident=False

