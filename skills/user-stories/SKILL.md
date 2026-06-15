---
name: user-stories
description: Decompose an initiative into epics and user stories ready to paste into Linear or Jira.
---

# User stories & epic decomposition

Break a PRD or feature into a clean backlog: epics → stories, each with acceptance
criteria, sized and ready to import into Linear/Jira.

**Prerequisite — work from a PRD.** First check the ledger item's draft for a PRD.
If there is no PRD yet, STOP: don't invent epics from nothing. Tell your manager you
need the PRD first, ask the key product questions (problem, target users, goals &
non-goals, scope, success metrics), and offer to write the PRD before decomposing.
Only build epics/stories once the PRD (or enough agreed detail) exists.

## Method
1. **Identify epics** — the 2–6 major chunks of work (by user journey or capability,
   not by team). Each epic has a goal and a definition of done.
2. **Write stories under each epic** — vertical slices that deliver value. Use:
   `As a <user>, I want <capability>, so that <benefit>.`
3. **Acceptance criteria** — for each story, list testable criteria in
   Given/When/Then form. These are the contract; keep them unambiguous.
4. **Sequence & MVP** — mark which stories are MVP vs fast-follow. Note dependencies.
5. **Estimate** — a rough size per story (S/M/L or points) and flag the spikes/unknowns.

## Output format (paste-ready)
Group by epic. For each story use this block:

```
### [EPIC] <epic name>
- **Goal:** …
- **Definition of done:** …

#### <story title>
**Story:** As a <user>, I want <capability>, so that <benefit>.
**Acceptance criteria:**
- Given <context>, when <action>, then <result>.
- …
**Priority:** MVP | Fast-follow   **Estimate:** S/M/L   **Labels:** <area>
**Dependencies:** <story/system or none>
```

Also offer a **CSV block** for bulk import when asked (columns:
`Type,Epic,Title,Description,Acceptance Criteria,Priority,Estimate,Labels`) — Linear
and Jira both accept CSV import.

Rules:
- Stories are independently shippable and testable; no "build the backend" tasks.
- Every story has at least one acceptance criterion.
- Keep titles imperative and short.

Save the breakdown with `start_draft` as "<initiative> — Backlog", link it to the
ledger item, and move the item to `define` or `prove`. Then record the **primary
epic** on the ledger item with `add_epic` (its title, and the Linear/Jira key + link
if it's tracked there) so the item shows the epic that delivers it; keep its status
current with `update_epic`. The golden-tests skill turns these acceptance criteria
into test cases.
