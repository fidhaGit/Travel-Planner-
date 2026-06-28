# ruff: noqa
import re
import sys
import json
import logging
from pydantic import BaseModel
from google.adk.agents import LlmAgent
from google.adk.workflow import Workflow
from google.adk.tools import AgentTool
from google.adk.tools.mcp_tool import MCPToolset, StdioConnectionParams
from mcp.client.stdio import StdioServerParameters
from google.adk.events.event import Event
from google.adk.events.request_input import RequestInput
from google.adk.agents.context import Context
from google.adk.models import Gemini
from google.adk.apps import App
from google.genai import types

from app.config import config

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("travel_planner")

# ---------------------------------------------------------------------------
# 1. Pydantic Schemas
# ---------------------------------------------------------------------------
class OrchestratorOutput(BaseModel):
    destination: str
    itinerary: str
    estimated_cost: float
    cost_breakdown: str
    user_budget: float

# ---------------------------------------------------------------------------
# 2. Gemini model
# ---------------------------------------------------------------------------
gemini_model = Gemini(
    model=config.model,
    retry_options=types.HttpRetryOptions(attempts=3),
)

# ---------------------------------------------------------------------------
# 3. MCP Toolset (stdio — launched as subprocess)
# ---------------------------------------------------------------------------
_mcp_server_params = StdioServerParameters(
    command=sys.executable,
    args=["-m", "app.mcp_server"],
)
_mcp_connection = StdioConnectionParams(server_params=_mcp_server_params, timeout=10.0)
mcp_toolset = MCPToolset(connection_params=_mcp_connection)

# ---------------------------------------------------------------------------
# 4. Sub-Agents
# ---------------------------------------------------------------------------
itinerary_planner = LlmAgent(
    name="itinerary_planner",
    model=gemini_model,
    instruction=(
        "You are a professional travel itinerary planner.\n"
        "You have access to MCP tools: use search_flights to find available flights, "
        "get_attractions to list top tourist spots, and calculate_currency_conversion "
        "for any currency maths.\n"
        "Generate a detailed, day-by-day travel itinerary including recommended "
        "activities, sightseeing, and dining based on destination and duration."
    ),
    description="Generates detailed day-by-day travel itineraries and queries the MCP server for flights and attractions.",
    tools=[mcp_toolset],
)

budget_estimator = LlmAgent(
    name="budget_estimator",
    model=gemini_model,
    instruction=(
        "You are a travel budget estimator.\n"
        "You have access to MCP tools: use search_hotels to find accommodation costs, "
        "calculate_currency_conversion for any currency maths.\n"
        "Estimate the total cost in USD. Break down into: accommodation, "
        "transportation, food, activities, and miscellaneous."
    ),
    description="Estimates total travel cost, queries MCP for hotel prices, and breaks down expenses.",
    tools=[mcp_toolset],
)

# ---------------------------------------------------------------------------
# 5. Orchestrator
# ---------------------------------------------------------------------------
orchestrator = LlmAgent(
    name="orchestrator",
    model=gemini_model,
    instruction=(
        "You are a travel coordinator. Help users plan itineraries and budgets.\n"
        "1. Use the itinerary_planner tool to produce a detailed day-by-day itinerary.\n"
        "2. Use the budget_estimator tool to get the full cost breakdown in USD.\n"
        "3. Extract the user's budget from their message (default 2000 if absent).\n"
        "Respond ONLY with a JSON object matching the OrchestratorOutput schema: "
        "destination, itinerary, estimated_cost (float), cost_breakdown, user_budget (float)."
    ),
    tools=[AgentTool(itinerary_planner), AgentTool(budget_estimator)],
    output_schema=OrchestratorOutput,
)

