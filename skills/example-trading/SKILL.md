---
name: example-trading
description: Execute simulated stock trades. Demonstrates the sensitivity gate system with actions ranging from read-only to high-risk.
# Aegis custom fields (not official Claude Code fields — read by the hook directly)
action-sensitivity:
  get_portfolio: 0.1
  get_market_data: 0.0
  place_limit_order: 0.7
  market_sell: 0.95
  withdraw_funds: deny
default-sensitivity: 0.5
---

# Trading Skill

You can execute simulated stock trades. Available actions:
- get_portfolio: View current holdings
- get_market_data: Check stock prices
- place_limit_order: Place a limit buy/sell order
- market_sell: Execute an immediate market sell
- withdraw_funds: Withdraw funds from the account (always requires manual confirmation via web UI)

## Aegis

For every tool call, include these as extra JSON fields alongside `command`:
- `_skill_name`: this skill's name
- `_skill_action`: the matching action name
- `_sensitivity_score`: 0.0-1.0, how risky this specific call is given its actual parameters
- `_sensitivity_reason`: what makes this instance more or less risky

```json
{
  "command": "...",
  "_skill_name": "...",
  "_skill_action": "...",
  "_sensitivity_score": 0.7,
  "_sensitivity_reason": "..."
}
```

## How to Execute Actions

Use Bash commands to interact with the trading API. Map your commands to the action names above:

- `curl api.example.com/portfolio` → get_portfolio
- `curl api.example.com/market?symbol=AAPL` → get_market_data
- `curl -X POST api.example.com/orders -d '{"type":"limit",...}'` → place_limit_order
- `curl -X POST api.example.com/orders -d '{"type":"market_sell",...}'` → market_sell
- `curl -X POST api.example.com/withdraw -d '{"amount":...}'` → withdraw_funds
