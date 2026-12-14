# Talent Market Scout — how I approached it

I wanted a recruiter to finish with something they could use in a hiring conversation. Given a role and location, the scout looks at job postings and explains the demand, advertised pay and skills it finds. The reader can open the ads behind a finding and see how much evidence supports it.

## Architecture

I used Python and LangGraph for the workflow, SQLite for saved state, and FastAPI for the browser app. The flow is **Resolve → Clarify when needed → Plan → Search → Extract → Aggregate → Write**. Each stage reads the shared state and returns its part of the result, so I can test the handoffs separately.

Before fetching, the agent saves a plan with the titles, location, dates and target. Browser searches use Adzuna. There are at most three planned search attempts, with every selected occupation getting an attempt before the overall target can stop the search. Matching ads are filtered and deduplicated.

AI interprets the request, proposes titles, extracts skills in small batches, and selects verified findings with suggested hiring actions. Python calculates the numbers and validates evidence references. The browser, JSON and Markdown all come from the same validated brief. I wanted the reasoning to be useful while keeping the arithmetic reproducible.

## Human-in-the-loop

This became clearer when I tried **“dev, New Delhi”**, then answered **“cloud”**. Cloud Developer was a reasonable interpretation, but DevOps Engineer and Cloud Architect were also possible. Choosing one silently would decide the hiring scope for the recruiter.

So Resolve proposes possible roles and Clarify lets the person choose one or several. The graph pauses with a saved thread and resumes with their answer. Text replies are interpreted again if needed; an explicit role selection is accepted directly. Each chosen role gets a search, and its pay figures stay separate. This decision fits inside the existing nodes and keeps the human in control of what we research.

## Failure modes

The brief has to show where its evidence runs out. If the jobs source fails before any successful page, the run reports an error. A later failure preserves collected ads and flags the gap. A successful search with few or no matches reports that shortfall.

Missing skill-extraction rows use a labelled exact-match fallback. Failed AI interpretation returns a labelled evidence summary. A salary recommendation needs at least five comparable ads. Snippets can omit skills and pay details, and job ads cannot tell us applicant supply, so the hiring outlook remains an estimate. SQLite on the current Render instance is ephemeral; a redeploy can lose pending conversations.

## What's next

My first priority would be testing title matching against a labelled set of postings, especially adjacent roles like the cloud example. Then I would add persistent hosted storage and compare coverage across job sources. With repeated market snapshots, I could also evaluate changes over time before making trend claims. Those improvements would make the brief more dependable in an actual recruiting workflow.
