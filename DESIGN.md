# How the scout makes a hiring brief

A customer success manager supplies a role and a location. The result should help them choose a job title, a starting salary range and skills to highlight in a client discussion. Each finding shows the ads behind it.

## Why this graph

Ambiguous requests and thin search results need different responses. The first needs a person to choose the market. The second needs another search within that market. Giving each its own loop lets the graph stop for a human indefinitely and puts a firm limit on API work.

| Stage | Reads | Produces and hands off |
| --- | --- | --- |
| Resolve | Request and accumulated answers | A typed scope, an essential question or up to three role choices when a field spans distinct jobs |
| Clarify | Unresolved questions or proposed roles | A saved interrupt. A typed answer or selected roles resume the same SQLite thread and return to Resolve. |
| Plan | Confirmed scope, source, target and the model's proposed jobs tool calls | A SQLite checkpoint with the occupational titles and date ranges. The CLI and browser display it before fetching. |
| Search | Saved plan, postings and earlier rounds | Search each selected role, check its title aliases and domain evidence, and deduplicate across roles. A thin sample can use any remaining planned attempt. |
| Extract | Unique ads | Small batches of explicit skill phrases keyed by posting ID |
| Aggregate | Ads and skill evidence | Reproducible counts, disclosure, median and quartiles within one pay unit and currency. Multi-role briefs calculate pay separately for each role. |
| Write | Metrics, evidence IDs and run history | Observed titles and skills, plus an AI interpretation of verified demand, pay and skill findings. Interpretation references are validated by dimension. JSON, Markdown and the browser present the same analysis. |

Each node returns changes to shared state. The graph chooses the next node. This lets the same saved conversation run through the CLI or browser and lets tests replace the model or the job source independently.

## What the evidence supports

In the recorded NYC civil-engineer search, seven ads matched the initial 30-day query. A shorter query added none. Expanding to 60 days added three. All ten had comparable annual pay. The median advertised range midpoint was $89,657.75. The middle half of the midpoints gave a suggested range of roughly $77,942–$111,409. Confidence depends on usable evidence and employer concentration. City-agency ads alone cannot measure applicant supply, so the brief labels its hiring outlook as a planning assumption.

## Failure modes and next steps

A successful empty search can produce an empty brief with explicit uncertainty. An unreachable source before its first page produces an error. Later failures preserve ads already seen. Missing skill-extraction rows trigger an exact-phrase fallback with a run note. A narrow title filter can miss equivalent job titles, and source snippets can omit skills or salary periods. A next iteration would evaluate title matching on a labelled set of postings and add a second source to measure how coverage changes across employers. A persistent database would let a hosted deployment keep pending questions across redeploys.
