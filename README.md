# Talent Market Scout Agent

Research a role and location using live job postings. The agent clarifies an ambiguous request, runs a bounded search, and produces an evidence-backed market brief in JSON and Markdown. Expand a finding in the browser to inspect its supporting ads.

On the research desk, enter a role and location to search Adzuna, or open a recorded example under **Saved briefs**. Both fields are required and checked before submission. Overview presents demand, compensation and skills interpretations, suggested actions, hiring recommendations and confidence-tagged findings. Job postings shows the source ads with pay and extracted skills. Search history records the plan and clarification. JSON and Markdown downloads contain the same analysis.

## Run it locally

Use **CPython 3.12**. The tested patch is pinned in `.python-version`. From the repository root, create a fresh environment.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r requirements.txt
python -m pip check
python -m unittest discover -v
```

On Windows, if you already have Python 3.12, use `py -3.12 -m venv .venv` and activate it with `.venv\Scripts\Activate.ps1` in PowerShell. To install the exact patch on any supported CI platform, use `python -m pip install uv==0.13.15`, `uv python install` and `uv venv --managed-python --seed .venv` from the project folder. Both paths use the standard pip installation commands above.

**View real saved briefs immediately.** Start the app and open the address below. The two samples work offline after package installation.

```sh
python -m uvicorn scout.web:app --host 127.0.0.1 --port 8765
```

Open [the local scout](http://127.0.0.1:8765).

**Run new searches without buying an API key.** On Apple Silicon macOS or x86-64 Linux, open a second terminal in the repo, activate the same environment and run the command below. It downloads a pinned llama.cpp binary and a 2.1 GB Qwen model on first use, verifies SHA-256 hashes, and starts the model on loopback port 8081. Keep both terminals running. The default data source covers external, citywide NYC municipal postings.

```sh
python scripts/model_runtime.py serve
```

Try **Civil Engineer, New York City**. To exercise clarification, start with **Manager, New York City**, then answer **Project manager, citywide**. Local generation time depends on the machine.

**Use a hosted model or another market.** Copy `.env.example` to `.env`. Set `OPENAI_API_KEY` and `SCOUT_MODEL` for a hosted chat model supporting tool calls and JSON-schema output. Set `OPENAI_BASE_URL` for a compatible endpoint. Adzuna requires `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`. Restart the app after changes. The source selector enables Adzuna once both jobs credentials are present.

## Command-line interface

```sh
python -m scout run "Civil Engineer, New York City" --out .scout/my-brief
python -m scout run "Manager, New York City"
python -m scout resume THREAD_ID "Project manager, citywide" --out .scout/clarified-brief
python -m scout run "Data Analyst, Bengaluru" --source adzuna
```

The second command prints its thread ID and questions. Paste that ID in the third command. A completed export contains `brief.json`, `brief.md` and `questions.json`. Set `--target` between 1 and 300 to change the default of 30. SQLite saves checkpoints in `.scout/runs.db`. Override the path with `SCOUT_DB`.

## Graph and evidence

Read the [one-page design write-up](DESIGN.md) for the state handoffs, failure modes and next steps.

```mermaid
flowchart TD
  A[Resolve hiring scope] -->|Ambiguous| Q[Interrupt and save questions]
  Q -->|Resume with answers| A
  A -->|Clear| P[Save titles, market, date ranges and target]
  P --> S[Execute a planned jobs tool call]
  S -->|Selected role remaining or more ads needed| S
  S -->|Roles covered and target met, attempts exhausted or partial results| E[Extract skills in batches]
  S -->|Source unavailable, no successful pages| X[Report source error]
  E --> M[Calculate metrics by posting ID]
  M --> W[Validate MarketBrief and render]
