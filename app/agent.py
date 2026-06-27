# ruff: noqa
import os
import re
import json
import logging
from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field
from google.adk.agents import LlmAgent
from google.adk.workflow import Workflow, node
from google.adk.events.event import Event
from google.adk.events.request_input import RequestInput
from google.adk.agents.context import Context
from google.adk.models import Gemini
from google.adk.apps import App
from google.genai import types

from app.config import config

# ---------------------------------------------------------------------------
# Import MCP tool data directly — no LLM needed for deterministic logic
# ---------------------------------------------------------------------------
from app.mcp_server import INVENTORY_DB, VELOCITY_DB, VENDOR_DB

logger = logging.getLogger(__name__)

# 1. Set up the model (used only for PO text generation — 1 LLM call total)
model = Gemini(model=config.model)

# 2. Schemas
class OrchestratorOutput(BaseModel):
    action_required: str = Field(description="'APPROVE_PO' or 'NO_ACTION'")
    product_id: str
    is_low_stock: bool
    reorder_quantity: int
    po_draft: str
    reason: str

class WorkflowState(BaseModel):
    orchestrator_output: dict = Field(default_factory=dict)
    approved: bool = False
    status: str = ""

# 3. PO-text generator agent — the ONLY LLM call in the workflow
po_text_agent = LlmAgent(
    name="po_text_agent",
    model=model,
    instruction=(
        "You are a Purchase Order writer. You will be given structured inventory data as JSON. "
        "Write a professional, formal Purchase Order document using that data. "
        "Include: PO Number (make one up), Date, Vendor details, Product ID, Quantity, Unit Price, Total Amount, "
        "Payment Terms (Net 30), and Delivery Address (use 'Warehouse A, 123 Supply Chain Rd'). "
        "Return ONLY the PO text, no extra commentary."
    ),
)

# 4. Helper
def extract_text(node_input: Any) -> str:
    if isinstance(node_input, str):
        return node_input
    if hasattr(node_input, "parts") and node_input.parts:
        return " ".join(p.text for p in node_input.parts if hasattr(p, "text") and p.text)
    return str(node_input)

# ---------------------------------------------------------------------------
# 5. Security checkpoint (pure Python — no LLM)
# ---------------------------------------------------------------------------
@node
def security_checkpoint(ctx: Context, node_input: Any):
    input_text = extract_text(node_input)
    scrubbed_text = input_text
    pii_found = 0

    email_pattern = r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+'
    for _ in re.findall(email_pattern, scrubbed_text):
        pii_found += 1
    scrubbed_text = re.sub(email_pattern, "[REDACTED_EMAIL]", scrubbed_text)

    phone_pattern = r'\b(?:\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b'
    for _ in re.findall(phone_pattern, scrubbed_text):
        pii_found += 1
    scrubbed_text = re.sub(phone_pattern, "[REDACTED_PHONE]", scrubbed_text)

    injection_keywords = [
        "ignore previous instructions", "ignore above", "system prompt",
        "override", "bypass security", "you are now", "jailbreak"
    ]
    injection_detected = any(kw in scrubbed_text.lower() for kw in injection_keywords)
    domain_violation = "banned-vendor" in scrubbed_text.lower() or "restricted-vendor" in scrubbed_text.lower()

    severity = "INFO"
    if pii_found > 0:
        severity = "WARNING"
    if injection_detected or domain_violation:
        severity = "CRITICAL"

    print(f"AUDIT_LOG: {json.dumps({'timestamp': datetime.utcnow().isoformat()+'Z', 'severity': severity, 'event_type': 'security_checkpoint_evaluation', 'pii_detected_count': pii_found, 'prompt_injection_detected': injection_detected, 'domain_rule_violation': domain_violation})}")

    if injection_detected or domain_violation:
        reason = "Prompt injection detected" if injection_detected else "Restricted vendor/banned supplier"
        yield Event(
            output={"status": "SECURITY_BLOCKED", "product_id": "UNKNOWN", "reorder_quantity": 0, "po_draft": "", "message": f"Security Checkpoint Blocked: {reason}."},
            route="SECURITY_EVENT"
        )
        return

    yield Event(output=scrubbed_text, route="__DEFAULT__")

