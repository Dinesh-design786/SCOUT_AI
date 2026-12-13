# A two-and-a-half-minute walkthrough

Use this outline to practise in your own words. Configure a hosted model and start the app before recording. Open scout/graph.py, scout/analysis.py and both saved reports. The saved examples predate the hosted-model migration.

| Time | Screen | Point to explain |
| --- | --- | --- |
| 0:00–0:20 | Browser and sample | Show the role, coverage and source links. In this saved example 12 of 13 salaries were usable, but one employer dominates. |
| 0:20–0:50 | Engineer, California | Enable review. Submit, clarify Security Engineer and San Francisco, then inspect the proposed titles. Explain the difference between a missing detail and a user preference. |
| 0:50–1:20 | scout/graph.py | Trace the conditional edges at the bottom. Show interrupt in clarify and Command in app.py. Explain why starting a new thread would lose the clarification. |
| 1:20–1:50 | fetch and route | Point out the model-bound tool, approved titles, deduplication and two-retry limit. Show the Send batches and append reducers. |
| 1:50–2:15 | scout/analysis.py | Explain why Python counts distinct ads and computes quartiles. Highlight the vocabulary fallback and phrase validation. |
| 2:15–2:35 | Ambiguous sample and JSON | Show the three source ads, two usable ranges and withheld recommendation. Explain why a thin sample cannot prove scarcity. |

## Interview rehearsal

* **Why use a graph?** The edges expose every pause, retry budget and exit condition. A reviewer can test each branch without a network call.
* **What happens if an API fails?** Each board fails independently. The report preserves available evidence and identifies failed sources. An empty search is inconclusive.
* **Can the model invent salaries?** It never supplies numeric pay. The provider supplies ranges, and the calculation excludes currency mismatches and predictions.
* **What did testing change?** Checkpoint serialization needed validated plain-string URLs. Matching separated title words admitted marketing roles. Skill validation needed a filter for generic employment language.
* **What would improve confidence?** Add employer diversity, validate role relevance on labelled ads and compare the outlook with time-to-fill outcomes. A model seeing more tokens cannot compensate for missing supply data.

Disclose AI coding assistance honestly. Be ready to change a threshold, run a test and explain the resulting difference on screen.