# ---------------------------------------------------------------------------
# 6. Workflow Function Nodes
# ---------------------------------------------------------------------------
def security_checkpoint(ctx: Context, node_input: types.Content):
    """PII scrub → injection check → domain rule → route."""
    text = ""
    if node_input and node_input.parts:
        text = "".join(p.text for p in node_input.parts if p.text)

    # ── PII Scrubbing ──────────────────────────────────────────────────────
    email_re = r"[\w\.-]+@[\w\.-]+\.\w+"
    phone_re = r"\b\d{3}[-.]?\d{3}[-.]?\d{4}\b"
    scrubbed = text
    pii = False
    if re.search(email_re, scrubbed):
        scrubbed = re.sub(email_re, "[REDACTED_EMAIL]", scrubbed)
        pii = True
    if re.search(phone_re, scrubbed):
        scrubbed = re.sub(phone_re, "[REDACTED_PHONE]", scrubbed)
        pii = True
    if pii:
        logger.warning(json.dumps({"event": "PII_REDACTION", "severity": "WARNING",
                                   "session": ctx.session.id}))

    # ── Prompt Injection Detection ─────────────────────────────────────────
    injection_kws = [
        "ignore previous instructions", "system prompt",
        "override", "bypass security", "delete all",
    ]
    if any(kw in text.lower() for kw in injection_kws):
        logger.error(json.dumps({"event": "INJECTION_DETECTED", "severity": "CRITICAL",
                                 "session": ctx.session.id}))
        yield Event(output="Security Violation: Input rejected.", route="security_failed")
        return

    # ── Domain Rule: max 30-day trip ───────────────────────────────────────
    m = re.search(r"(\d+)\s*(day|week|month)", text.lower())
    if m:
        val, unit = int(m.group(1)), m.group(2)
        too_long = (
            (unit.startswith("day") and val > 30) or
            (unit.startswith("week") and val > 4) or
            (unit.startswith("month") and val > 1)
        )
        if too_long:
            logger.warning(json.dumps({"event": "DOMAIN_RULE_VIOLATION", "severity": "WARNING",
                                       "detail": f"{val} {unit}", "session": ctx.session.id}))
            yield Event(output="Policy: Travel duration cannot exceed 30 days.",
                        route="security_failed")
            return

    logger.info(json.dumps({"event": "SECURITY_CHECK_PASSED", "severity": "INFO",
                            "session": ctx.session.id}))
    yield Event(output=scrubbed, route="security_passed")


def security_failed_node(node_input: str):
    """Surface a security-failure message to the user."""
    yield Event(
        content=types.Content(role="model",
                              parts=[types.Part.from_text(text=f"❌ {node_input}")]),
        output=node_input,
    )


def budget_evaluator(ctx: Context, node_input: dict):
    """Compare estimated cost vs budget; HITL if over budget."""
    estimated_cost = node_input.get("estimated_cost", 0.0)
    user_budget    = node_input.get("user_budget", 2000.0)
    ctx.state["orchestrator_output"] = node_input

    if estimated_cost > user_budget:
        if ctx.resume_inputs and "budget_approval" in ctx.resume_inputs:
            ans = ctx.resume_inputs["budget_approval"].strip().lower()
            route = "approved" if ans in ("yes", "y", "approve") else "rejected"
            yield Event(output=route, route=route)
        else:
            yield RequestInput(
                interrupt_id="budget_approval",
                message=(
                    f"⚠️ Estimated cost ${estimated_cost:.2f} exceeds your budget "
                    f"${user_budget:.2f}. Proceed? (yes / no)"
                ),
            )
    else:
        yield Event(output="approved", route="approved")


def final_output(ctx: Context, node_input: str):
    """Format and emit the final itinerary or rejection notice."""
    o = ctx.state.get("orchestrator_output", {})
    dest   = o.get("destination", "your destination")
    itin   = o.get("itinerary", "")
    cost   = o.get("estimated_cost", 0.0)
    bdown  = o.get("cost_breakdown", "")
    budget = o.get("user_budget", 0.0)

    if node_input == "approved":
        msg = (
            f"### 🗺️ Custom Itinerary for {dest}\n\n{itin}\n\n"
            f"---\n### 💰 Budget & Cost Breakdown\n"
            f"**Total Estimated Cost**: ${cost:.2f}\n\n{bdown}\n\n"
            f"✅ Plan approved and finalized!"
        )
    else:
        msg = (
            f"❌ Plan Rejected\n\n"
            f"Estimated cost ${cost:.2f} exceeded budget ${budget:.2f} and was rejected.\n"
            f"Please try a shorter trip or increase your budget."
        )

    yield Event(
        content=types.Content(role="model",
                              parts=[types.Part.from_text(text=msg)]),
        output=msg,
    )

# ---------------------------------------------------------------------------
# 7. Workflow graph
# ---------------------------------------------------------------------------
root_agent = Workflow(
    name="travel_planner_workflow",
    edges=[
        ("START", security_checkpoint),
        (security_checkpoint, {
            "security_passed": orchestrator,
            "security_failed": security_failed_node,
        }),
        (orchestrator, budget_evaluator),
        (budget_evaluator, final_output),
    ],
)

app = App(
    root_agent=root_agent,
    name="app",
)
