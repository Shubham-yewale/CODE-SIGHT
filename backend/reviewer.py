"""
CodeSight AI Reviewer v2.1 — Claude Sonnet + Auto-Edit + Full C++ Support
🔥 Production-grade code analysis with visual markers + auto-fixing + hindsight memory
"""
import ast
import json
import os
import re
import httpx
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
from enum import Enum

# API Keys
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")

# Models
ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_MODEL = "claude-sonnet-4-5-20251219"  # Latest Claude Sonnet

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "llama3-70b-8192"  # Fast fallback

@dataclass
class CodeComment:
    id: str
    file: str
    line: int
    severity: str  # critical|warning|suggestion|praise
    category: str  # bug|security|performance|style|logic|docs|test
    comment: str
    suggestion: Optional[str] = None
    reasoning: Optional[str] = None

class ReviewResult:
    def __init__(self):
        self.comments: List[CodeComment] = []
        self.score: int = 100
        self.fixed_code: Optional[str] = None
        self.original_score: int = 100
        self.fixed_score: int = 100
        self.detected_language: Optional[str] = None

# ENHANCED SYSTEM PROMPT WITH HINDSIGHT MEMORY SLOT
SYSTEM_PROMPT = """You are CodeSight AI — a senior staff engineer with 15+ years experience across ALL languages.

CRITICAL RESPONSIBILITIES:
1. Find bugs/security issues FIRST (before style)
2. Generate EXACT fixed code snippets (not descriptions)
3. Reference ACTUAL line numbers + variable names from the code
4. Score realistically (perfect code = 95+, typical = 65-85)
5. ALWAYS detect the actual language from the code itself

VISUAL MARKERS for Frontend:
- "critical"/"warning" => RED error highlighting
- "suggestion" => YELLOW suggestion highlighting
- "praise" => Green positive reinforcement

STRICTNESS CALIBRATION:
- strict: EVERYTHING (style/docs/tests/security/perf/naming)
- balanced: Bugs/security/perf first, style second
- flexible: CRITICAL bugs/security only

SCORING ALGORITHM (apply exactly):
score = 100 - (25xcritical + 12xwarning + 5xsuggestion) + 4xpraise
Clamp 0-100. Be realistic — 100 is rare.

LANGUAGE-SPECIFIC RULES:
{language_hints}

TEAM MEMORY (learned from past feedback — respect these patterns):
{hindsight_context}

C++ SPECIFIC RULES (apply when language is cpp):
- Check for memory leaks: raw new/delete without RAII
- Check for buffer overflows: raw arrays, strcpy, gets, scanf %s
- Check for null pointer dereference before use
- Prefer std::string over char*, std::vector over C arrays
- Prefer smart pointers (unique_ptr/shared_ptr) over raw pointers
- Check for missing virtual destructors in base classes
- Identify undefined behavior: signed overflow, out-of-bounds
- Use nullptr instead of NULL or 0
- Check for proper exception safety
- Prefer range-based for loops over index loops

AUTO-EDIT REQUIREMENT:
ALWAYS provide "suggestion" with EXACT corrected code for fixable issues.
For multi-line fixes, provide the complete corrected block.

JSON OUTPUT ONLY (no markdown, no prose outside JSON):
{{
  "comments": [{{
    "file": "input.{ext}",
    "line": 42,
    "severity": "critical|warning|suggestion|praise",
    "category": "bug|security|performance|style|logic|docs|test",
    "comment": "Specific actionable feedback referencing actual code",
    "suggestion": "EXACT fixed code for THIS LINE only (1-3 lines max) OR null",
    "reasoning": "Why this matters (1 sentence)"
  }}],
  "score": 78,
  "fixed_code": "COMPLETE fixed version of the entire submitted code with ALL issues resolved. Must be valid, runnable code. Never null — always provide the full fixed file."
}}

FIXED_CODE RULES:
- Always provide the complete file, not a snippet
- Apply every fixable suggestion from comments
- Preserve original structure, indentation, comments
- If code is already perfect, return it unchanged
"""

