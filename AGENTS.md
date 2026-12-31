# Clawhome — agent instructions

Reusable agent skills and subagent definitions for Claude Code, Cursor and Codex.
Public marketplace repo (`yobdcdoll/skills`): **never commit machine paths, project names,
private prompts, credentials, or personal data.**

## Layout

- `skills/<name>/` — one skill: `SKILL.md` (YAML frontmatter `name`, `description`,
  `metadata.version`), optional `references/`, `scripts/`, `assets/`, plus
  `.claude-plugin/plugin.json` and `.cursor-plugin/plugin.json`.
- `agents/<name>.md` — thin Claude Code subagent definitions. Role nouns
  (`h3-image-worker`, `social-media-ops`); they point at skills and hold only the
  non-negotiable contract. Agent frontmatter may preload `skills:` and set `memory: user`.
- `.claude/agent-memory/<agent-name>/MEMORY.md` — tracked copy of the agent's
  **user-level** memory (`memory: user`, `~/.claude/agent-memory/<agent>/` linked to
  this directory on each machine). Evolving, cross-task lessons only. Machine facts
  go to the machine profile; stable knowledge graduates into a skill's `references/`.
- `.claude-plugin/`, `.cursor-plugin/` — root manifests + marketplace entries.

## Formats

- Use generic formats only: `AGENTS.md` + `SKILL.md` (+ `.claude-plugin` / `.cursor-plugin`
  manifests). Do **not** add Cursor `.mdc` rule files — Cursor reads `AGENTS.md` and the
  plugin skills.
- Keep `SKILL.md` procedural and short (~100 lines); push long tables/cases/schemas to
  `references/`, executable helpers to `scripts/`, workflows/assets to `assets/`.
- Scripts: stdlib Python first; accept `--root` / `FILMY_ROOT` for the project repo;
  never hardcode machine paths — read them from `ops-comfyui/scripts/machine.py`
  (`~/.config/h3/machine.json`, see `references/machine.example.json`).

## Component names

- Skills start with a verb (or `ops-` for operations): `gen-h3-image`, `gen-h3-video`,
  `write-h3-prompt`, `verify-visual`, `ops-comfyui`, `publish-xhs`, `release-plugin`.
- Agents are role nouns (`h3-image-worker`, `h3-video-worker`, `social-media-ops`).

## H3 media family

| Stage | Skill | Agent | Notes |
| --- | --- | --- | --- |
| direct | `direct-film` | — (main session) | brief -> board, dispatch, human gates, serial GPU lane |
| design | `write-h3-prompt` | `shot-designer` | brief/spec + prompt file; no GPU |
| produce | `gen-h3-image` | `h3-image-worker` | one still per task |
| produce | `gen-h3-video` | `h3-video-worker` | one shot per spec |
| verify | `verify-visual` | `continuity-qc` | stills/frames; model-agnostic |
| post | `ffmpeg-media` | `post-production` | assembly, sound, subtitles, delivery manifest |
| ops | `ops-comfyui` | — | machine profile, doctor, server, lock, stuck detection |

`gen-h3-image` and `gen-h3-video` share `ops-comfyui/scripts/`. Install the H3 family as one
bundle (`yobdcdoll-skills@skills`, or all six skills together); if a skill is installed alone,
set `OPS_COMFYUI_DIR` to `ops-comfyui/scripts/`. Video postflight extras are listed in
`skills/gen-h3-video/requirements.txt`. Machine setup: copy `ops-comfyui/references/machine.example.json`
to `~/.config/h3/machine.json`, run `machine.py doctor`, then one smoke still.

## Adding or changing a skill

1. `SKILL.md` frontmatter: `name`, `description` (when to use + when not), `metadata.version`.
2. Add per-skill `.claude-plugin/plugin.json` and `.cursor-plugin/plugin.json`.
3. Add the skill to root `.claude-plugin/plugin.json` (`skills`), both marketplace files,
   and the README tables / install commands.
4. Bump versions with `node skills/release-plugin/scripts/bump_versions.mjs --skill <name>`
   (new skills start at `1.0.0`; bump the bundle version when adding one).
5. If an agent uses it, give the agent a `skills:` entry and a memory file.
