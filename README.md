# CodeSight — Adaptive AI Code Intelligence

A next-generation code review agent that learns from developer feedback, adapts its behaviour over time, and maintains institutional memory across sessions.

---

## Architecture

```
codesight-upgraded/
├── backend/
│   ├── main.py          — FastAPI application, all routes
│   ├── reviewer.py      — Groq LLM integration, language-aware prompting
│   ├── hindsight.py     — Memory layer (Hindsight API or local fallback)
│   ├── diff_parser.py   — Unified diff parser
│   └── requirements.txt
├── frontend/
│   └── index.html       — Single-file application
├── data/
│   ├── fake_prs.json    — Demo pull requests
│   └── codesight.db     — SQLite database (auto-created)
└── README.md
```

---

## Setup

### 1. Install dependencies

```bash
cd backend
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure API keys

```bash
cp .env.example .env
```

Edit `.env`:

```
GROQ_API_KEY=your_groq_api_key_here
HINDSIGHT_API_KEY=your_hindsight_key_here   # optional
```

Both keys are optional — the system runs in demo mode without them.

### 3. Start the backend

```bash
cd backend
uvicorn main:app --reload --port 8000
```

### 4. Open the frontend

Open `frontend/index.html` directly in your browser. No build step required.

---

## Features

### Core Intelligence
- **LLM-powered review** via Groq (qwen3-32b) with structured JSON output
- **Memory layer** via Hindsight API — persistent across sessions, with local fallback
- **Adaptive suppression** — categories consistently rejected by the team are silenced in future reviews
- **Diff-based review** — operates on PR-style unified diffs, not just raw code

### Learning System
- **Accept / Reject feedback** — every decision updates the agent's behaviour
- **Context-aware silence** — suppressed categories are never suggested again
- **Learning explanation panel** — transparent display of what the agent has learned and why
- **Before vs After comparison** — visualises behavioural change across sessions

### Personalisation
- **Developer profiles** — per-repository configuration with custom strictness and language defaults
- **User-defined guidance rules** — teach the agent team-specific patterns ("always flag missing type hints")
- **Custom team standards** — commit project-specific rules to persistent memory
- **Language-aware review** — language-specific best practices injected into every prompt
- **Strictness levels** — Flexible / Balanced / Strict, affecting what the LLM prioritises

### Session Management
- **SQLite persistence** — full session history, feedback log, score records
- **History sidebar** — click any past session to restore its full review
- **Score trend tracking** — visualises quality trajectory across sessions

### Explainability
- **Reasoning field** — every comment includes a one-sentence explanation of why it matters
- **Learning summary** — structured breakdown of accepted, rejected, and suppressed patterns

---

## API Reference

| Method | Route | Description |
|--------|-------|-------------|
| POST | `/review` | Run a full adaptive review |
| POST | `/feedback` | Submit accept/reject decision |
| GET | `/history/{repo}` | List past sessions |
| GET | `/history/{repo}/{id}` | Load a specific session |
| GET | `/trends/{repo}` | Score history for trend chart |
| GET | `/learning/{repo}` | Learning explanation panel data |
| GET | `/memory/{repo}` | Current memory and suppressed categories |
| POST | `/standards` | Add a custom team standard |
| POST | `/suggestions` | Add a user guidance rule |
| GET | `/suggestions/{repo}` | List guidance rules |
| POST | `/profile` | Create or update a developer profile |
| GET | `/profile/{repo}` | Get developer profile |
| GET | `/prs` | List demo pull requests |

---

## Positioning

> CodeSight is not a static code linter. It is a learning system that evolves in response to developer interaction and team behaviour — accumulating institutional knowledge, silencing noise, and sharpening its focus on what the team actually values.
