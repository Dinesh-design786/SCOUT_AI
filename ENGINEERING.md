# Scout engineering walkthrough

[Live application](https://scout-talent-market-production.up.railway.app/) · [Recorded demonstration](https://scout-talent-market-production.up.railway.app/walkthrough/) · [API explorer](https://scout-talent-market-production.up.railway.app/docs)

## Follow one request

1. In the UI, choose United States and submit **Engineer** in **California** with plan review enabled. The initial example is a saved report. A new search starts with POST /runs.
2. Enter **Security Engineer** and **San Francisco**. Keep only Security Engineer in the review step for a strict title search. The UI sends answers to POST /runs/{thread}.
3. Inspect Matching jobs and follow an employer link. Open a finding to see only the listings supporting it. Compare the salary median with and without the largest employer. The comparison leaves the downloaded evidence unchanged.
4. Expand Run notes. Check the actual tool calls, date windows, board failures and fallback messages. Use the JSON download to join each insight's evidence IDs to its posting records.
5. Change the country to India and search **Software Engineer** in **Bangalore**. Results and pay coverage vary across boards. Setting an explicit remote or seniority filter narrows coverage further.

## Code map

| File | What to inspect |
| --- | --- |
| [app.py](app.py) | FastAPI endpoints, random thread IDs, resume command, request limits and cleanup |
| [scout/graph.py](scout/graph.py) | Typed state, model client, interrupt nodes, bound tool and conditional edges |
| [scout/jobs.py](scout/jobs.py) | Provider adapters, title and location normalization, dates, currency and retry handling |
| [scout/analysis.py](scout/analysis.py) | Structured skill extraction, validation against ad text, confidence and statistics |
| [scout/models.py](scout/models.py) | Request, plan, posting and brief contracts |
| [index.html](index.html) | Browser forms, employer comparison, source links and exports |
| [tests/test_search.py](tests/test_search.py) | Relevance regressions, stale listings and missing job descriptions |

## What the model controls

Gemini runs through Google's OpenAI-compatible endpoint using LangChain's ChatOpenAI adapter. The adapter name describes the protocol. The service selects Gemini when GEMINI_API_KEY is set. An OpenAI key is an alternative configuration. The health endpoint shows configuration, while the run notes show whether tool selection fell back.

The graph proposes a fixed list of titles and a date window. The model chooses a title via a bound find_jobs tool. The server accepts only titles available in that round, keeps the primary approved title and applies geography, level, mode and freshness filters. Board payloads stay outside the planning prompt.

Each Send worker receives up to eight postings. Gemini proposes skill strings using short excerpts. Python checks them against each posting, combines them with vocabulary matches, normalizes aliases and counts a skill once per listing. A failed extraction gets a second attempt before the vocabulary fallback. Demand and pay calculations use source fields. Pydantic validates the shared report, which also drives Markdown.

## Why these trade-offs matter

- **Search recall.** A 30-day search can miss a listing published 47 days ago. If the next round changes titles, that listing may never be tested. Keeping the primary title while extending to 60 and 120 days addresses this. Each round may make several HTTP requests. The retry limit applies to graph rounds.
- **Precision.** Product Marketing Manager does not match the phrase Product Manager. Adjacent roles require broader titles. The UI flags a mixed sample. Title matching can still miss synonyms or include different specialties.
- **Pay.** Take each eligible annual range midpoint, then compute the sample median and inclusive quartiles. A USD 40–50 hourly range contributes USD 93,600 at 2,080 hours. For annual midpoints of 80,000, 93,600 and 120,000 the median is 93,600 and the middle half spans 86,800–106,800. Fewer than three usable salaries suppress the recommendation. Greenhouse descriptions may mention pay that this adapter cannot verify as structured fields.
- **Confidence.** High requires 30 supporting postings and five employers. Medium requires eight and two. All other evidence is Low. These are heuristics. A single employer can dominate even a large sample.
- **Operations.** MemorySaver and the request limiter are process-local. A restart loses paused runs. The service serializes incoming graph calls, while boards and batches can run concurrently inside a request. Scale-out requires shared checkpoints, rate limits and per-thread concurrency controls.
- **Validation.** Run `python -m pytest -q`, `ruff check .` and `ruff format --check .`. The 211-posting test injects fixture data and a model double. Live provider smoke tests are separate. Run `python checks/browser.py` against a local server with Playwright and Chrome installed.