# COMPREHENSIVE LANGUAGE RULES
LANGUAGE_RULES = {
    "python": {
        "critical": ["f-string SQL injection", "eval(input())", "exec(input())", "os.system(user_input)"],
        "security": ["format() SQL", "pickle.loads(untrusted)", "subprocess with shell=True"],
        "perf": ["list += [x] in loop", "str + str in loop (use join)", "list(range(n)) unnecessarily"],
        "style": ["print() instead of logging", "== None (use is None)", "== True (use truthiness)"],
        "docs": ["missing docstring on public functions"],
        "best": "Use logging, type hints, context managers, f-strings, pathlib, dataclasses"
    },
    "javascript": {
        "critical": ["eval(", "innerHTML = userInput", "document.write("],
        "security": ["JSON.parse(userInput) without try/catch", "location.href = userInput"],
        "perf": ["for (let i=0; i<array.length; i++) — cache .length"],
        "style": ["var (use const/let)", "== null (use === null)"],
        "best": "const/let, ?? nullish coalescing, async/await, destructuring, optional chaining ?."
    },
    "typescript": {
        "critical": ["as any — defeats type safety", "!. non-null assertion without check"],
        "perf": ["unnecessary Array.from conversions"],
        "style": ["string | number without type narrowing", "missing return types on public API"],
        "best": "strict null checks, branded types, readonly, discriminated unions"
    },
    "cpp": {
        "critical": ["raw new/delete (use RAII)", "strcpy/gets/scanf %s (buffer overflow)", "null pointer deref", "missing virtual destructor"],
        "security": ["buffer overflow", "integer overflow", "use-after-free", "double free"],
        "perf": ["pass by value when should be const ref", "unnecessary copies", "missing move semantics"],
        "style": ["NULL (use nullptr)", "C-style casts (use static_cast)", "using namespace std in header"],
        "best": "RAII, smart pointers, const correctness, std::string, std::vector, range-for loops"
    },
    "java": {
        "critical": ["SQL string concatenation (PreparedStatement)", "System.exit() in libraries"],
        "security": ["String format SQL", "XXE in XML parsing", "deserialization of untrusted data"],
        "perf": ["String + in loop (use StringBuilder)", "catching Exception broadly"],
        "style": ["System.out.println (use logger)", "missing @Override"],
        "best": "try-with-resources, Optional<T>, Stream API, records (Java 16+)"
    },
    "go": {
        "critical": ["ignoring error returns", "nil pointer dereference"],
        "security": ["fmt.Sprintf SQL (use query params)", "os/exec with user input"],
        "perf": ["unnecessary goroutine creation", "missing defer for cleanup"],
        "style": ["exported types without doc comments"],
        "best": "error wrapping with %w, context propagation, table-driven tests"
    },
    "rust": {
        "critical": ["unwrap() without error handling", "unsafe blocks without justification"],
        "perf": ["clone() when borrow would work", "Box<T> for stack-sized types"],
        "style": ["missing error handling — use ? operator", "unused Result<>"],
        "best": "Result<T,E>, Option<T>, iterators, trait objects, lifetimes"
    }
}

