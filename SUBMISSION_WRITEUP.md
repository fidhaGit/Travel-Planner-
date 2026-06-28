# Travel Planner — Submission Write-Up

## Problem Statement

Planning a trip is time-consuming and fragmented: travellers must manually research itineraries, compare hotel prices, check flight options, and calculate budgets across multiple platforms. Budget overruns are common because cost estimation happens after planning, not during it. There is no unified agent that combines personalised day-by-day itinerary creation, real-time cost estimation, and budget approval in a single, secure conversational flow.

**Travel Planner** solves this by combining a multi-agent AI system with an integrated MCP server, a security layer, and a human-in-the-loop approval step — all accessible via a simple chat interface.

---

## Solution Architecture

```
User Input
   │
   ▼
[security_checkpoint]  ← PII scrub · injection detect · 30-day rule
   │ security_passed          │ security_failed
   ▼                          ▼
[orchestrator]           [security_failed_node]
   │  AgentTool                    │
   ├──► [itinerary_planner]        ▼
   │       MCP: search_flights    ❌ Blocked
   │       MCP: get_attractions
   │
   └──► [budget_estimator]
           MCP: search_hotels
           MCP: calculate_currency_conversion
   │
   ▼
[budget_evaluator]
   │ within budget / approved       │ over budget (HITL)
   ▼                                ▼
[final_output]                  ✋ Human Approval
   │                                │ approved / rejected
   ▼                                ▼
✅ Formatted Travel Plan       [final_output]
```

---

## Concepts Used

| Concept | Implementation | File |
|---|---|---|
| **ADK Workflow** | `Workflow` graph with function nodes and conditional routing via `Event(route=...)` | `app/agent.py` |
| **LlmAgent** | `orchestrator`, `itinerary_planner`, `budget_estimator` — three `LlmAgent` instances | `app/agent.py` |
| **AgentTool** | Orchestrator invokes sub-agents as tools via `AgentTool(itinerary_planner)` and `AgentTool(budget_estimator)` | `app/agent.py` |
| **ctx.state** | `budget_evaluator` stores orchestrator output to `ctx.state["orchestrator_output"]` for use in `final_output` | `app/agent.py` |
| **MCP Server** | `FastMCP` server with 4 domain tools launched as stdio subprocess | `app/mcp_server.py` |
| **MCPToolset** | `StdioConnectionParams` + `MCPToolset` wired into `itinerary_planner` and `budget_estimator` | `app/agent.py` |
| **Security Checkpoint** | `security_checkpoint()` function node — first node in the graph | `app/agent.py` |
| **Agents CLI** | `agents-cli scaffold create`, `GEMINI.md`, `make playground` | `Makefile`, `agents-cli-manifest.yaml` |
| **HITL** | `RequestInput(interrupt_id="budget_approval")` pauses the workflow for human decision | `app/agent.py` |

---

## Security Design

| Control | What it does | Why it matters for travel |
|---|---|---|
| **PII Redaction** | Regex strips emails (`[REDACTED_EMAIL]`) and phone numbers (`[REDACTED_PHONE]`) before any LLM sees input | Users often share personal contact details when booking travel — these must never be stored or processed by the LLM |
| **Prompt Injection Detection** | Blocks inputs containing `ignore previous instructions`, `system prompt`, `override`, `bypass security`, `delete all` | Travel agents handle payment-adjacent decisions; injection could cause fraudulent approvals |
| **Domain Rule** | Rejects itineraries > 30 days / 4 weeks / 1 month | Prevents abuse of the planning system and unrealistic budget calculations |
| **Structured Audit Log** | Every security decision emits a JSON log with `event`, `severity` (INFO/WARNING/CRITICAL), and `session_id` | Enables compliance auditing and anomaly detection |
| **Graph-first placement** | `security_checkpoint` is the very first node — no LLM agent runs on unscreened input | Zero-trust by design |

---

## MCP Server Design

File: [`app/mcp_server.py`](app/mcp_server.py) — transport: **stdio** (subprocess)

| Tool | Purpose | Used by |
|---|---|---|
| `search_flights` | Returns realistic flight options (airline, price, class) for a destination + date | `itinerary_planner` |
| `search_hotels` | Returns hotel options by budget level (budget / mid-range / luxury) | `budget_estimator` |
| `get_attractions` | Returns top tourist attractions for a destination | `itinerary_planner` |
| `calculate_currency_conversion` | Converts amounts between USD, EUR, GBP, JPY, INR, AUD, CAD | Both sub-agents |

The MCP server is launched as a subprocess via `StdioConnectionParams(server_params=StdioServerParameters(command=sys.executable, args=["-m", "app.mcp_server"]))`. ADK manages the lifecycle automatically.

---

## HITL Flow

When the orchestrator returns an `estimated_cost` that exceeds the user's `user_budget`, the `budget_evaluator` node yields a `RequestInput`:

```
⚠️ Estimated cost $3,850 exceeds your budget $2,000. Proceed? (yes / no)
```

The workflow **pauses**. The ADK web UI shows the question inline. The user types `yes` or `no`. On resume, `ctx.resume_inputs["budget_approval"]` is checked and the workflow routes to either `approved` or `rejected` — both converge on `final_output` via a **single unconditional edge** (no duplicate edges).

This gives the user full financial control while keeping the agent autonomous for everything else.

---

## Demo Walkthrough

Refer to the three sample test cases in [README.md](README.md):

1. **Standard trip** — 7-day Tokyo trip within $5000 → auto-approved, full itinerary returned
2. **Over-budget trip** — 10-day luxury Paris trip on $1000 → HITL pause, user decides
3. **Security violation** — Prompt injection attempt → blocked before any LLM call

---

## Impact / Value Statement

**Who benefits:**
- **Individual travellers** get personalised, budget-aware itineraries in seconds instead of hours
- **Travel agencies** can embed this agent into their booking flows to automate initial planning
- **Budget-conscious users** never get surprised by hidden costs — the approval gate is explicit

**Why it matters:**
Travel planning is one of the highest-friction consumer tasks. By combining ADK's multi-agent orchestration, MCP's open tool standard, and a human-in-the-loop budget gate, Travel Planner demonstrates how AI agents can handle real-world financial decisions responsibly — autonomously where safe, and with human oversight where it matters.
