# Contracts changelog

Changes to `contracts/schemas.py` need all three people to agree (pull request + two approvals).

## Proposed (not yet approved)

- **ErrorCode.NOT_IMPLEMENTED** (`"not_implemented"`) added. The engine answers it for actions that
  exist in `ActionType` but are not run yet (lend, repay, steal, attack, property, police...).
  This is the code task S3 already lists; the enum did not have it.
- No other shape changed. The API adds its own response models in `api/main.py`
  (AgentDetail, LedgerLine, HelpRequest, Building, TownLayout, RunInfo, DayResult); they are
  dashboard-only and do not touch the agent contracts.

## 0.1 (08/12/2026)

- First draft: ToolResult, Observation, Action, AgentSnapshot, PriceSnapshot, MoneyCheck,
  TownSnapshot, WorldEvent, MetricsSnapshot.