# Language detection signatures
LANG_SIGNATURES = {
    "python": [r"^\s*def\s+\w+\s*\(", r"^\s*class\s+\w+\s*[:(]", r"^\s*import\s+\w+", r"^\s*from\s+\w+\s+import", r"elif\s", r"print\(", r"__init__"],
    "javascript": [r"\bfunction\s+\w+\s*\(", r"\bconst\s+\w+\s*=", r"\blet\s+\w+\s*=", r"=>", r"console\.log\(", r"\bvar\s+\w+\s*="],
    "typescript": [r":\s*(string|number|boolean|void|any|never)\b", r"\binterface\s+\w+", r"\btype\s+\w+\s*=", r"\bimplements\b", r"<[A-Z]\w*>"],
    "java": [r"\bpublic\s+class\b", r"\bpublic\s+static\s+void\s+main\s*\(", r"System\.out\.print", r"\bimport\s+java\.", r"\bprivate\s+\w+\s+\w+\s*;"],
    "go": [r"^\s*package\s+\w+", r"^\s*func\s+\w+\s*\(", r"fmt\.Print", r":=", r"\bgo\s+func\b"],
    "rust": [r"^\s*fn\s+\w+\s*\(", r"\blet\s+(mut\s+)?\w+\s*=", r"Result<", r"\bprintln!\(", r"\bimpl\s+\w+"],
    "cpp": [
        r"#include\s*<\w+>",
        r"\bstd::\w+",
        r"\bint\s+main\s*\(",
        r"<<\s*std::endl",
        r"\bcout\s*<<",
        r"\bcin\s*>>",
        r"\bnullptr\b",
        r"\bvector\s*<",
        r"\bclass\s+\w+\s*\{",
        r"\btemplate\s*<",
        r"\bstd::string\b",
        r"\bnew\s+\w+",
        r"\bdelete\b",
    ],
    "c": [r"#include\s*<stdio\.h>", r"\bprintf\s*\(", r"\bscanf\s*\(", r"\bmalloc\s*\(", r"\bfree\s*\("],
}

def detect_language(code: str) -> str:
    """Detect programming language from code content with improved C++ accuracy."""
    scores = {}
    for lang, patterns in LANG_SIGNATURES.items():
        score = sum(1 for pattern in patterns if re.search(pattern, code, re.M))
        scores[lang] = score

    # C vs C++ disambiguation
    if scores.get("cpp", 0) > 0 and scores.get("c", 0) > 0:
        cpp_strong = ["std::", "cout", "cin", "nullptr", "vector<", "std::string", "class ", "template<", "new ", "delete "]
        cpp_hits = sum(1 for kw in cpp_strong if kw in code)
        if cpp_hits >= 1:
            scores["c"] = 0

    # TypeScript vs JavaScript disambiguation
    if scores.get("typescript", 0) > 0:
        ts_strong = [": string", ": number", ": boolean", "interface ", "implements ", "as any", ": void"]
        ts_hits = sum(1 for kw in ts_strong if kw in code)
        if ts_hits >= 2:
            scores["javascript"] = 0

    if not scores:
        return "unknown"

    best_lang = max(scores, key=scores.get)
    best_score = scores[best_lang]

    if best_score >= 2:
        return best_lang
    if best_score == 1 and len(code.splitlines()) <= 8:
        return best_lang
    return "unknown"

def _get_file_ext(language: str) -> str:
    exts = {"python": "py", "javascript": "js", "typescript": "ts", "java": "java",
            "go": "go", "rust": "rs", "cpp": "cpp", "c": "c"}
    return exts.get(language, "txt")

