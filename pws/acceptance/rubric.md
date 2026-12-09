# Value and maintenance-cost rubric for performance PRs (v0.1, 1 Dec 2026)

Purpose: a judge model estimates, for one performance PR, the value of the change to the project and the
maintenance cost it would add, the way the project's maintainer would weigh them.

## What the judge sees (and does not)

Sees, as the maintainer first saw it: the repository name, its README (first 3,000 characters), the PR title and
description, the diff of the PR's first version, and the full text of each changed source file before the change.
Optional, same for every PR: the files that call the changed function (up to 3, found by search in the repository).

Never sees: the PR's state, any comment or review, later commits, the merge or close date, or anything written after
the PR was opened. Strip PR descriptions of nothing; they are part of what maintainers saw.

## Items (score 1-5 each; quote the evidence for every score)

### Value: how much the project gains

| Item | 1 | 3 | 5 |
|---|---|---|---|
| V1 Share of real use | The changed code runs in a fallback, debug, setup or rarely used path, or is a small share of the work in typical use | Runs in a common path but is one of several comparable costs | Dominates time or memory in the project's main use case |
| V2 Size of the gain on that path | Under 10%, or only on contrived inputs | 1.3x-2x on realistic inputs | Several times, or turns an unusable case into a usable one |
| V3 Breadth | Affects one niche option or caller | Affects a feature many users touch | Affects nearly every user of the library or tool |
| V4 User-visible effect | Saves microseconds per call or memory nobody runs out of | A user would notice in a long run or a large input | Removes a reported pain (slowness, timeout, out-of-memory) |
| V5 Evidence the project cares | No sign anyone asked | The project has a benchmark or comment on this path | An open issue, discussion or maintainer request asks for exactly this |

### Cost: what the maintainer takes on

| Item | 1 (cheap) | 3 | 5 (expensive) |
|---|---|---|---|
| C1 Long-term maintainability: fit with the maintainer's design | Written the way the maintainer would write it, in the place and layer they would put it; it extends the existing design | Works, but a maintainer would restructure it to match how the project does this elsewhere | A second way of doing something the project already does, logic in the wrong layer, a workaround around the project's own abstractions or an existing implementation (for example a C extension), or reliance on invariants kept elsewhere; the maintainer would rewrite it in their own design to own it |
| C2 Conceptual burden | A reader sees what it does at once | One new idea to hold (a cache, a fast path, a precomputed table) | Several special cases, invariants that must hold elsewhere, or state that can go stale |
| C3 Readability against the original | As clear or clearer | A little harder to read | Noticeably harder; a maintainer would need the PR description to understand it |
| C4 Risk | Behaviour cannot change; existing tests cover it | Edge cases (types, platforms, versions) need care | Plausible silent behaviour change outside what the tests check |
| C5 Size | A few lines in one place | Tens of lines, one file | Large, spread across files, or adds a dependency |

## Overall judgment

- V (1-5): overall value to this project, not the average of the items.
- C (1-5): overall maintenance cost.
- Decision: "merge", "close" or "ignore" (the maintainer would not engage), with a probability of merge (0-1).
- One sentence each: the strongest reason to merge, the strongest reason not to.

Output JSON: {"V1":..,"V2":..,"V3":..,"V4":..,"V5":..,"C1":..,"C2":..,"C3":..,"C4":..,"C5":..,"V":..,"C":..,
"decision":"merge|close|ignore","p_merge":0.0-1.0,"evidence":{"V1":"quote or file:line",...},"for":"..","against":".."}
