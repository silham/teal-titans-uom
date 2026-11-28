# Community knowledge base (phase 7)

Doctors help build the medicines, allergy classes and interaction rules that screening uses. Other doctors
review what they suggest, an AI step gathers evidence, and a platform administrator decides. Doctors and
pharmacists flag problems. Administrators can also change entries directly.

All thresholds below are **provisional** and decided by engineering; the clinical advisor must confirm them.

## What can be changed

| Entry | Add | Correct | Remove |
|---|---|---|---|
| Medicine (catalogue product) | yes | yes, curated ones too | yes |
| Allergy class (with its severities and spellings) | yes | yes | yes |
| Interaction | yes | yes | yes |
| Duplicate-therapy rule definitions | no | no (CSV only; can be flagged) | no |

A new medicine joins a duplicate group by itself when the group is about one ingredient (paracetamol,
codeine). For class groups (NSAID, RAAS and so on) the entry says which groups it belongs to.

## Who does what

| Action | Who |
|---|---|
| Browse entries, flag a problem | Doctors and pharmacists with a verified registration |
| Suggest, review | Doctors with a verified registration |
| Decide, change directly, close flags | Platform administrator |

## A suggestion

1. A doctor writes the entry, says why and may give references. It is checked before it is accepted: the
   knowledge base must still build, and a dry run reports which screening test cases would change.
2. Up to `KB_REVIEWERS_INVITED` (5) doctors from **other organisations** are picked at random and emailed.
   The email has no clinical content. Any other eligible doctor may review too.
3. In the background the evidence step runs (below).
4. Peer review closes when `KB_REVIEW_QUORUM` (3) reviews are in, or one per eligible doctor if there are fewer:
   - two thirds or more agree: **waiting for the administrator**;
   - more than half disagree: **declined by reviewers** (the administrator can still approve, with a reason);
   - otherwise it stays open for more reviews;
   - after `KB_REVIEW_DAYS` (14), or if there is nobody to ask, it goes to the administrator marked as such.
5. The administrator approves (optionally after editing; the differences are kept), rejects, or returns it.
   Approval is checked again against the knowledge base as it is then. The proposer is emailed.

Reviewers see other reviews and the AI's verdict only after sending their own, or once peer review closes.
Limits: 10 open suggestions and 20 flags per member per day.

## Evidence and the AI check

Advice only: nothing it returns changes a suggestion's status or an entry.

- **Sources.** RxNorm (ingredient identifiers) and openFDA drug labels, cached for 30 days. Only ingredient
  names are sent. openFDA labels are United States labels, so a few names are translated (paracetamol →
  acetaminophen). A source that is down is reported as unknown; nothing waits for it.
  `KB_EVIDENCE_FETCH=false` turns fetching off.
- **Checks without a model.** Each ingredient is in RxNorm (and matches a given identifier); for an
  interaction, whether each label names the other medicine. A "fail" there can mean the label speaks of a drug
  class instead.
- **AI check.** `KB_VERIFIER_PROVIDER`: `mock` (default, offline), `anthropic`, `openai` or `off`. It receives
  the entry, related entries and the source excerpts: not the doctor's free-text reason, no names and no patient
  data. A quotation counts only if it appears word for word in the excerpt it names. A "supported" verdict with no
  such quotation is replaced by "not enough evidence".
- For a direct administrator change the check runs afterwards; "not supported" raises a flag.

## Flags

A flag points at a live entry or an open suggestion. **It never changes screening.** The administrator dismisses
it, marks it resolved, or corrects the entry (which closes it). The person who raised it is emailed. Entries
flagged by 3 or more organisations are listed first. A finding that rests on a flagged rule says so.

## How approved entries reach screening

The CSV files in `data/` stay the curated base and are never written. Approved entries are rows in
`kb_entries`, layered over them: add, replace or retire, by key. New keys are `C0001…` (medicines) and
`CI001…` (interactions).

- Every change is one transaction that locks `kb_revision`, checks the change, writes it and notifies channel
  `pl_kb`. Every worker rebuilds and swaps its knowledge base within seconds; each also polls once a minute.
- `kb_version` covers the files and the live entries. With no entries it is exactly the old file hash.
- A finding that rests on an approved entry cites `PharmaLens community|admin entry <id>, approved <date>` and the
  source given for it. A review already screened keeps the findings and version it was screened with.
- Removing an entry, or any change that alters a screening test case, needs the administrator to confirm they
  saw the effect.
- If an entry no longer fits the files (say a deploy removed an ingredient it names), the server still starts,
  leaves that entry out and lists it under **Left out** in the admin console. Check that list after a deploy
  that changes `data/`.
- Only an administrator's own change can restore a removed entry. A suggestion made before the removal cannot
  undo it. If an entry changed after a suggestion was made, the administrator is warned before approving.

## Safety limits and open questions

- The screening test cases cover the curated rules only. "No case changes" does not show a new entry is right.
- One administrator can make a direct change alone. Consider a second approver before real use.
- Policies generated for approved allergy classes are `provisional`, like the curated ones.
- Free text is refused if it looks like a national identity card number. That is a net, not a guarantee.
- Nothing here has had clinical sign-off. The real-data gate stays closed.

## Audit

Every step writes `kb.*` audit events with the ids involved; entry changes carry the entry before and after and
the knowledge-base version before and after.
