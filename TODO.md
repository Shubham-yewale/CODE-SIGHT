# CodeSight Full Working Plan TODO

- [x] Fix `backend/main.py` parsing/import/model issues
- [x] Fix `backend/reviewer.py` signature/severity issues
- [x] Fix `backend/diff_parser.py` import/typing issues

- [ ] Backend feature completion
  - [ ] Strengthen `/review` with Hindsight context + richer session snapshot
  - [ ] Add `GET /recent/{repo}` endpoint for recent code/session restore
  - [ ] Enforce feedback policy (accept only actionable issue types)
  - [ ] Add/verify learning summary endpoint wiring for UI
  - [ ] Ensure language autodetection/fallback behavior is robust

- [ ] Frontend completion (`frontend/index.html`)
  - [ ] Fix JS syntax blocker completely
  - [ ] Build professional 3-column interface
  - [ ] Add recent/resend code panel and restore interaction
  - [ ] Make Apply Fix robust (avoid fragile inline payload injection)
  - [ ] Render actionable/non-actionable issues with proper accept/reject controls
  - [ ] Lock issue row to single state after click (Accepted-only / Rejected-only)
  - [ ] Keep review/apply-fix/feedback fully connected to backend

- [ ] Testing (critical-path, then thorough if needed)
  - [ ] Backend endpoints with curl
  - [ ] Frontend interaction smoke test
  - [ ] Verify apply-fix button behavior end-to-end
  - [ ] Verify accept/reject single-state locking in UI
  - [ ] Hindsight memory behavior validation across repeated feedback

- [ ] Auto language + multi-language fix upgrade
  - [ ] Remove manual language selector from frontend
  - [ ] Force auto-detect flow from backend/reviewer
  - [ ] Improve Java/JS/TS deterministic checks and fixes
  - [ ] Add/verify right-panel score section visibility
  - [ ] Run full tests for Python/Java/JS review scenarios
- [ ] Final verification and summary