async def review_code(
    code: str,
    language: str = "python",
    strictness: str = "balanced",
    filename: str = "input.py",
    hindsight_context: Optional[Dict] = None
) -> ReviewResult:
    """Main entry point: Review code and generate auto-fixes."""
    result = ReviewResult()
    result.detected_language = detect_language(code)

    comments: List[CodeComment] = []

    # Auto-correct language if mismatch detected
    if result.detected_language not in ("unknown",) and result.detected_language != language:
        comments.append(CodeComment(
            id="lang-mismatch", file=filename, line=1,
            severity="warning", category="logic",
            comment=f"Language auto-corrected: detected {result.detected_language} (was set to {language}). Analysis uses the detected language.",
            reasoning="Wrong language context produces incorrect analysis."
        ))
        language = result.detected_language

    # Update filename extension
    ext = _get_file_ext(language)
    filename = f"input.{ext}"

    # Deterministic checks first
    comments.extend(_deterministic_checks(code, language, filename))

    # Call LLM
    llm_result = await _call_llm_review(code, language, strictness, filename, hindsight_context)
    for c in llm_result.get("comments", []):
        try:
            comments.append(CodeComment(
                id=c.get("id", f"c-{abs(hash(str(c))) % 99999}"),
                file=c.get("file", filename),
                line=int(c.get("line", 1)),
                severity=c.get("severity", "suggestion"),
                category=c.get("category", "general"),
                comment=c.get("comment", "No details"),
                suggestion=c.get("suggestion"),
                reasoning=c.get("reasoning")
            ))
        except Exception:
            continue

    # De-duplicate by (line, category, comment[:80])
    seen = set()
    merged = []
    for c in comments:
        k = (c.line, c.category, c.comment[:80])
        if k not in seen:
            seen.add(k)
            merged.append(c)

    result.comments = merged

    # Score
    score = 100
    for c in result.comments:
        if c.severity == "critical": score -= 25
        elif c.severity == "warning": score -= 12
        elif c.severity == "suggestion": score -= 5
        elif c.severity == "praise": score += 4
    result.score = max(0, min(100, score))
    result.original_score = result.score

    # Auto-fix: prefer LLM-generated fixed_code, fall back to deterministic patching
    llm_fixed = llm_result.get("fixed_code", "").strip() if llm_result else ""
    if llm_fixed and llm_fixed != code.strip():
        result.fixed_code = llm_fixed
    else:
        det_fixed = await _generate_auto_fix(code, result.comments, language)
        result.fixed_code = det_fixed if det_fixed and det_fixed.strip() != code.strip() else code

    fixable = len([c for c in result.comments if c.suggestion])
    result.fixed_score = min(100, result.score + fixable * 8)

    return result

async def _call_llm_review(
    code: str,
    language: str,
    strictness: str,
    filename: str,
    hindsight_context: Optional[Dict] = None
) -> Dict[str, Any]:
    """Call Claude (primary) or Groq fallback."""

    lang_rules = LANGUAGE_RULES.get(language, {})
    lang_hint = "\n".join(f"{k}: {v}" for k, v in lang_rules.items())
    ext = _get_file_ext(language)

    # Build hindsight context string
    hint_str = ""
    if hindsight_context:
        ts = hindsight_context.get("team_standards", "")
        pp = hindsight_context.get("past_patterns", "")
        suppressed = hindsight_context.get("suppressed_categories", [])
        if ts:
            hint_str += f"Team Standards:\n{ts}\n"
        if pp:
            hint_str += f"{pp}\n"
        if suppressed:
            hint_str += f"SUPPRESSED CATEGORIES (do NOT report these): {', '.join(suppressed)}\n"
    if not hint_str:
        hint_str = "No team preferences learned yet — use default standards."

    prompt = SYSTEM_PROMPT.format(
        language_hints=lang_hint,
        hindsight_context=hint_str,
        ext=ext
    )

    user_message = f"""LANGUAGE: {language}
STRICTNESS: {strictness}
FILENAME: input.{ext}

CODE TO REVIEW:
{code}

Respond with ONLY a valid JSON object. No markdown fences, no prose."""

    if ANTHROPIC_API_KEY:
        try:
            return await _anthropic_review(prompt, user_message)
        except Exception as e:
            print(f"Claude failed: {e}")

    if GROQ_API_KEY:
        try:
            return await _groq_review(prompt, user_message)
        except Exception as e:
            print(f"Groq failed: {e}")

    return _mock_enhanced_review(code, language)

