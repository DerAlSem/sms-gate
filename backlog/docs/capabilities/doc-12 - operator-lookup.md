---
id: doc-12
title: operator-lookup
type: specification
created_date: '2026-11-18T09:08:00Z'
---


# operator-lookup Specification

## Purpose

Which operator carries a number, answered to an application before it sends. The cache is
`number_operators`, written by the voxlink lookup (`app/lookup/operator.py`); the door is
`GET /numbers/{phone}/operator`. Added for GM+ (task SG-53): a cashier choosing a channel
for a payment link must be warned, before sending, that a МегаФон number does not receive
text from the gateway (SG-6.1, SG-52). The wire contract for the consumer is
`docs/contracts/operator-lookup.md`.

## Requirements
### Requirement: The operator door answers from the cache and never waits for the resolver

`GET /numbers/{phone}/operator` SHALL answer from the `number_operators` row alone. It
SHALL NOT await voxlink. A number with no usable answer SHALL start the lookup behind the
reply (`_spawn_lookup`), so that the next ask is answered.

[normative · evidence: app/api/router.py `get_number_operator`, tests/test_number_operator_door.py]

#### Scenario: The operator is cached
- **WHEN** an app asks about a number whose row names an operator
- **THEN** the answer is `known: true` with `operator`, `region`, `checked_at`, and no lookup is started

#### Scenario: Nothing is cached yet
- **WHEN** an app asks about a `+7` number with no row, or a row whose operator is empty
- **THEN** the answer is `known: false`, `operator: null`, and a lookup is started behind the reply

### Requirement: Not knowing is one answer, not an error

The door SHALL answer `known: false` (HTTP 200) for a valid number outside `+7`, and SHALL
NOT start a lookup for it. A string that is not a phone number SHALL be refused with 422
`{"error": "invalid_phone"}`. A wrong or inactive token SHALL be refused 401 and a missing
header 403, as on the other doors.

[normative · evidence: tests/test_number_operator_door.py]

#### Scenario: A foreign number
- **WHEN** an app asks about `+14155552671`
- **THEN** 200 with `known: false` and no lookup

### Requirement: `sms_text` is read from the routing rule, never from a name

The answer SHALL carry `sms_text`: whether `route_for(operator)` includes `sms_out`. The
door SHALL NOT name any operator and SHALL NOT change the rule. `sms_text` SHALL be `null`
when the operator is unknown or the stored rule cannot be read.

[normative · evidence: tests/test_number_operator_door.py]

#### Scenario: МегаФон under the shipped rule
- **WHEN** the cached operator is `МегаФон` (any spelling the cache holds)
- **THEN** `sms_text` is `false`

#### Scenario: The rule changes
- **WHEN** the rule is edited so that an operator's ladder lacks `sms_out`
- **THEN** that operator's `sms_text` becomes `false` with no change of code
