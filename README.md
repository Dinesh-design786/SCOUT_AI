# Scout · Talent Market Agent

Scout turns a hiring role and location into an evidence-backed talent market brief. A recruiter can review an editable search plan, inspect the underlying job postings behind every metric, and download the final report as Markdown or JSON.

[Clear example](samples/clear/brief.md) · [Clarification example](samples/ambiguous/brief.md) · [Technical design](DESIGN.md) · [Walkthrough guide](DEMO.md)

---

## 1. What Does This Project Do?

Instead of manually researching hundreds of job listings (for example, hiring a **Software Engineer in Bangalore** or a **Product Manager in San Francisco**), a recruiter enters the role, location, and preferences into Scout.

The AI agent researches live job boards and generates a traceable hiring brief covering:
- **Number of relevant job openings** and recent posting activity
- **Companies actively hiring** for the role
- **Salary ranges and median salary** (annualized and currency-filtered)
- **Most demanded technical skills** validated against ad text
- **Hiring difficulty** (Market outlook: Hard to fill, Competitive, or Favourable)
- **Recommended job title and salary range**
- **Supporting evidence** linking every finding directly to source job ads

---

## 2. Implemented Modules

| Module | Functionality | Status |
| --- | --- | --- |
| Hiring request | Accepts role, location, and preferences | ✅ |
| AI clarification | Asks targeted questions for ambiguous requests | ✅ |
| Human-in-the-loop | Pauses and resumes the agent via checkpoints | ✅ |
| Search planner | Creates a job search strategy and title variants | ✅ |
| Job fetching | Collects real job postings from job board APIs | ✅ |
| Deduplication | Removes duplicate postings across sources | ✅ |
| Retry mechanism | Broadens search windows up to twice when sparse | ✅ |
| AI analysis | Extracts skills from job descriptions | ✅ |
| Salary engine | Calculates median and quartiles from disclosed pay | ✅ |
| Confidence scoring | Assigns High, Medium, and Low evidence ratings | ✅ |
| Hiring outlook | Estimates hiring difficulty from market signals | ✅ |
| Report generation | Exports structured JSON and Markdown briefs | ✅ |
| Web application | Interactive recruiter interface with evidence trace | ✅ |
| Automated testing | Validates workflow, calculations, and failure modes | ✅ |

---

## 3. How the AI Agent Works

```mermaid
flowchart TD
    A[Hiring Request] --> B{Request Clear?}
    B -->|No| C[Ask Clarifying Questions]
    C --> D[Wait for Human Response]
    D --> B
    B -->|Yes| E[Create Search Plan]
    E --> F[Optional Human Approval]
    F --> G[Fetch Real Job Postings]
    G --> H[Remove Duplicates]
    H --> I{Enough Postings?}
    I -->|No, retries available| J[Broaden Search]
    J --> G
    I -->|Yes or retries exhausted| K[Parallel AI Analysis]
    K --> L[Salary and Skills Analysis]
    L --> M[Generate Market Brief]
    M --> N[Download JSON or Markdown]
```

---

## 4. Technologies Used

| Technology | Purpose |
| --- | --- |
| Python 3.12 | Backend development |
| LangGraph | Stateful AI agent workflow, interrupts, and parallel fan-out |
| LangChain | AI tool calling and model abstraction |
| FastAPI | Backend REST APIs and static app serving |
| Pydantic | Structured output and request validation |
| Ollama + Qwen3 | Local AI model inference without API keys |
| OpenAI | Optional hosted AI integration |
| Ashby API | Real public job postings (default source) |
| Adzuna API | Optional broader regional job searches |
| HTML, CSS, JavaScript | Interactive frontend web interface |
| Pytest & Ruff | Automated testing, linting, and formatting |
| GitHub Actions | Automated CI quality checks |

---

## 5. Additional & Bonus Features

| Feature | Status |
| --- | --- |
| Interactive web interface | ✅ Completed |
| Second human approval pause (editable search plan) | ✅ Completed |
| Parallel batch analysis using LangGraph `Send` | ✅ Completed |
| Malformed AI response handling & curated vocabulary fallback | ✅ Completed |
| Local AI execution (Ollama) without paid API keys | ✅ Completed |
| Public cloud deployment | Pending |
| Long-term user preference memory | Pending |

---

## 6. Run Locally

### Setup

Use Python 3.12 in a virtual environment. In PowerShell from the project root:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

On Linux or macOS:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

### Model & Data Source Configuration

Choose an inference provider before generating a live brief:
- **Local (default):** Install [Ollama](https://ollama.com), start it, and pull the default model:
  ```bash
  ollama pull qwen3:1.7b
  ```
  You can set a different `OLLAMA_MODEL` in `.env`.
- **Hosted (optional):** Set `OPENAI_API_KEY` in `.env` (takes priority over Ollama; default `OPENAI_MODEL=gpt-4.1-mini`).

Job data sources:
- **Ashby (default):** Works out of the box without credentials by querying public Ashby employer boards (cached for 30 minutes; skews toward US tech roles).
- **Adzuna (optional):** Set `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` from [Adzuna](https://developer.adzuna.com/) in `.env` for broader regional coverage (e.g., India, UK, US).

### Start the Server

In PowerShell:

```powershell
.venv\Scripts\python.exe -m uvicorn app:app --port 8765
```

Windows users can also double-click `Start-Scout.cmd` after setup. Open [http://127.0.0.1:8765](http://127.0.0.1:8765) in your browser (API docs are available at `/docs`). Run a single server process because paused checkpoint threads are held in memory.

### Quick Walkthrough Scenarios

1. **Clear request:** Run `Product Manager` in `San Francisco, United States` with plan review off to go straight through to a brief.
2. **Clarification pause:** Enter `Engineer` and `California`, respond with `not sure` for role and `San Francisco` for city to see only the unresolved question return, then enter `Security Engineer`.
3. **Plan approval pause:** Enable plan review on a new request to inspect or edit proposed job titles before searching.

---

## 7. Testing & Verification

The test suite covers both core workflow logic and edge cases (16 automated tests):
- Clear and ambiguous hiring requests
- Incorrect and vague user responses
- Missing salary information and currency filtering
- Hourly-to-annual salary conversion
- Duplicate job postings and 200+ posting scale handling
- API timeouts, rate limits, and AI model failures
- Human approval pause and thread resume
- Report accuracy, evidence consistency, browser behavior, and mobile layout

Run the offline checks and linter:

```powershell
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\ruff.exe check .
.venv\Scripts\ruff.exe format --check .
```

For optional browser UI checks, start the server locally, install Playwright (`python -m pip install playwright`), and run `python checks/browser.py` with Chrome installed.

---

## 8. Roadmap

- **Public deployment:** Deploy the FastAPI service with durable checkpoint storage, expiry, and rate limits.
- **Broader market coverage:** Configure and verify Adzuna credentials for non-US markets such as India.
- **Long-term memory:** Persist recruiter preferences across sessions.