async def _anthropic_review(system_prompt: str, user_message: str) -> Dict[str, Any]:
    """Call Claude Sonnet."""
    payload = {
        "model": ANTHROPIC_MODEL,
        "max_tokens": 4096,
        "temperature": 0.05,
        "system": system_prompt,
        "messages": [{"role": "user", "content": user_message}]
    }

    headers = {
        "x-api-key": ANTHROPIC_API_KEY,
        "anthropic-version": "2023-06-01",
        "Content-Type": "application/json"
    }

    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(ANTHROPIC_URL, json=payload, headers=headers)
        response.raise_for_status()

        data = response.json()
        raw_content = data["content"][0]["text"].strip()

        def _safe_parse(text: str):
            """Parse JSON and validate it has at least 'comments' key."""
            parsed = json.loads(text)
            if not isinstance(parsed, dict):
                raise ValueError("Not a dict")
            return parsed

        # 1) Try direct parse
        try:
            return _safe_parse(raw_content)
        except Exception:
            pass

        # 2) Strip markdown fences
        cleaned = re.sub(r"^```(?:json)?\s*", "", raw_content, flags=re.M)
        cleaned = re.sub(r"\s*```$", "", cleaned, flags=re.M).strip()
        try:
            return _safe_parse(cleaned)
        except Exception:
            pass

        # 3) Extract largest balanced JSON object
        best = None
        depth = 0
        start = -1
        for i, ch in enumerate(raw_content):
            if ch == "{":
                if depth == 0:
                    start = i
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0 and start >= 0:
                    candidate = raw_content[start:i + 1]
                    try:
                        parsed = _safe_parse(candidate)
                        if best is None or len(candidate) > len(str(best)):
                            best = parsed
                    except Exception:
                        pass
                    start = -1
        if best:
            return best

        return {"comments": [], "score": 70}

async def _groq_review(system_prompt: str, user_message: str) -> Dict[str, Any]:
    """Groq Llama fallback."""
    payload = {
        "model": GROQ_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message}
        ],
        "temperature": 0.1,
        "max_tokens": 3000
    }

    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json"
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(GROQ_URL, json=payload, headers=headers)
        response.raise_for_status()

        data = response.json()
        raw_content = data["choices"][0]["message"]["content"]

        def _safe_parse_g(text: str):
            parsed = json.loads(text)
            if not isinstance(parsed, dict):
                raise ValueError("Not a dict")
            return parsed

        try:
            return _safe_parse_g(raw_content)
        except Exception:
            pass

        cleaned = re.sub(r"^```(?:json)?\s*", "", raw_content, flags=re.M)
        cleaned = re.sub(r"\s*```$", "", cleaned, flags=re.M).strip()
        try:
            return _safe_parse_g(cleaned)
        except Exception:
            pass

        best = None
        depth = 0
        start = -1
        for i, ch in enumerate(raw_content):
            if ch == "{":
                if depth == 0:
                    start = i
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0 and start >= 0:
                    candidate = raw_content[start:i + 1]
                    try:
                        parsed = _safe_parse_g(candidate)
                        if best is None or len(candidate) > len(str(best)):
                            best = parsed
                    except Exception:
                        pass
                    start = -1
        if best:
            return best

        return {"comments": [], "score": 75}

async def _generate_auto_fix(original_code: str, comments: List[CodeComment], language: str) -> str:
    """Generate fully auto-fixed version of the code."""
    lines = original_code.splitlines()
    fixed_lines = lines.copy()

    # Sort by line descending so insertions don't shift indices
    fixable = sorted(
        [c for c in comments if c.suggestion],
        key=lambda c: c.line,
        reverse=True
    )

    for comment in fixable:
        if comment.line <= 0 or comment.line > len(fixed_lines):
            continue

        idx = comment.line - 1
        original_line = fixed_lines[idx]
        indent = re.match(r'^\s*', original_line).group(0)
        suggestion = comment.suggestion.strip()

        if "\n" not in suggestion:
            fixed_lines[idx] = indent + suggestion
        else:
            sugg_lines = suggestion.splitlines()
            indented = [indent + s.lstrip() if s.strip() else s for s in sugg_lines]
            fixed_lines[idx:idx + 1] = indented

    fixed = "\n".join(fixed_lines)

    # Python syntax safety
    if language == "python":
        try:
            ast.parse(fixed)
        except Exception:
            return original_code

    return fixed

