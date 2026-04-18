"""
CodeSight v2.0 - Complete Production Backend
FastAPI + Claude 3.5 Sonnet + Auto-Edit + Visual Markers + Memory
"""
import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from reviewer import api_review, detect_language
from diff_parser import parse_diff
from hindsight import (
    recall_context, retain_feedback, get_suppressed_categories,
    record_rejection_pattern, store_team_standard, get_learning_explanation
)

load_dotenv()

# ---------------------------------------------------------------------------
# 🔥 PRODUCTION FastAPI App
# ---------------------------------------------------------------------------
app = FastAPI(
    title="🚀 CodeSight AI — Auto-Edit Code Reviewer",
    description="""AI-powered code review with:
- 🔴 RED error highlighting  
- 🟡 YELLOW suggestions
- ✅ ONE-CLICK auto-fixes
- 🧠 Adaptive learning per repo
- 📊 Quality scoring (0-100)""",
    version="2.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:5500", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# 🔥 PRODUCTION DATABASE (SQLite)
# ---------------------------------------------------------------------------
DB_PATH = Path("codesight.db")

def get_db():
    """Production SQLite connection."""
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")  # Production perf
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn

def init_db():
    """Initialize production schema."""
    DB_PATH.parent.mkdir(exist_ok=True)
    
    with get_db() as conn:
        conn.executescript("""
        -- 🔥 Review Sessions (complete snapshots)
        CREATE TABLE IF NOT EXISTS sessions (
            id          TEXT PRIMARY KEY,
            repo        TEXT NOT NULL,
            pr_id       TEXT,
            title       TEXT,
            language    TEXT DEFAULT 'python',
            score       INTEGER,
            original_score INTEGER,
            fixed_score INTEGER,
            errors      INTEGER DEFAULT 0,
            suggestions INTEGER DEFAULT 0,
            fixed_code  TEXT,
            comments    TEXT,     -- JSON
            suppressed  TEXT,     -- JSON array
            memory_snap TEXT,     -- JSON
            created_at  TEXT NOT NULL
        );

        -- 📊 Score Trends
        CREATE TABLE IF NOT EXISTS score_history (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            repo       TEXT NOT NULL,
            score      INTEGER NOT NULL,
            session_id TEXT,
            created_at TEXT NOT NULL
        );

        -- 🧠 Developer Profiles (per-repo memory)
        CREATE TABLE IF NOT EXISTS profiles (
            repo        TEXT PRIMARY KEY,
            display_name TEXT,
            strictness  TEXT DEFAULT 'balanced',
            language    TEXT DEFAULT 'python',
            standards   TEXT DEFAULT '',
            created_at  TEXT NOT NULL,
            updated_at  TEXT NOT NULL
        );

        -- 💡 User Suggestions (custom rules)
        CREATE TABLE IF NOT EXISTS suggestions (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            repo       TEXT NOT NULL,
            suggestion TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        -- 🧮 Feedback Learning
        CREATE TABLE IF NOT EXISTS feedback (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            repo        TEXT NOT NULL,
            session_id  TEXT,
            comment_id  TEXT,
            comment     TEXT,
            category    TEXT,
            action      TEXT,  -- accepted|rejected
            created_at  TEXT NOT NULL
        );

        -- Indexes for production perf
        CREATE INDEX IF NOT EXISTS idx_sessions_repo ON sessions(repo);
        CREATE INDEX IF NOT EXISTS idx_feedback_repo ON feedback(repo);
        CREATE INDEX IF NOT EXISTS idx_score_repo ON score_history(repo);
        """)
        conn.commit()

init_db()

# ---------------------------------------------------------------------------
# 🔥 Pydantic Models (TypeScript-ready)
# ---------------------------------------------------------------------------
class ReviewRequest(BaseModel):
    code: str                    # Raw code or diff
    repo: str = "default"
    language: str = "auto"
    strictness: str = "balanced"
    session_id: Optional[str] = None

class FeedbackRequest(BaseModel):
    repo: str = "default"
    session_id: Optional[str] = None
    comment_id: str
    comment: Optional[str] = ""
    category: Optional[str] = "general"
    action: str  # "accepted" | "rejected"

class ProfileRequest(BaseModel):
    repo: str
    display_name: Optional[str] = ""
    strictness: str = "balanced"
    language: str = "python"
    standards: Optional[str] = ""

class UserSuggestionRequest(BaseModel):
    repo: str = "default"
    suggestion: str
# ---------------------------------------------------------------------------
# 🔥 CORE REVIEW ENDPOINT (Your Frontend Calls This!)
# ---------------------------------------------------------------------------
@app.post("/review", response_model=Dict[str, Any])
async def ai_review(request: ReviewRequest):
    """
    🔥 MAIN ENDPOINT: AI Review + Auto-Edit
    Returns: score, errors(RED), suggestions(YELLOW), fixed_code
    """
    requested_language = (request.language or "auto").lower()
    resolved_language = detect_language(request.code) if requested_language in {"auto", ""} else requested_language
    if resolved_language == "unknown":
        resolved_language = "python"

    print(f"🤖 Reviewing {len(request.code)} chars ({resolved_language}) [requested={requested_language}]")

    # 🧠 Pull Hindsight context BEFORE review so model uses memory
    hindsight_context = await recall_context(request.repo)
    suppressed = await get_suppressed_categories(request.repo)
    hindsight_context["suppressed_categories"] = suppressed

    # 🔥 Call the reviewer with memory context
    result = await api_review(
        code=request.code,
        language=resolved_language,
        strictness=request.strictness,
        hindsight_context=hindsight_context
    )
    session_id = request.session_id or f"s-{int(datetime.now().timestamp())}"
    _save_session(session_id, request.repo, result, request.code, hindsight_context)
    
    # 🔥 Frontend-ready response
    response = {
        "session_id": session_id,
        "repo": request.repo,
        "score": result["score"],
        "original_score": result["original_score"],
        "fixed_score": result["fixed_score"],
        
        # 🔥 VISUAL MARKERS
        "errors": result["errors"],           # 🔴 RED highlighting
        "suggestions": result["suggestions"], # 🟡 YELLOW highlighting  
        "praises": result["praises"],         # 🟢 Green positives
        
        "issues": result["issues"],           # All comments
        "fixed_code": result["fixed_code"],   # ✅ Auto-fixed version
        
        "requested_language": requested_language,
        "resolved_language": resolved_language,
        "detected_language": result["detected_language"],
        "files_reviewed": len(set(c["file"] for c in result["issues"])),
        "memory": hindsight_context
    }
    
    print(f"✅ Review complete: {result['score']}/100 ({len(result['errors'])} errors)")
    return response

# ---------------------------------------------------------------------------
# 🔥 FEEDBACK LEARNING (Accept/Reject)
# ---------------------------------------------------------------------------
@app.post("/feedback")
async def learn_feedback(request: FeedbackRequest):
    """AI learns from Accept/Reject decisions."""
    
    # 🔥 Persist to learning system
    if request.action not in {"accepted", "rejected"}:
        raise HTTPException(400, "action must be 'accepted' or 'rejected'")

    actionable_categories = {"bug", "security", "performance", "logic", "style", "test", "docs", "general"}
    if request.action == "accepted" and (request.category or "general") not in actionable_categories:
        raise HTTPException(400, "Only actionable issue categories can be accepted")

    await retain_feedback(
        repo=request.repo,
        session_id=request.session_id or "",
        category=request.category or "general",
        action=request.action
    )
    
    # 🔥 Save to database
    with get_db() as conn:
        conn.execute("""
            INSERT INTO feedback (repo, session_id, comment_id, comment, category, action, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            request.repo, request.session_id, request.comment_id,
            request.comment, request.category, request.action,
            datetime.now().isoformat()
        ))
        conn.commit()
    
    return {
        "status": "learned",
        "action": request.action,
        "message": f"AI learned: {request.action} '{request.category}' pattern"
    }

# ---------------------------------------------------------------------------
# 🔥 PROFILES (Per-Repo Memory)
# ---------------------------------------------------------------------------
@app.post("/profile")
async def save_profile(request: ProfileRequest):
    """Save developer/team preferences."""
    now = datetime.now().isoformat()
    
    with get_db() as conn:
        existing = conn.execute("SELECT created_at FROM profiles WHERE repo=?", (request.repo,)).fetchone()
        created_at = existing["created_at"] if existing else now

        conn.execute("""
            INSERT OR REPLACE INTO profiles 
            (repo, display_name, strictness, language, standards, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            request.repo, request.display_name, request.strictness,
            request.language, request.standards or "", created_at, now
        ))
        conn.commit()
    
    return {"status": "saved", "repo": request.repo}

@app.get("/profile/{repo}")
async def get_profile(repo: str):
    """Get repo-specific settings."""
    with get_db() as conn:
        row = conn.execute("SELECT * FROM profiles WHERE repo=?", (repo,)).fetchone()
        if not row:
            raise HTTPException(404, "Profile not found")
        return dict(row)

# ---------------------------------------------------------------------------
# 🔥 HISTORY & TRENDS
# ---------------------------------------------------------------------------
@app.get("/history/{repo}")
async def get_history(repo: str, limit: int = 20):
    """Past reviews for sidebar."""
    with get_db() as conn:
        rows = conn.execute("""
            SELECT id, title, language, score, created_at 
            FROM sessions 
            WHERE repo=? 
            ORDER BY created_at DESC 
            LIMIT ?
        """, (repo, limit)).fetchall()
    
    return {
        "sessions": [dict(row) for row in rows],
        "repo": repo
    }

@app.get("/trends/{repo}")
async def get_trends(repo: str, limit: int = 10):
    """Score trends for visualization."""
    with get_db() as conn:
        rows = conn.execute("""
            SELECT score, created_at, session_id 
            FROM score_history 
            WHERE repo=? 
            ORDER BY created_at DESC 
            LIMIT ?
        """, (repo, limit)).fetchall()
    
    scores = [row["score"] for row in rows]
    trend = "stable"
    delta = 0
    if len(scores) >= 2:
        delta = scores[0] - scores[-1]
        trend = "improving" if delta > 0 else "declining"
    
    return {
        "scores": [dict(row) for row in rows],
        "trend": trend,
        "delta": delta,
        "average": sum(scores) / len(scores) if scores else 0
    }

@app.get("/history/{repo}/{session_id}")
async def load_session(repo: str, session_id: str):
    """Reload complete past review."""
    with get_db() as conn:
        row = conn.execute("""
            SELECT * FROM sessions WHERE repo=? AND id=?
        """, (repo, session_id)).fetchone()

        if not row:
            raise HTTPException(404, "Session not found")

        data = dict(row)
        data["comments"] = json.loads(data.get("comments", "[]"))
        data["suppressed"] = json.loads(data.get("suppressed", "[]") or "[]")
        data["memory_snap"] = json.loads(data.get("memory_snap", "{}") or "{}")
        return data

@app.get("/recent/{repo}")
async def recent_sessions(repo: str, limit: int = 20):
    """Return recent reviewed code sessions for resend/restore UI."""
    with get_db() as conn:
        rows = conn.execute("""
            SELECT id, title, language, score, pr_id, fixed_code, created_at
            FROM sessions
            WHERE repo=?
            ORDER BY created_at DESC
            LIMIT ?
        """, (repo, limit)).fetchall()

    sessions = []
    for row in rows:
        item = dict(row)
        item["code"] = item.pop("pr_id", "") or ""
        sessions.append(item)

    return {"repo": repo, "sessions": sessions}

# ---------------------------------------------------------------------------
# 🔥 SUGGESTIONS (Custom Rules)
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# 🔥 LEARNING / HINDSIGHT MEMORY ENDPOINT (was missing — frontend calls this)
# ---------------------------------------------------------------------------
@app.get("/learning/{repo}")
async def get_learning(repo: str):
    """Return human-readable AI learning explanations for the memory panel."""
    explanations = await get_learning_explanation(repo)
    suppressed = await get_suppressed_categories(repo)
    context = await recall_context(repo)
    return {
        "repo": repo,
        "explanations": explanations,
        "suppressed_categories": suppressed,
        "suppressed_count": len(suppressed),
        "team_standards": context.get("team_standards", ""),
        "past_patterns": context.get("past_patterns", "")
    }

@app.post("/suggestions")
async def add_suggestion(request: UserSuggestionRequest):
    """Add custom AI guidance."""
    with get_db() as conn:
        conn.execute("""
            INSERT INTO suggestions (repo, suggestion, created_at)
            VALUES (?, ?, ?)
        """, (request.repo, request.suggestion, datetime.now().isoformat()))
        conn.commit()
    return {"status": "added"}

@app.get("/suggestions/{repo}")
async def list_suggestions(repo: str):
    """List custom suggestions."""
    with get_db() as conn:
        rows = conn.execute(
            "SELECT id, suggestion, created_at FROM suggestions WHERE repo=?",
            (repo,)
        ).fetchall()
    return {"suggestions": [dict(row) for row in rows]}

# ---------------------------------------------------------------------------
# 🔥 PRODUCTION HELPERS
# ---------------------------------------------------------------------------
def _save_session(session_id: str, repo: str, result: Dict, code: str, memory_snap: Dict[str, Any]):
    """Save complete review session."""
    with get_db() as conn:
        conn.execute("""
            INSERT OR REPLACE INTO sessions 
            (id, repo, title, language, score, original_score, fixed_score,
             errors, suggestions, fixed_code, comments, suppressed, memory_snap, pr_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            session_id, repo, "AI Review", result["detected_language"],
            result["score"], result["original_score"], result["fixed_score"],
            len(result["errors"]), len(result["suggestions"]),
            result["fixed_code"], json.dumps(result["issues"]),
            json.dumps(memory_snap.get("suppressed_categories", [])),
            json.dumps(memory_snap),
            code,
            datetime.now().isoformat()
        ))
        
        # Save score trend
        conn.execute("""
            INSERT INTO score_history (repo, score, session_id, created_at)
            VALUES (?, ?, ?, ?)
        """, (repo, result["score"], session_id, datetime.now().isoformat()))
        
        conn.commit()

# ---------------------------------------------------------------------------
# 🔥 HEALTH + DEMO
# ---------------------------------------------------------------------------
@app.get("/health")
async def health():
    """Production health check."""
    try:
        with get_db() as conn:
            conn.execute("SELECT 1")
        return {
            "status": "healthy",
            "database": str(DB_PATH),
            "ai_ready": bool(os.getenv("ANTHROPIC_API_KEY"))
        }
    except Exception as e:
        raise HTTPException(500, f"Health check failed: {e}")

@app.get("/demo-prs")
async def demo_prs():
    """Demo PRs for frontend testing."""
    return [
        {
            "id": "demo-sql-injection",
            "title": "🐛 Fix SQL injection in auth endpoint", 
            "author": "alice",
            "diff": """--- a/auth.py
+++ b/auth.py
@@ -1,5 +1,8 @@
 def login(username, password):
+    import logging
     print("Logging in...")
-    query = f"SELECT * FROM users WHERE name='{username}'"
+    query = "SELECT * FROM users WHERE name=?"
+    result = db.execute(query, (username,))
+    logging.info(f"Login attempt for {username}")
     return result == True
+    return result is not None"""
        },
        {
            "id": "demo-print-fix",
            "title": "🔧 Replace print statements with logging",
            "author": "bob", 
            "diff": """--- a/utils.py
+++ b/utils.py
@@ -1,3 +1,4 @@
 import sys
-print("Processing data...")
+import logging
+logging.info("Processing data...")"""
        }
    ]

if __name__ == "__main__":
    import uvicorn
    print("🚀 Starting CodeSight AI Server...")
    print("🔗 Frontend: http://localhost:5500")
    print("📖 Docs: http://localhost:8000/docs")
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=True)