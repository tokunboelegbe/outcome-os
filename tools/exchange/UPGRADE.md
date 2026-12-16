# Review pending work with the version 2 inbox reader

Use the [coordination guide](../../governance/coordination.md) for normal operations.
Check the migration steps below before replacing an earlier reader.

## Reappearing releases and handoffs

Use the receipt from the **current uninterrupted batch**. Suppose a release is
removed, the removal is handled, and the same release returns. The return is new
work, even if its visible details match the earlier release. Inspect the original
release, prior handoffs and actual effects before deciding what remains to do.
Never reuse a saved acknowledgement to clear a later delivery.

Local inbox state version 2 binds the receipt to the repository name and numeric
ID, the last acknowledged hashes, the pending hashes and a fresh random value.
An unchanged pending poll keeps its receipt, including across process restarts.
A different poll result invalidates it. A subsequent return to the same items
gets a new receipt. The reader rechecks the stored binding before it polls or
acknowledges. An empty batch has no receipt. The public handoff format stays at
version 1.

## Upgrade and recovery

Stop concurrent workers first. Retain the original private state and the log of
external effects. Use one new private working copy per consumer. Follow the
[offline rehearsal](REHEARSAL.md) before activating the new reader.

The first successful poll upgrades valid local version 1 state. It keeps
acknowledgements but replaces the pending snapshot. For example, a newly opened
issue could close before the first version 2 poll. That poll can report idle
even though nobody handled the original notification. Compare both snapshots
and reconcile outstanding items against their original history, including any
that disappeared. Keep the backup until the operator has checked the review and
recovery steps. Old receipts cannot clear pending work. A failed source read
or invalid state must leave the earlier file intact.

Older clients reject version 2. To roll back, stop the worker, preserve both
versions, restore a known-good version 1 backup separately, poll and reconcile
all intervening effects before resuming. Never run two copies of a state file
as different active consumers. A digest cannot distinguish a restored copy of
the same pending state or authenticate a writer who controls the local files.
Protect the private directory and compare against independent destination
evidence. No receipt alone proves a successful installation or authorizes action.

## Check an edited reply

When a consumer corrects an installation result or compatibility statement,
inspect the original GitHub thread and its edit history. A comment count and
the parent timestamp can stay the same across two different snapshots. For
each open issue and PR the inbox includes ordinary replies in its revision.
Each reply contributes its numeric comment ID, numeric author ID when
available and a SHA-256 digest of the exact UTF-8 body. The reader sorts
these contributions by ID. A different page order, reaction or account
display name alone leaves this calculation unchanged. Parent metadata
changes can still wake the reader.

The poll keeps ordinary text and individual reply digests out of its output
and state. Only a supported handoff on its matching conversation can produce
a handoff item. A changed parent link is a request to inspect the source.
It cannot establish authorship, assent or a successful run. For example, a
correction from “passed” to “failed” requires fresh evidence before any
further action. Keep the earlier observation in the log.

A missing count, duplicate item in the issue or conversation feed, missing
author field, or mismatch between the listed open conversation and the
number of its comments stops the poll without advancing local state. A null
author can mark an ordinary comment from a deleted account. A handoff still
requires a numeric sender. Reconcile incomplete reads with GitHub and retry
only after the feed is consistent. This check uses the existing pages.
It cannot detect every truncated response, an edit reversed between polls,
ordinary replies on closed items, or changes confined to inline code reviews.
Always check outstanding claims, reviews and CI directly before acting.

The reader also stops on duplicate JSON keys, repeated release IDs across
any pages (including drafts), or repeated asset IDs in published releases.
If the feed changes while paging, the last row can hide an earlier edit.
Keep the previous state and receipt. Check the original release and its
assets, then poll the consistent feed again before acknowledging any work.

During upgrade, open conversations with ordinary comments can appear once
as changed because the revision calculation has changed. Compare each with
the previous private log and current GitHub evidence before marking the
batch handled. Do not repeat any handoff or other effect just because this
first poll reports a change. Keep the original state separately for recovery.