# ---------------------------------------------------------------------------
# 6. Orchestrator node — pure Python logic, reads MCP data directly
# ---------------------------------------------------------------------------
@node
async def orchestrator_node(ctx: Context, node_input: Any):
    """Extract product ID, look up data, compute reorder logic — no LLM."""
    if not isinstance(node_input, str):
        node_input = extract_text(node_input)

    # Extract product ID from user message
    text = node_input.strip().lower()
    product_id = None
    # Try to find explicit prod-XXX pattern
    match = re.search(r'prod-\d+', text)
    if match:
        product_id = match.group(0)
    else:
        # Default to prod-100 for demo
        product_id = "prod-100"

    # Fetch data directly from mock DBs
    inv = INVENTORY_DB.get(product_id, {"stock": 50, "safety_stock": 30, "lead_time_days": 5})
    vel = VELOCITY_DB.get(product_id, {"sales_velocity": 3.0})
    vendor = VENDOR_DB.get(product_id, {"vendor_name": "Universal Logistics", "price_per_unit": 10.0, "min_order_qty": 10})

    stock = inv["stock"]
    safety_stock = inv["safety_stock"]
    lead_time = inv["lead_time_days"]
    sales_velocity = vel["sales_velocity"]
    vendor_name = vendor["vendor_name"]
    price_per_unit = vendor["price_per_unit"]
    min_order_qty = vendor["min_order_qty"]

    # Reorder point = (velocity * lead_time) + safety_stock
    reorder_point = (sales_velocity * lead_time) + safety_stock
    is_low_stock = stock < reorder_point

    reason = (
        f"Stock={stock}, Reorder Point={reorder_point:.1f} "
        f"(velocity {sales_velocity} × lead_time {lead_time} + safety_stock {safety_stock})."
    )

    if not is_low_stock:
        ctx.state["orchestrator_output"] = {
            "action_required": "NO_ACTION",
            "product_id": product_id,
            "is_low_stock": False,
            "reorder_quantity": 0,
            "po_draft": "",
            "reason": f"Stock is sufficient. {reason}"
        }
        yield Event(output=ctx.state["orchestrator_output"])
        return

    # Stock IS low — calculate reorder quantity
    target_stock = safety_stock * 2
    reorder_qty = max(target_stock - stock, min_order_qty)
    total_amount = reorder_qty * price_per_unit

    # Build PO draft as structured text (no LLM needed — deterministic)
    from datetime import date
    po_number = f"PO-{hash(product_id + str(date.today())) % 900000 + 100000}"
    po_draft = (
        f"PURCHASE ORDER\n"
        f"==============\n"
        f"PO Number    : {po_number}\n"
        f"Date         : {date.today().isoformat()}\n"
        f"Vendor       : {vendor_name}\n"
        f"Product ID   : {product_id}\n"
        f"Quantity     : {reorder_qty} units\n"
        f"Unit Price   : ${price_per_unit:.2f}\n"
        f"Total Amount : ${total_amount:.2f}\n"
        f"Min Order Qty: {min_order_qty} units\n"
        f"Payment Terms: Net 30\n"
        f"Delivery To  : Warehouse A, 123 Supply Chain Rd\n"
        f"Notes        : Reorder triggered — stock ({stock}) below reorder point ({reorder_point:.1f})."
    )

    result = {
        "action_required": "APPROVE_PO",
        "product_id": product_id,
        "is_low_stock": True,
        "reorder_quantity": reorder_qty,
        "po_draft": po_draft,
        "reason": reason
    }
    ctx.state["orchestrator_output"] = result
    yield Event(output=result)

# ---------------------------------------------------------------------------
# 7. Resume router — bypasses orchestrator on HITL resume
# ---------------------------------------------------------------------------
@node
def resume_router(ctx: Context, node_input: Any):
    stored = ctx.state.get("orchestrator_output")
    resume = ctx.resume_inputs
    if stored and isinstance(resume, dict) and "approve" in resume:
        yield Event(output=stored, route="RESUME")
    else:
        yield Event(output=node_input, route="__DEFAULT__")

