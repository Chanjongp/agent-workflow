<!-- reason: draft spec with plain-en headings and column names; no approved date, no linked items, decisions none -->
---
id: SPEC-0005
title: Login failure message
status: draft
revisions:
  - 2026-12-01 first draft — support requests ask why login fails
source: manual
---

# Login failure message

## Problem

A user who fails to log in sees only "Something went wrong". The user does not know whether to retry, reset the password, or ask for help.

## Goals

- The user reads the message and knows the next action.

## Non goals

- The password reset flow does not change.

## Acceptance

- AC-01: A user who enters a wrong password sees a message that names two actions: retry and reset password.
- AC-02: A user whose account is locked sees a message that names the unlock path.
- AC-03: No failure message tells whether an account exists for the entered email.

## Steps

| Step | Outcome | AC | Depends | Item |
| --- | --- | --- | --- | --- |
| S1 | Users see the new failure messages | AC-01, AC-02, AC-03 | - | |

## Boundaries

- The account service owns the unlock rules. This spec changes only the messages.

## Decisions

none

## Alternatives

- One message for every failure: rejected, because a locked user needs a different action.
