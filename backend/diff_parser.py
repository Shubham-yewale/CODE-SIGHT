
"""
CodeSight Diff Parser v2.0
"""
import json
import re
from typing import List, Dict, Any, Optional, Tuple  # ← FIXED!
from dataclasses import dataclass
from enum import Enum

class LineType(Enum):
    CONTEXT = "ctx"
    ADDITION = "add" 
    DELETION = "del"
    HUNK = "hunk"
    FILE_HEADER = "header"

@dataclass
class DiffLine:
    """Single parsed diff line for frontend highlighting."""
    type: LineType
    line_number: int      # Visual gutter number
    content: str          # Actual code/error text
    old_line: Optional[int] = None
    new_line: Optional[int] = None

@dataclass  
class DiffHunk:
    """Hunk with exact line mapping."""
    start_old: int
    start_new: int
    size_old: int
    size_new: int
    lines: List[DiffLine]

@dataclass
class DiffFile:
    """Complete file chunk for AI review."""
    filename: str
    hunks: List[DiffHunk]
    additions: int
    deletions: int
    total_lines: int

class DiffParser:
    """Production unified diff parser."""
    
    def __init__(self):
        self._hunk_header_re = re.compile(r'@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@')
    
    def parse(self, diff_text: str) -> List[Dict[str, Any]]:
        """
        Parse unified diff → frontend-ready chunks.
        
        Returns:
        [
          {
            "file": "auth.py",
            "hunks": [...],
            "additions": 15,    # 🔴 RED additions
            "deletions": 3,     # 🔴 RED deletions
            "lines": [...]      # Exact line numbers for highlighting
          }
        ]
        """
        if not diff_text.strip():
            return []
        
        files = []
        current_file = None
        current_hunk = None
        
        lines = diff_text.splitlines(keepends=True)
        i = 0
        
        while i < len(lines):
            line = lines[i]
            
            # 🔥 NEW FILE DETECTION
            if self._is_file_header(line):
                current_file = self._parse_file_header(line)
                if current_file:
                    files.append(current_file)
                    current_hunk = None
                i += 1
                continue
            
            # 🔥 HUNK HEADER
            if current_file and self._is_hunk_header(line):
                if current_hunk:
                    current_file.hunks.append(current_hunk)
                
                current_hunk = DiffHunk(
                    start_old=self._parse_hunk_start(line, is_old=True),
                    start_new=self._parse_hunk_start(line, is_old=False),
                    size_old=self._parse_hunk_size(line, is_old=True),
                    size_new=self._parse_hunk_size(line, is_old=False),
                    lines=[]
                )
                i += 1
                continue
            
            # 🔥 REGULAR LINES
            if current_file and current_hunk:
                diff_line = self._parse_line(line, current_hunk)
                if diff_line:
                    current_hunk.lines.append(diff_line)
            
            i += 1
        
        # Finalize last hunk
        if current_file and current_hunk:
            current_file.hunks.append(current_hunk)
        
        # 🔥 Calculate stats
        for file_chunk in files:
            file_chunk.additions = sum(1 for hunk in file_chunk.hunks 
                                     for line in hunk.lines if line.type == LineType.ADDITION)
            file_chunk.deletions = sum(1 for hunk in file_chunk.hunks 
                                     for line in hunk.lines if line.type == LineType.DELETION)
            file_chunk.total_lines = sum(len(hunk.lines) for hunk in file_chunk.hunks)
        
        return [self._to_dict(f) for f in files]
    
    def _is_file_header(self, line: str) -> bool:
        """Detect file headers: diff --git, ---, +++."""
        return (line.startswith("diff --git") or 
                line.startswith("--- ") or 
                line.startswith("+++ "))
    
    def _parse_file_header(self, line: str) -> Optional[DiffFile]:
        """Extract filename from --- / +++ headers."""
        if line.startswith("+++ "):
            filename = line[4:].strip()
            if filename.startswith("b/"):
                filename = filename[2:]
            return DiffFile(filename=filename, hunks=[], additions=0, deletions=0, total_lines=0)
        return None
    
    def _is_hunk_header(self, line: str) -> bool:
        """Detect @@ hunk headers @@."""
        return line.startswith("@@ ")
    
    def _parse_hunk_start(self, line: str, is_old: bool) -> int:
        """Parse hunk start line number."""
        match = self._hunk_header_re.search(line)
        if not match:
            return 1
        
        if is_old:
            return int(match.group(1))
        return int(match.group(3))
    
    def _parse_hunk_size(self, line: str, is_old: bool) -> int:
        """Parse hunk size (default 1 if omitted)."""
        match = self._hunk_header_re.search(line)
        if not match:
            return 1
        
        group_idx = 2 if is_old else 4
        size = match.group(group_idx)
        return int(size) if size else 1
    
    def _parse_line(self, line: str, hunk: DiffHunk) -> Optional[DiffLine]:
        """Parse single diff line."""
        line_number = None
        
        if line.startswith(" "):  # Context
            line_number = hunk.start_new
            hunk.start_new += 1
            return DiffLine(type=LineType.CONTEXT, line_number=line_number, content=line[1:])
        
        elif line.startswith("+"):  # Addition (🟢)
            line_number = hunk.start_new
            hunk.start_new += 1
            return DiffLine(type=LineType.ADDITION, line_number=line_number, content=line[1:])
        
        elif line.startswith("-"):  # Deletion (🔴)
            return DiffLine(type=LineType.DELETION, line_number=hunk.start_old, content=line[1:])
        
        elif line.startswith("@@"):  # Hunk header
            return DiffLine(type=LineType.HUNK, line_number=0, content=line)
        
        return None
    
    def _to_dict(self, file_chunk: DiffFile) -> Dict[str, Any]:
        """Convert to frontend JSON."""
        return {
            "file": file_chunk.filename,
            "hunks": [
                {
                    "start_line": hunk.start_new,
                    "lines": len(hunk.lines),
                    "additions": sum(1 for l in hunk.lines if l.type == LineType.ADDITION),
                    "deletions": sum(1 for l in hunk.lines if l.type == LineType.DELETION),
                    "line_details": [
                        {
                            "type": l.type.value,
                            "line": l.line_number,
                            "content": l.content[:100] + "..." if len(l.content) > 100 else l.content
                        }
                        for l in hunk.lines
                    ]
                }
                for hunk in file_chunk.hunks
            ],
            "stats": {
                "additions": file_chunk.additions,
                "deletions": file_chunk.deletions, 
                "total_lines": file_chunk.total_lines,
                "hunks": len(file_chunk.hunks)
            }
        }

