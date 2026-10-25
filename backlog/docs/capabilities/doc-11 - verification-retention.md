---
id: doc-11
title: verification-retention
type: specification
created_date: '2026-10-25 20:31'
updated_date: '2026-10-25 20:31'
---
# verification-retention Specification

## Purpose
A finished verification stops existing once it is past its retention
(`verification_retention_days`, default 30, the admin's Verification settings page). The
row holds a subscriber's phone, and every other store here that holds subscriber data
has a retention rule. Code: `prune_verifications` in `app/db/queries.py`, driven once a
minute by the verification sweep (`announce_verification_outcomes`,
`app/verification/dispatch.py`), which runs it last so nothing is deleted in the same
breath it is announced.

Written after the fact on 25.10.2026 (SG-47): the rule predates this doc — the rungs
half since 21.09, the message half since the FK column `messages.verification_id` (also
21.09) made the prune's delete refused outright instead of merely half-done, which the
sweep on the host then did every minute from 25.10 16:54 MSK (SG-47).

Scope: what the prune removes and what it leaves standing. What ends a verification,
and who is told about the ending, are not described here.

## Requirements
### Requirement: A finished verification is taken whole at its retention bound

The prune SHALL remove, in one pass, the verification past its retention **and** every
record that exists only as its half: its rungs — `verification_rungs` holds no foreign
key and no retention of its own, so a prune that forgets them leaves orphans no screen
can reach — and its message link — `messages.verification_id` is the one foreign key
aimed at `verifications`, and under the connection's `PRAGMA foreign_keys=ON` a delete
that leaves the link standing is refused, taking the whole sweep down with it. The
message row itself SHALL survive with its link nulled and every other field untouched:
it is a record of traffic with a life of its own, and the link answers nothing once the
verification it names is gone. An open verification past the window SHALL NOT be taken —
age alone is not the rule, a person may still be standing at it, and its rungs and
message link stay with it.

#### Scenario: a linked message crossed the window
- **WHEN** a finished verification is past its retention and a `messages` row carries its `verification_id`
- **THEN** the verification and its rungs are deleted, and the message stays with `verification_id` NULL and every other field untouched

#### Scenario: the link of a verification still inside the window
- **WHEN** a finished verification is younger than the retention
- **THEN** neither the verification, nor its rungs, nor its message link are touched

#### Scenario: an open verification past the window
- **WHEN** a pending verification is past its retention
- **THEN** it is not deleted, and its rungs and message link stay with it
