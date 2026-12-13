# Scout | Engineering note

## Where decisions live

A customer success manager needs to distinguish an actual hiring signal from a search that simply returned too little data. Scout keeps the decisions in a typed LangGraph workflow. The model selects a search query and proposes skills. Python handles arithmetic, evidence links, confidence and the final Pydantic brief. Markdown renders that same object so the two exports agree.

```mermaid
flowchart LR
  A[Intake] -->|unclear| B[Clarify]
  B -->|resume| A
  A -->|clear| C[Plan]
  C -->|optional| D[Review]
  D --> E[Fetch]
  C --> E
  E -->|below target, retries left| F[Broaden]
  F --> E
  E -->|enough or exhausted| G[Analyze batches]
  G --> H[Write brief]
```

**State.** request holds the validated role, geography and preferences. today anchors the date filter. questions tracks unresolved fields. plan contains titles, location, days and target. attempt counts broadening rounds. jobs accumulates deduplicated postings. analyzed and notes use append reducers so parallel workers retain each other’s results. brief holds the validated output.

**Human control.** Intake routes vague requests to interrupt(). The server returns targeted questions and a random thread ID. Command(resume=...) supplies answers to the same MemorySaver checkpoint. Intake checks again, preserving resolved fields. An optional second pause allows title edits. Network calls happen after these nodes because LangGraph replays an interrupted node from its start.

**Evidence.** The model selects an approved title through a bound LangChain tool. Geography remains fixed. Below ten matches, the search window grows from 30 to 60 to 120 days. Send distributes up to eight ads per task. Model suggestions are checked against full text, known aliases are merged and each skill counts once per ad. Counting distinct employers alongside postings reduces confidence in single-company samples.

## Where it fails and what to improve

A broad token match admitted Product Marketing Manager into Product Manager results during testing. Requiring adjacent terms fixed that example but can miss valid variations. Employer, title and location deduplication may collapse separate openings. A model can mistake a product name for a skill. Public boards also overrepresent a few companies. A low count may reflect weak coverage or an outage. No candidate supply is observed.

Next, label a small set of role matches and skill mentions to measure precision and recall. Compare multiple providers on the same requests, then calibrate outlook rules against actual time-to-fill data. Add durable checkpoints with expiry before supporting multiple users.