```

When a discipline could mean several jobs, the existing clarification step offers up to three roles. For example, “dev, New Delhi” followed by “cloud” offers Cloud Developer, DevOps Engineer and Cloud Architect. The recruiter can select any combination. A specific request such as “Cloud Developer, New Delhi” goes straight to planning and can match equivalent titles such as AWS Developer.

The planner saves the confirmed scope, source, target and up to three ordered jobs-tool queries in SQLite. Each selected role gets a search in the same date window, even if the first reaches the target. Any remaining attempt runs only for a thin sample. A requested window stays fixed. The default 30-day window can widen to 60 on a conditional final attempt. The brief deduplicates postings across searches and reports pay for each selected role separately.

The CLI and browser show the saved plan before fetching and continue automatically. JSON and Markdown run notes keep the plan alongside the searches that actually ran. API callers can request the same preview with `?preview_plan=true` on start or resume, then POST to `/api/runs/{thread}/execute`. The default API call still completes the search in one request. The jobs tool enforces the market and filters during collection. Short transport retries happen within a round, and successful pages survive a later source error.

- **Demand** counts unique matching ads. Recent demand covers the previous seven days. The NYC employer breakdown groups city agencies.
- **Pay** shows the share of ads with disclosed pay and the median and middle half of comparable advertised range midpoints. One-sided bounds count toward disclosure. Estimates are excluded. The calculation uses one currency and one period. A suggested band requires at least five comparable ads.
- **Skills** come from explicit phrases in the supplied text. Alias normalisation and per-ad sets prevent double counting. Five ads per model batch keeps the small local model within context. Missing extraction rows fall back to an exact-match vocabulary and create a run note.
- **Confidence** starts High at 25 supporting ads and 70% usable field coverage, Medium at eight and 35%, and Low below those thresholds. A claim supported primarily by one organisation drops one grade. These thresholds are engineering choices.
- **Outlook** uses recent ads and employer breadth as an estimate of hiring competition. A thin sample or the single-employer municipal feed gets an explicitly labelled Competitive planning assumption. Each insight lists its supporting IDs and count.

## Recorded examples

| Actual request | Result |
| --- | --- |
| Civil Engineer, New York City | [Readable brief](samples/clear/brief.md) · [Evidence JSON](samples/clear/brief.json) · [Question history](samples/clear/questions.json) |
| Manager, New York City | [Readable brief](samples/ambiguous/brief.md) · [Evidence JSON](samples/ambiguous/brief.json) · [Question history](samples/ambiguous/questions.json) |

The recorded runs used the local 3B model and live NYC Open Data. Each result carries its collection date and source URLs. [Jobs NYC dataset](https://data.cityofnewyork.us/City-Government/Jobs-NYC-Postings/kpav-sd4t) · [Adzuna listing API](https://developer.adzuna.com/docs/search)

## Dependency maintenance

| File or check | Purpose |
| --- | --- |
| `.python-version` | Pins the interpreter used by local verification, CI and Render. |
| `requirements.in` | Lists the packages we chose directly, grouped by responsibility. Edit this file when changing libraries. |
| `requirements.txt` | Resolves direct and transitive versions together and records hashes and platform markers. Install this file. |
| `python -m pip check` | Detects incompatible installed requirements. The test suite also checks imports and behavior. |

To refresh the lock, use `uv pip compile requirements.in --universal --python-version 3.12 --generate-hashes -o requirements.txt` (initial resolver version 0.13.15). Install into an empty environment and run the checks above before committing a dependency update. CI repeats the locked pip install and tests on Linux and Windows. If pip reports that a distribution is unavailable, check `python --version` and `python -m pip --version` to confirm the 3.12 project environment is active.

## Hosting and limitations

Render reads `render.yaml` and probes `/healthz`. The web worker serves verified saved briefs and supports new searches with a configured model. Set `SCOUT_MODE=samples` to serve the recorded examples only. The local SQLite file on Render's free instance is ephemeral. A redeploy can discard a pending conversation.

Job ads represent observed demand, not a census of vacancies or applicants. The municipal feed covers one employer. Adzuna snippets can miss skills and omit the pay period. Titles outside the confirmed groups and their aliases can be missed. Expanding the default date window can bring older ads into a thin sample. The code retains the supporting data, scope and assumptions so a reviewer can judge each result.

The final writing step asks the model to interpret verified demand, compensation and skill findings. Each interpretation cites posting IDs checked against the relevant evidence. Failed interpretation returns a labelled evidence summary. Saved examples retain their original retrieval dates and source postings.
