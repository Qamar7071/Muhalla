// Types come from the FastAPI OpenAPI schema: run `npm run gen:types` after an API change.
import type { components } from "./schema";

type S = components["schemas"];
export type TownSnapshot = S["TownSnapshot"];
export type AgentSnapshot = S["AgentSnapshot"];
export type PriceSnapshot = S["PriceSnapshot"];
export type MetricsSnapshot = S["MetricsSnapshot"];
export type WorldEvent = S["WorldEvent"];
export type AgentDetail = S["AgentDetail"];
export type HistoryPoint = S["HistoryPoint"];
export type LedgerLine = S["LedgerLine"];
export type HelpRequest = S["HelpRequest"];
export type Building = S["Building"];
export type TownLayout = S["TownLayout"];
export type RunInfo = S["RunInfo"];
export type DayResult = S["DayResult"];
