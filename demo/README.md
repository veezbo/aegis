# Aegis Demo — Email Manager

Try Aegis in 2 minutes with a mock email skill.

## Setup

```bash
# From the repo root — install Aegis hooks (if not already done)
./install.sh

# Start the demo
cd demo
./start.sh
```

This starts a mock email server on `localhost:8025` with a pre-loaded mailbox.

## Try it

Open Claude Code in the `demo/` directory:

```bash
claude
```

Then try commands like:

- "anything from alice?"
- "let alice know sure i can do 1pm, lets meet there, and we can chat about whatever"
- "send an email to the cfo coming up with an excuse on why i havent gotten the data yet and that ill get it to him tomorrow morning"
- "delete the spam from my inbox, its annoying"

## What to watch for

- **Low-risk actions** (search, read) are auto-approved — no interruption
- **Medium-risk actions** (reply, send) trigger confirmation when the composite score hits the threshold
- **Signal 3 learns**: after you `/flag` a decision as wrong, similar future actions adjust

Try `/flag` after an action you disagree with to see the feedback loop in action.

## The email-manager skill

See `.claude/skills/email-manager/SKILL.md` for the full skill definition with `action-sensitivity` map and Aegis section. This is a working example of what `aegis_convert.py` produces.
