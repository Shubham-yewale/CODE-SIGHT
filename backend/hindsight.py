"""
CodeSight Hindsight v2.0 — Production AI Memory System
🧠 SQLite-powered learning without external APIs
🔥 Tracks Accept/Reject → Adapts suggestions → Explains "why"
"""
import json
import sqlite3
from pathlib import Path
from collections import Counter, defaultdict
from typing import Dict, List, Any
from datetime import datetime, timedelta

DB_PATH = Path("codesight.db")

class Hindsight:
    """Production memory system — learns from feedback."""
    
    def __init__(self):
        self._init_db()
    
    def _get_db(self):
        """Production SQLite connection."""
        conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn
    
    def _init_db(self):
        """Initialize memory tables."""
        with self._get_db() as conn:
            conn.executescript("""
            -- 🧠 Feedback Memory (Accept/Reject decisions)
            CREATE TABLE IF NOT EXISTS feedback (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                repo       TEXT NOT NULL,
                session_id TEXT,
                timestamp  TEXT NOT NULL,
                category   TEXT NOT NULL,
                action     TEXT NOT NULL,  -- accepted|rejected
                confidence INTEGER DEFAULT 1
            );
            
            -- 🚫 Suppressed Categories (auto-learned)
            CREATE TABLE IF NOT EXISTS suppressed (
                repo      TEXT NOT NULL,
                category  TEXT NOT NULL,
                rejection_count INTEGER DEFAULT 1,
                last_seen TEXT NOT NULL,
                PRIMARY KEY (repo, category)
            );
            
            -- 💡 Team Standards (custom rules)
            CREATE TABLE IF NOT EXISTS standards (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                repo      TEXT NOT NULL,
                standard  TEXT NOT NULL,
                added_at  TEXT NOT NULL
            );
            
            -- Indexes
            CREATE INDEX IF NOT EXISTS idx_feedback_repo ON feedback(repo);
            CREATE INDEX IF NOT EXISTS idx_feedback_category ON feedback(repo, category);
            """)
            conn.commit()
    
    async def retain_feedback(self, repo: str, session_id: str, category: str, action: str) -> Dict:
        """
        AI learns: Accept → reinforce | Reject → suppress
        """
        timestamp = datetime.now().isoformat()
        
        with self._get_db() as conn:
            # Record feedback (compatible with legacy schemas: timestamp OR created_at)
            columns = [r["name"] for r in conn.execute("PRAGMA table_info(feedback)").fetchall()]
            if "timestamp" in columns:
                conn.execute("""
                    INSERT INTO feedback (repo, session_id, timestamp, category, action)
                    VALUES (?, ?, ?, ?, ?)
                """, (repo, session_id, timestamp, category, action))
            elif "created_at" in columns:
                conn.execute("""
                    INSERT INTO feedback (repo, session_id, created_at, category, action)
                    VALUES (?, ?, ?, ?, ?)
                """, (repo, session_id, timestamp, category, action))
            else:
                conn.execute("""
                    INSERT INTO feedback (repo, session_id, category, action)
                    VALUES (?, ?, ?, ?)
                """, (repo, session_id, category, action))
            
            # Update suppression tracking
            if action == "rejected":
                row = conn.execute("""
                    INSERT OR IGNORE INTO suppressed (repo, category, rejection_count, last_seen)
                    VALUES (?, ?, 0, ?)
                """, (repo, category, timestamp)).rowcount
                
                if row == 0:  # Existing
                    conn.execute("""
                        UPDATE suppressed 
                        SET rejection_count = rejection_count + 1, last_seen = ?
                        WHERE repo = ? AND category = ?
                    """, (timestamp, repo, category))
            
            conn.commit()
        
        return {
            "status": "learned",
            "repo": repo,
            "category": category,
            "action": action,
            "suppression_threshold": 2
        }
    
    async def get_suppressed_categories(self, repo: str) -> List[str]:
        """
        Returns categories to suppress (rejected 2+ times).
        """
        with self._get_db() as conn:
            rows = conn.execute("""
                SELECT category FROM suppressed 
                WHERE repo = ? AND rejection_count >= 2
            """, (repo,)).fetchall()
        
        return [row["category"] for row in rows]
    
    async def recall_context(self, repo: str) -> Dict[str, str]:
        """
        Returns AI context: standards + learned patterns.
        """
        # 🔥 Recent feedback patterns (last 30 days)
        cutoff = (datetime.now() - timedelta(days=30)).isoformat()
        
        with self._get_db() as conn:
            # Learned patterns (compatible with legacy schemas: timestamp OR created_at)
            columns = [r["name"] for r in conn.execute("PRAGMA table_info(feedback)").fetchall()]
            time_col = "timestamp" if "timestamp" in columns else ("created_at" if "created_at" in columns else None)

            if time_col:
                recent_feedback = conn.execute(f"""
                    SELECT category, action, COUNT(*) as count
                    FROM feedback 
                    WHERE repo = ? AND {time_col} > ?
                    GROUP BY category, action
                    ORDER BY count DESC
                    LIMIT 10
                """, (repo, cutoff)).fetchall()
            else:
                recent_feedback = conn.execute("""
                    SELECT category, action, COUNT(*) as count
                    FROM feedback 
                    WHERE repo = ?
                    GROUP BY category, action
                    ORDER BY count DESC
                    LIMIT 10
                """, (repo,)).fetchall()
            
            # Team standards
            standards = conn.execute("""
                SELECT standard FROM standards 
                WHERE repo = ?
                ORDER BY added_at DESC
                LIMIT 5
            """, (repo,)).fetchall()
        
        # 🔥 Build context string
        patterns = []
        for row in recent_feedback:
            patterns.append(
                f"{row['category']}: {row['action']} ({row['count']}x)"
            )
        
        standards_text = "\n".join(row["standard"] for row in standards)
        if not standards_text:
            standards_text = """
            CORE STANDARDS:
            - Security first: Validate inputs, use prepared statements
            - Performance: Avoid N+1 queries, prefer generators  
            - Style: Consistent naming, type hints, docstrings
            - Testing: All public functions have tests
            - Logging: logging.info/debug over print()
            """
        
        return {
            "team_standards": standards_text,
            "past_patterns": "Recent decisions:\n" + "\n".join(patterns),
            "suppressed_count": len(await self.get_suppressed_categories(repo))
        }
    
    async def store_team_standard(self, repo: str, standard: str) -> Dict:
        """Store custom team rule."""
        timestamp = datetime.now().isoformat()
        
        with self._get_db() as conn:
            conn.execute("""
                INSERT INTO standards (repo, standard, added_at)
                VALUES (?, ?, ?)
            """, (repo, standard, timestamp))
            conn.commit()
        
        return {"status": "stored", "standard": standard}
    
    async def get_learning_explanation(self, repo: str) -> List[Dict[str, str]]:
        """
        🔥 Human-readable learning summary for UI.
        """
        cutoff = (datetime.now() - timedelta(days=30)).isoformat()
        
        with self._get_db() as conn:
            # Suppressed categories
            suppressed = conn.execute("""
                SELECT category, rejection_count 
                FROM suppressed 
                WHERE repo = ? AND rejection_count >= 2
            """, (repo,)).fetchall()
            
            # Category stats (compatible with legacy schemas: timestamp OR created_at)
            columns = [r["name"] for r in conn.execute("PRAGMA table_info(feedback)").fetchall()]
            time_col = "timestamp" if "timestamp" in columns else ("created_at" if "created_at" in columns else None)

            if time_col:
                stats = conn.execute(f"""
                    SELECT category, action, COUNT(*) as count
                    FROM feedback 
                    WHERE repo = ? AND {time_col} > ?
                    GROUP BY category, action
                    ORDER BY count DESC
                """, (repo, cutoff)).fetchall()
            else:
                stats = conn.execute("""
                    SELECT category, action, COUNT(*) as count
                    FROM feedback 
                    WHERE repo = ?
                    GROUP BY category, action
                    ORDER BY count DESC
                """, (repo,)).fetchall()
        
        explanations = []
        
        # 🔥 Suppressed patterns
        for row in suppressed:
            explanations.append({
                "type": "suppressed",
                "text": f"🚫 Suppressed '{row['category']}' ({row['rejection_count']} rejections)",
                "reason": "Consistently rejected by team"
            })
        
        # 🔥 Reinforced patterns  
        cat_stats = defaultdict(lambda: {"accepted": 0, "rejected": 0})
        for row in stats:
            cat_stats[row["category"]][row["action"]] = row["count"]
        
        for category, counts in cat_stats.items():
            accepted = counts["accepted"]
            rejected = counts["rejected"]
            
            if accepted > rejected and accepted >= 2:
                explanations.append({
                    "type": "reinforced", 
                    "text": f"✅ Prioritizing '{category}' ({accepted} accepts)",
                    "reason": "Frequently accepted by team"
                })
            elif rejected > accepted and rejected >= 2 and category not in [r["category"] for r in suppressed]:
                explanations.append({
                    "type": "reducing",
                    "text": f"🔄 Reducing '{category}' ({rejected} rejections)", 
                    "reason": "Frequently rejected, approaching suppression"
                })
        
        if not explanations:
            explanations.append({
                "type": "none",
                "text": "🧠 No learning patterns yet",
                "reason": "Accept/reject suggestions to train me!"
            })
        
        return explanations[:8]  # UI limit

# 🔥 PRODUCTION EXPORTS (FastAPI imports these)
hindsight = Hindsight()

retain_feedback = hindsight.retain_feedback
get_suppressed_categories = hindsight.get_suppressed_categories
recall_context = hindsight.recall_context
store_team_standard = hindsight.store_team_standard
get_learning_explanation = hindsight.get_learning_explanation
record_rejection_pattern = lambda repo, cat: hindsight.retain_feedback(repo, None, cat, "rejected")

# 🔥 TEST
async def test_hindsight():
    """Test memory system."""
    await retain_feedback("test", "s1", "security", "accepted")
    await retain_feedback("test", "s1", "style", "rejected")
    await retain_feedback("test", "s1", "style", "rejected")
    
    context = await recall_context("test")
    suppressed = await get_suppressed_categories("test")
    explanation = await get_learning_explanation("test")
    
    print("Context:", context["past_patterns"])
    print("Suppressed:", suppressed)
    print("Explanation:", json.dumps(explanation, indent=2))
    
    assert "style" in suppressed
    print("✅ Hindsight PASSED!")

if __name__ == "__main__":
    import asyncio
    asyncio.run(test_hindsight())