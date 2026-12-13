# Scout · Talent Market Agent

Scout turns a role and location into a traceable hiring brief. Review an editable search plan, inspect the underlying job ads, then download Markdown or JSON. A saved example opens immediately. Generating a new brief calls live sources.

[Clear example](samples/clear/brief.md) · [Clarification example](samples/ambiguous/brief.md) · [Design note](DESIGN.md) · [Walkthrough](DEMO.md)

## Run locally

Use Python 3.12 in a virtual environment. In PowerShell from the project directory run

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

On Linux or macOS use `python3.12 -m venv .venv`, `source .venv/bin/activate`, `python -m pip install -r requirements.txt` and `cp .env.example .env`. Use `python` in place of the Windows interpreter path below.

Choose a model before generating a report.

* **Local** — Install [Ollama](https://ollama.com), start it, then run `ollama pull qwen3:1.7b`. This is the default. CPU runs can take several minutes. For a larger tool-capable model set OLLAMA_MODEL in .env.
* **Hosted** — Set OPENAI_API_KEY in .env. This takes priority over Ollama. Requests and listing excerpts go to the configured provider and may incur charges. Keep credentials out of Git.

```powershell
.venv\Scripts\python.exe -m uvicorn app:app --port 8765
```

Open [localhost](http://127.0.0.1:8765). Windows users can also double-click Start-Scout.cmd after setup. Use one server process because paused threads are held in memory. API documentation is at [/docs](http://127.0.0.1:8765/docs).

## Try it

1. Run Product Manager in San Francisco, United States. With plan review off, a clear request goes straight through.
2. Enter Engineer and California. Try “not sure” as the role and San Francisco as the city. Only the unresolved question should return. Enter Security Engineer.
3. Enable plan review on a new request to inspect or edit title choices. Search starts after approval. Inspect run notes for sources, model or fallback choices, and warnings.

## Data and interpretation

**Check employer influence.** Select an employer below the suggested pay to see its share of usable salaries. The comparison recalculates the median and percentage change using the other employers. With fewer than three remaining salaries, Scout flags the evidence gap. This browser-only comparison leaves the original exports intact.

**Trace a finding.** Expand “View supporting listings” under a finding to open the exact ads behind its count. The browser joins evidence IDs from the JSON brief without calling the model again.

Without credentials, Scout queries six public [Ashby](https://www.ashbyhq.com/) employer boards via their posting API. These skew toward technology and the US. Listings use the primary location. Board responses are cached for 30 minutes. For a broader search, especially outside the US, set both ADZUNA_APP_ID and ADZUNA_APP_KEY from [Adzuna](https://developer.adzuna.com/) and restart. This switches to the country-specific API, up to 50 results per call. Each run makes at most three search rounds. Individual transient requests can retry once.

* Title and location filters use normalized phrases. The agent widens the date window before relaxing geography. Geography never changes automatically. Enter “All Texas” for statewide scope. Remote and seniority filters can miss aliases.
* Pay is the annualized midpoint of each disclosed base range, excluding predicted Adzuna pay, unknown periods and mismatched currencies. Hours use 40 × 52. Quartiles use inclusive linear interpolation. Fewer than three usable values suppress a recommended range. A single value gives coincident descriptive quartiles. Different levels and geographic tiers can skew results.
* High confidence requires 30 supporting ads from five employers. Medium needs eight from two. Otherwise confidence is Low. These are review heuristics. The employer requirement limits false certainty when one company posts many jobs. Evidence IDs in JSON link each finding to its sources. The recency count includes today and the preceding 14 days.
* At least 20 fresh ads and five employers suggest Hard to fill. At most one fresh ad in a sample of ten or more with multiple employers suggests Favourable. Other cases use Competitive, with an explicit planning caveat when sparse. This estimates posting pressure. It cannot establish talent availability.
* Model-selected terms must appear in the ad. A curated vocabulary supplies baseline coverage. Extraction retries once before falling back. Inspect run notes for degraded operation, including unavailable models, network errors and thin samples.

## Verification

For optional UI checks, run the app locally, install Playwright with `python -m pip install playwright` in the activated environment and run `python checks/browser.py` with Chrome installed.

```powershell
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\ruff.exe check .
.venv\Scripts\ruff.exe format --check .
```

Tests use controlled model and provider responses, including 211 unique postings, API errors and checkpoint resumes. The sample integrity tests read the saved live outputs. Run `python samples.py` in the activated environment to **overwrite** both examples with new searches. Live results change over time. CI runs the offline checks on Python 3.12.

This is a local demo. There is no authentication or durable session storage. Restarting loses paused requests. A public deployment would need access controls, rate limits, secret management and checkpoint expiry.
