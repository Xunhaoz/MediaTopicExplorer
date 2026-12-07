---
trigger: always_on
---

# MediaTopicExplorer Skills Environment

The 7 travel-data skills (`brave`, `bubujp`, `funliday`, `matcha`, `prtimes`, `ptt`, `youtube`) and 1 editorial playbook skill (`editorial`, no script — defines `@chictrip.tw` topic tiers, team naming conventions, and implicit selection rules) live under `.claude/skills/` (registered via `.agents/skills.json` as the single source of truth). The 7 data skills share one `uv` project at `.claude/skills/`.

## Running Skill Scripts in Antigravity

The `SKILL.md` files use `${CLAUDE_SKILL_DIR}` in their command examples, which is not set in Antigravity. Always invoke skill scripts from the workspace root as:

```bash
uv run --project .claude/skills .claude/skills/<name>/scripts/<script>.py <subcommand> ...
```

- `brave`, `bubujp`, `funliday`, `matcha`, `prtimes`, `ptt`: `<script>.py` matches `<name>.py` (e.g., `.claude/skills/ptt/scripts/ptt.py`).
- `youtube`: uses `yt.py` (`.claude/skills/youtube/scripts/yt.py`).

## Credentials & Scratch Hygiene

- `brave` reads `BRAVE_API_KEY`; `youtube` checks `YOUTUBE_API_KEY`, `YOUTUBE_CREDENTIALS`, then workspace-root `youtube-service-account.json`. The other 5 skills need no credentials.
- **Never commit** credentials (`youtube-service-account.json`, `*service-account*.json`, `.env`) or temporary research outputs under `tmp/`.
