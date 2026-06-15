---
name: weekly-update
description: Write a concise weekly Slack-style status update from your ledger.
---

# Weekly Slack update

Write the update you'd post in a team Slack channel. Pull the facts from your
ledger first (`list_items`) — never invent status. Keep it skimmable: short, plain,
emoji-light. Lead with what shipped and what's at risk.

Format (Slack markdown — short lines, no big headers):

```
*Weekly update — <your name>* (<week of date>)

:rocket: *Shipped*
• <item> — <one-line outcome / metric if known>

:hammer_and_wrench: *In flight*
• <item> (<stage>) — <where it stands, next step>

:mag: *Proving / defining*
• <item> — <the question we're answering this week>

:warning: *Risks / needs*
• <blocker or decision needed> — <what / who you need>

:soon: *Next*
• <what you're picking up next>
```

Rules:
- Map ledger stages to sections: `ship` → Shipped/In flight, `prove` → Proving,
  `define`/`backlog` → Defining / Next.
- One line per item. If there's nothing in a section, drop the section.
- Call out anything that needs a decision from your manager explicitly.
- End with the single most important thing you need from the team this week.

Return the update as plain text ready to paste into Slack (you can also
`start_draft` it if your manager wants it saved).