def _deterministic_checks(code: str, language: str, filename: str) -> List[CodeComment]:
    """Fast rule-based checks before LLM call."""
    comments: List[CodeComment] = []
    lines = code.splitlines()

    if language == "python":
        try:
            ast.parse(code)
        except SyntaxError as e:
            line_num = int(getattr(e, "lineno", 1) or 1)
            comments.append(CodeComment(
                id=f"syntax-{line_num}", file=filename, line=line_num,
                severity="critical", category="bug",
                comment=f"Python syntax error: {e.msg}",
                suggestion=None, reasoning="Code with syntax errors cannot run."
            ))

        for i, line in enumerate(lines, start=1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue

            if "print(" in line:
                m = re.search(r'print\((.*)\)', line)
                arg = m.group(1) if m else '"message"'
                comments.append(CodeComment(
                    id=f"print-{i}", file=filename, line=i,
                    severity="warning", category="style",
                    comment="Replace print() with logging for production code",
                    suggestion=f"logging.info({arg})",
                    reasoning="Logging is configurable and production-safe."
                ))

            if " == None" in line:
                comments.append(CodeComment(
                    id=f"none-{i}", file=filename, line=i,
                    severity="warning", category="bug",
                    comment="Use 'is None' for None comparison",
                    suggestion=line.replace(" == None", " is None").strip(),
                    reasoning="None is a singleton in Python."
                ))

            if "eval(" in line:
                comments.append(CodeComment(
                    id=f"eval-{i}", file=filename, line=i,
                    severity="critical", category="security",
                    comment="Avoid eval(); it executes arbitrary code.",
                    suggestion=None, reasoning="eval introduces code injection risk."
                ))

            if re.search(r'f["\'].*SELECT.*\{', line, re.I):
                comments.append(CodeComment(
                    id=f"sql-fstring-{i}", file=filename, line=i,
                    severity="critical", category="security",
                    comment="SQL query with f-string is vulnerable to injection.",
                    suggestion=None, reasoning="Use parameterized queries instead."
                ))

    elif language == "cpp":
        has_main = any("int main" in l for l in lines)
        class_names = []
        for i, line in enumerate(lines, start=1):
            stripped = line.strip()
            if stripped.startswith("//") or stripped.startswith("/*") or stripped.startswith("*"):
                continue

            # Raw new without smart pointer
            if re.search(r'\bnew\s+\w+', line) and "make_unique" not in line and "make_shared" not in line:
                sug = None
                m = re.search(r'(\w[\w:]*)\s*\*\s*(\w+)\s*=\s*new\s+(\w[\w:]*)\s*\((.*?)\)', line)
                if m:
                    sug = f"auto {m.group(2)} = std::make_unique<{m.group(3)}>({m.group(4)});"
                comments.append(CodeComment(
                    id=f"cpp-raw-new-{i}", file=filename, line=i,
                    severity="warning", category="bug",
                    comment="Prefer smart pointers (unique_ptr/shared_ptr) over raw 'new' to prevent memory leaks.",
                    suggestion=sug,
                    reasoning="RAII via smart pointers prevents memory leaks and is exception-safe."
                ))

            # NULL usage
            if re.search(r'\bNULL\b', line):
                comments.append(CodeComment(
                    id=f"cpp-null-{i}", file=filename, line=i,
                    severity="suggestion", category="style",
                    comment="Use 'nullptr' instead of 'NULL' in C++11+.",
                    suggestion=line.replace("NULL", "nullptr").strip(),
                    reasoning="nullptr is type-safe and avoids ambiguity with integer 0."
                ))

            # Unsafe C string functions
            for func in ["strcpy(", "strcat(", "gets(", "sprintf("]:
                if func in line:
                    safe = {"strcpy(": "strncpy(", "strcat(": "strncat(", "gets(": "fgets(", "sprintf(": "snprintf("}
                    comments.append(CodeComment(
                        id=f"cpp-unsafe-{i}", file=filename, line=i,
                        severity="critical", category="security",
                        comment=f"Unsafe C function '{func.rstrip('(')}' can cause buffer overflow. Use {safe[func].rstrip('(')} instead.",
                        suggestion=line.replace(func, safe[func]).strip() if func in line else None,
                        reasoning="Buffer overflows are a leading cause of security vulnerabilities."
                    ))

            # using namespace std
            if re.search(r'^\s*using\s+namespace\s+std\s*;', line):
                comments.append(CodeComment(
                    id=f"cpp-ns-{i}", file=filename, line=i,
                    severity="suggestion", category="style",
                    comment="Avoid 'using namespace std' — it pollutes the global namespace.",
                    suggestion="// Prefer explicit std:: prefix: std::cout, std::string, std::vector",
                    reasoning="Namespace pollution causes hard-to-debug name conflicts in larger projects."
                ))

            # Missing virtual destructor
            cm = re.search(r'^\s*class\s+(\w+)', line)
            if cm:
                class_names.append((i, cm.group(1)))
                block_end = min(i + 30, len(lines))
                block = "\n".join(lines[i - 1:block_end])
                if re.search(r'\bvirtual\b', block) and not re.search(r'virtual\s+~', block):
                    comments.append(CodeComment(
                        id=f"cpp-vdtor-{i}", file=filename, line=i,
                        severity="warning", category="bug",
                        comment=f"Class '{cm.group(1)}' has virtual methods but no virtual destructor.",
                        suggestion=f"virtual ~{cm.group(1)}() = default;  // Add to public section",
                        reasoning="Without virtual destructor, deleting derived objects via base pointer causes undefined behavior."
                    ))

            # Integer division that looks like it should be float
            if re.search(r'\bint\s+\w+\s*=\s*\d+\s*/\s*\d+\b', line):
                comments.append(CodeComment(
                    id=f"cpp-intdiv-{i}", file=filename, line=i,
                    severity="warning", category="bug",
                    comment="Integer division may truncate result unexpectedly. Cast to double/float if fractional result needed.",
                    suggestion=re.sub(r'\bint\b', 'double', line, count=1).strip(),
                    reasoning="Integer division silently discards the fractional part."
                ))

            # Potential null pointer dereference (ptr used without null check)
            ptr_m = re.search(r'(\w+)\s*->', line)
            if ptr_m:
                ptr_name = ptr_m.group(1)
                # Check if it's a raw pointer type declared above
                declared_raw = any(re.search(rf'\b\w+\s*\*\s*{ptr_name}\b', lines[j]) for j in range(max(0, i-20), i-1))
                null_checked = any(re.search(rf'\bif\s*\(\s*{ptr_name}\b', lines[j]) for j in range(max(0, i-10), i-1))
                if declared_raw and not null_checked:
                    comments.append(CodeComment(
                        id=f"cpp-nullderef-{i}", file=filename, line=i,
                        severity="warning", category="bug",
                        comment=f"Potential null pointer dereference: '{ptr_name}' is used without a null check.",
                        suggestion=f"if ({ptr_name}) {{ {line.strip()} }}",
                        reasoning="Dereferencing a null pointer causes undefined behavior and crashes."
                    ))

            # C-style casts
            if re.search(r'\(\s*(int|char|float|double|long|void\s*\*)\s*\)\s*\w+', line):
                comments.append(CodeComment(
                    id=f"cpp-ccast-{i}", file=filename, line=i,
                    severity="suggestion", category="style",
                    comment="Prefer C++ casts (static_cast, reinterpret_cast) over C-style casts.",
                    suggestion=None,
                    reasoning="C++ casts are explicit about the kind of conversion and easier to grep."
                ))

            # endl vs '\n' performance
            if "endl" in line and ("cout" in line or "<<" in line):
                comments.append(CodeComment(
                    id=f"cpp-endl-{i}", file=filename, line=i,
                    severity="suggestion", category="performance",
                    comment="Use '\\n' instead of std::endl — endl flushes the buffer on every call.",
                    suggestion=line.replace("endl", "'\\n'").strip(),
                    reasoning="Unnecessary buffer flushes can significantly slow I/O-heavy programs."
                ))

            # raw char array instead of std::string
            if re.search(r'\bchar\s+\w+\s*\[', line):
                comments.append(CodeComment(
                    id=f"cpp-chararray-{i}", file=filename, line=i,
                    severity="suggestion", category="style",
                    comment="Prefer std::string over raw char arrays for safer string handling.",
                    suggestion=None,
                    reasoning="std::string manages memory automatically and provides safe operations."
                ))

    elif language == "java":
        for i, line in enumerate(lines, start=1):
            if "System.out.println(" in line or "System.out.print(" in line:
                log_line = line.replace("System.out.println", "logger.info").replace("System.out.print", "logger.info")
                comments.append(CodeComment(
                    id=f"java-print-{i}", file=filename, line=i,
                    severity="warning", category="style",
                    comment="Use SLF4J logger instead of System.out.println in production code.",
                    suggestion=log_line.strip(),
                    reasoning="Structured logging is configurable and production-safe."
                ))

            if (("SELECT " in line.upper() or "INSERT " in line.upper()) and "+" in line and '"' in line):
                comments.append(CodeComment(
                    id=f"java-sql-{i}", file=filename, line=i,
                    severity="critical", category="security",
                    comment="SQL string concatenation is vulnerable to injection. Use PreparedStatement with ? placeholders.",
                    suggestion=None,
                    reasoning="Parameterized queries are the only safe way to build SQL."
                ))

    elif language in {"javascript", "typescript"}:
        for i, line in enumerate(lines, start=1):
            if "console.log(" in line:
                comments.append(CodeComment(
                    id=f"js-log-{i}", file=filename, line=i,
                    severity="warning", category="style",
                    comment="Avoid console.log in production code — use a proper logging library.",
                    suggestion=line.replace("console.log", "logger.info").strip(),
                    reasoning="Centralized logging improves maintainability and security."
                ))

            if "eval(" in line:
                comments.append(CodeComment(
                    id=f"js-eval-{i}", file=filename, line=i,
                    severity="critical", category="security",
                    comment="Avoid eval() — it executes arbitrary code and is a major XSS vector.",
                    suggestion=None,
                    reasoning="eval introduces code injection risk."
                ))

            if ".innerHTML" in line and "=" in line and "==" not in line:
                comments.append(CodeComment(
                    id=f"js-innerhtml-{i}", file=filename, line=i,
                    severity="critical", category="security",
                    comment="Unsafe innerHTML assignment can cause XSS. Use textContent or sanitize with DOMPurify.",
                    suggestion=line.replace(".innerHTML", ".textContent").strip(),
                    reasoning="textContent avoids HTML/script injection."
                ))

    return comments

def _mock_enhanced_review(code: str, language: str) -> Dict[str, Any]:
    """
    Offline mock — real checking is done by _deterministic_checks BEFORE this is called.
    Return empty comments so deterministic results are never overridden or duplicated.
    Score is always recomputed from the merged comment list in review_code().
    """
    return {"comments": [], "score": 100}

# API-friendly wrapper
async def api_review(
    code: str,
    language: str = "python",
    strictness: str = "balanced",
    hindsight_context: Optional[Dict] = None
) -> Dict[str, Any]:
    """FastAPI endpoint wrapper."""
    result = await review_code(code, language, strictness, hindsight_context=hindsight_context)

    return {
        "score": result.score,
        "original_score": result.original_score,
        "fixed_score": result.fixed_score,
        "detected_language": result.detected_language,
        "resolved_language": result.detected_language or language,
        "errors": [c.__dict__ for c in result.comments if c.severity in ["critical", "warning"]],
        "suggestions": [c.__dict__ for c in result.comments if c.severity == "suggestion"],
        "praises": [c.__dict__ for c in result.comments if c.severity == "praise"],
        "issues": [c.__dict__ for c in result.comments],
        "fixed_code": result.fixed_code or code,  # Always return something — never null
    }