# 🔥 SIMPLE FALLBACK (for raw code)
def parse_raw_code(code: str, filename: str = "input.py") -> List[Dict[str, Any]]:
    """
    Parse raw code (no diff format) → single chunk for review.
    Perfect for frontend paste-and-review!
    """
    lines = code.splitlines()
    return [{
        "file": filename,
        "diff": code,
        "additions": len(lines),
        "deletions": 0,
        "total_lines": len(lines),
        "is_raw": True,
        "line_count": len(lines)
    }]

# 🔥 PRODUCTION EXPORTER
def parse_diff(diff_text: str) -> List[Dict[str, Any]]:
    """Main export for FastAPI."""
    parser = DiffParser()
    return parser.parse(diff_text)

# 🔥 TEST FUNCTION
def test_parser():
    """Test with real diff."""
    test_diff = """diff --git a/auth.py b/auth.py
--- a/auth.py
+++ b/auth.py
@@ -1,6 +1,9 @@ def login(username, password):
-    print("Logging in...")
-    query = f"SELECT * FROM users WHERE name='{username}'"
+    import logging
+    logging.info("Login attempt")
+    query = "SELECT * FROM users WHERE name=?"
+    result = cursor.execute(query, (username,))
-    return result == True
+    return result is not None"""
    
    result = parse_diff(test_diff)
    print(json.dumps(result, indent=2))
    
    assert len(result) == 1
    assert result[0]["file"] == "auth.py"
    assert result[0]["additions"] == 5
    print("✅ Diff parser PASSED!")

if __name__ == "__main__":
    test_parser()