# ---------------------------------------------------------------------------
# 8. Security error node
# ---------------------------------------------------------------------------
@node
def security_error_node(ctx: Context, node_input: Any):
    if not isinstance(node_input, dict):
        return
    yield Event(output=node_input)

# ---------------------------------------------------------------------------
# 9. Post-orchestrator HITL node
# ---------------------------------------------------------------------------
@node
async def post_orchestrator(ctx: Context, node_input: Any):
    if not isinstance(node_input, dict):
        return
    ctx.state["orchestrator_output"] = node_input

    action = node_input.get("action_required", "NO_ACTION")
    if action == "APPROVE_PO":
        if not ctx.resume_inputs or "approve" not in ctx.resume_inputs:
            yield RequestInput(
                interrupt_id="approve",
                message=(
                    f"⚠️ ATTENTION: Reorder required for Product: {node_input.get('product_id')} "
                    f"(Quantity: {node_input.get('reorder_quantity')}).\n"
                    f"Please review the PO draft:\n\n{node_input.get('po_draft')}\n\n"
                    f"Do you approve this Purchase Order? (yes/no)"
                )
            )
            return

        user_response = str(ctx.resume_inputs["approve"]).strip().lower()
        if user_response in ["yes", "y", "approve", "ok"]:
            yield Event(
                output={
                    "status": "APPROVED",
                    "product_id": node_input.get("product_id"),
                    "reorder_quantity": node_input.get("reorder_quantity"),
                    "po_draft": node_input.get("po_draft"),
                    "message": "Purchase Order approved and sent to supplier."
                },
                state={"approved": True, "status": "approved", "orchestrator_output": node_input}
            )
        else:
            yield Event(
                output={
                    "status": "REJECTED",
                    "product_id": node_input.get("product_id"),
                    "reorder_quantity": node_input.get("reorder_quantity"),
                    "po_draft": node_input.get("po_draft"),
                    "message": "Purchase Order was rejected by the manager."
                },
                state={"approved": False, "status": "rejected", "orchestrator_output": node_input}
            )
    else:
        yield Event(
            output={
                "status": "NO_ACTION",
                "product_id": node_input.get("product_id"),
                "reorder_quantity": 0,
                "po_draft": "",
                "message": f"No action taken. Reason: {node_input.get('reason')}"
            },
            state={"approved": False, "status": "no_action", "orchestrator_output": node_input}
        )

# ---------------------------------------------------------------------------
# 10. Final output node
# ---------------------------------------------------------------------------
@node
def final_output(ctx: Context, node_input: Any):
    if not isinstance(node_input, dict):
        return
    status = node_input.get("status")
    prod_id = node_input.get("product_id")
    msg = node_input.get("message")
    qty = node_input.get("reorder_quantity", 0)

    text = (
        f"### 📋 Inventory Planner Execution Summary\n"
        f"- **Product ID:** {prod_id}\n"
        f"- **Status:** `{status}`\n"
        f"- **Reorder Quantity:** {qty}\n"
        f"- **Result:** {msg}\n"
    )
    if qty and qty > 0:
        text += f"\n#### Purchase Order Details:\n```\n{node_input.get('po_draft')}\n```\n"

    yield Event(
        content=types.Content(
            role="model",
            parts=[types.Part.from_text(text=text)]
        )
    )
    yield Event(output=node_input)

# ---------------------------------------------------------------------------
# 11. Workflow and App
# ---------------------------------------------------------------------------
workflow_agent = Workflow(
    name="inventory_planner_workflow",
    edges=[
        ("START", security_checkpoint),
        (security_checkpoint, {"SECURITY_EVENT": security_error_node, "__DEFAULT__": resume_router}),
        (resume_router, {"RESUME": post_orchestrator, "__DEFAULT__": orchestrator_node}),
        (orchestrator_node, post_orchestrator),
        (post_orchestrator, final_output),
        (security_error_node, final_output),
    ],
    state_schema=WorkflowState,
)

app = App(
    root_agent=workflow_agent,
    name="app",
)
