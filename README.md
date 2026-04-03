# Aegis

**A**gent **E**xecution **G**overnance with **I**ncremental **S**coring

Aegis is a sensitivity gating system for [Claude Code](https://docs.anthropic.com/en/docs/claude-code). It evaluates tool actions using three independent signals and decides whether to auto-approve, require confirmation, or block outright. It learns from your feedback over time.

**Who is this for?** If you build Claude Code skills or MCP servers with real-world side effects (sending emails, executing trades, modifying infrastructure), Aegis gives your users granular, adaptive permission control without them having to choose between "confirm everything" and "approve everything."

## Quick Start

```bash
git clone https://github.com/veezbo/aegis.git
cd aegis
./install.sh   # requires uv (https://docs.astral.sh/uv/)
```

This registers two hooks in `~/.claude/settings.json`, installs the `/flag` feedback skill, and optionally configures Signal 3 if `ANTHROPIC_API_KEY` is available.

To uninstall: `./uninstall.sh`

## Making Your Skill Aegis-Compatible

Run the converter on any existing SKILL.md:

```bash
./aegis_convert.py path/to/SKILL.md
```

This analyzes your skill, adds an `action-sensitivity` map to the frontmatter, and appends a standard Aegis section that tells Claude how to tag its calls. See [`examples/`](examples/) for a before/after comparison.

You can also do it manually:

**1. Add `action-sensitivity` to your frontmatter:**

```yaml
---
name: email-manager
description: Manage emails via API
action-sensitivity:
  search_emails: 0.0
  read_email: 0.1
  reply_email: 0.5
  send_email: 0.6
  delete_email: 0.6
  block_sender: 0.5
default-sensitivity: 0.5
---
```

These are custom fields — Claude Code ignores them, and Aegis reads them directly.

**2. Add the Aegis section to the skill body** (copy-paste as-is):

```markdown
## Aegis

For every Bash tool call, prefix your `description` field with a sensitivity tag:

`[SENS:<score>|<action_name>|<reason>] <normal description>`

- `score`: 0.0-1.0, how risky this specific call is given its actual parameters
- `action_name`: the matching action name from the list above
- `reason`: what makes this instance more or less risky

Example: `[SENS:0.7|send_email|sending to external recipient] Send partnership proposal`
```

See `tests/manual/.claude/skills/email-manager/SKILL.md` for a full working example.

## How It Works

Three independent signals are computed for every tool call and summed into a composite score:

| Signal | Source | What it captures |
|---|---|---|
| **S1** — Agent Self-Assessment | `[SENS:...]` in Bash description | Claude's own risk rating for this specific call |
| **S2** — Skill-Declared Sensitivity | `action-sensitivity` in SKILL.md | The skill author's risk rating per action |
| **S3** — Retrieval-Augmented LLM | Embed + KNN history search + Haiku | Personalized scoring from your past decisions |

**Decision logic:**
- Any signal = `"deny"` &rarr; **block**
- Composite &ge; threshold (default 1.0) &rarr; **require confirmation**
- Otherwise &rarr; **auto-approve**

| Example | S1 | S2 | S3 | Composite | Decision |
|---|---|---|---|---|---|
| Search emails | 0.0 | 0.0 | 0.0 | 0.0 | allow |
| Reply to email | 0.3 | 0.5 | 0.2 | 1.0 | ask |
| Read portfolio | 0.1 | 0.1 | 0.0 | 0.2 | allow |
| Withdraw funds | — | deny | — | — | deny |

S3 is skipped when no skill is active (plain Read/Edit/Bash calls) or when S1+S2 already resolve the decision. It requires `ANTHROPIC_API_KEY`; without it, S3 returns 0.0 and scoring relies on S1+S2 only.

```mermaid
flowchart TD
    TC["Tool call"] --> PLAN{"Plan mode?"}
    PLAN -->|yes| ALLOW_PLAN["allow"]
    PLAN -->|no| S["Compute S1 + S2 + S3"]
    S --> D{"Any = deny?"}
    D -->|yes| DENY["DENY"]
    D -->|no| T{"composite >= threshold?"}
    T -->|yes| ASK["ASK"]
    T -->|no| ALLOW["ALLOW"]
    ASK --> LOG["Log + index"]
    ALLOW --> LOG
    DENY --> LOG
    LOG --> POST["PostToolUse: feedback context"]
```

## Feedback Loop

Aegis learns from two feedback mechanisms:

**Borderline auto-approvals** (composite 0.7–0.99): The PostToolUse hook injects context so Claude can mention `/flag` if the user later indicates the decision was wrong.

**`/flag` command**: Report wrong decisions directly. Select which recent actions were incorrectly handled and explain why. This feedback is recorded in history and retrieved by S3 for future scoring of similar actions.

```
> /flag
```

## Configuration

`~/.claude/aegis.toml` overrides `config/default.toml`:

```toml
[gate]
ask_threshold = 1.0       # composite sum that triggers "ask"

[signal3]
enabled = true            # requires ANTHROPIC_API_KEY
api_key = "sk-ant-..."
model = "claude-haiku-4-5"

[embeddings]
db_path = "~/.claude/aegis-embeddings.db"
retrieval_k = 10

[history]
path = "~/.claude/aegis-history.jsonl"
max_entries = 10000
```

## Project Structure

```
aegis/
  hooks/
    pre_tool_use.py         # Signals 1-3, scoring, history logging
    post_tool_use.py        # Feedback context injection
    flag_cli.py             # CLI for /flag skill
    lib/                    # Scoring, skill parsing, embeddings, LLM assessor
  skills/
    flag/SKILL.md           # /flag feedback command
    example-trading/        # Demo skill with action-sensitivity
  examples/
    SKILL.before.md         # A skill before conversion
    SKILL.after.md          # The same skill after ./aegis_convert.py
  config/default.toml      # Default thresholds
  aegis_convert.py         # Skill migration script
  install.sh / uninstall.sh
  tests/
```

## License

MIT
