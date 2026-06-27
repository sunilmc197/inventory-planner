# Submission Write-Up: Inventory Planner ADK Agent

![AI Inventory Planner Cover Banner](assets/cover_banner.png)

## Problem Statement
In supply chain management, keeping track of stock levels, sales velocity, and vendor lead times manually is error-prone. Ordering too late leads to stockouts and lost revenue, while ordering too early leads to high holding costs. 

The **Inventory Planner ADK Agent** addresses this need by automating inventory analysis and PO drafting. It connects directly to live inventory data sources, calculates optimal reorder points, drafts purchase orders, and presents them for approval. By keeping humans in the loop, it provides safe, automated stock replenishment.

## Solution Architecture

The system is designed as a stateful, directional workflow graph using the Google Agent Development Kit (ADK) Workflow framework:

```mermaid
graph TD
    START[START] --> SecurityCheckpoint[Security Checkpoint]
    SecurityCheckpoint -->|__DEFAULT__| ResumeRouter{Resume Router}
    SecurityCheckpoint -->|SECURITY_EVENT| SecurityErrorNode[Security Error Node]
    ResumeRouter -->|__DEFAULT__| OrchestratorNode[Orchestrator Node]
    ResumeRouter -->|RESUME| PostOrchestrator[Post-Orchestrator Node]
    OrchestratorNode --> PostOrchestrator
    PostOrchestrator -->|APPROVE_PO - RequestInput| UserApproval[Manager Approval HITL]
    UserApproval -->|Approve/Reject| PostOrchestrator
    PostOrchestrator --> FinalOutput[Final Output Node]
    SecurityErrorNode --> FinalOutput
    FinalOutput --> END[END]

    subgraph "Deterministic MCP Tools"
        OrchestratorNode -.-> check_inventory
        OrchestratorNode -.-> get_sales_velocity
        OrchestratorNode -.-> get_vendor_info
    end
```

![Workflow Diagram](assets/workflow_diagram.png)

## Concepts Used

1. **ADK Workflow**: Main state machine coordination defined in [app/agent.py](file:///c:/Users/mlcha/OneDrive/Desktop/Sunil project/adk_workspace/inventory-planner/app/agent.py#L324).
2. **LlmAgent**: Used for writing the professional purchase order draft in [app/agent.py](file:///c:/Users/mlcha/OneDrive/Desktop/Sunil project/adk_workspace/inventory-planner/app/agent.py#L44).
3. **Security Checkpoint**: Implemented in [app/agent.py](file:///c:/Users/mlcha/OneDrive/Desktop/Sunil project/adk_workspace/inventory-planner/app/agent.py#L61) to sanitize PII, block prompt injections, and check vendor restrictions.
4. **MCP Server**: Defined in [app/mcp_server.py](file:///c:/Users/mlcha/OneDrive/Desktop/Sunil project/adk_workspace/inventory-planner/app/mcp_server.py#L1) using the FastMCP SDK, providing mock database connections.
5. **Human-In-The-Loop (HITL) Flow**: Uses `RequestInput` in [app/agent.py](file:///c:/Users/mlcha/OneDrive/Desktop/Sunil project/adk_workspace/inventory-planner/app/agent.py#L224) to wait for a human manager's manual approval.

## Security Design

1. **PII Scrubbing**: Searches for email addresses and phone numbers in incoming user messages and redacts them prior to downstream processing, keeping sensitive data out of LLM prompts.
2. **Prompt Injection Protection**: Screens user queries against common override terms (e.g. `"ignore previous instructions"`) to safeguard downstream agents from prompt hijacking.
3. **Domain-Specific Rules**: Blocks prohibited vendor queries (e.g. containing `"banned-vendor"` or `"restricted-vendor"` keywords) and logs critical audit events in JSON format.

## MCP Server Design

The MCP server connects to live inventory databases and exposes three primary read-only tools and one write tool:
- `check_inventory`: Returns current stock, safety stock levels, and vendor lead times.
- `get_sales_velocity`: Returns average daily units sold.
- `get_vendor_info`: Returns vendor names, pricing, and minimum order requirements.
- `send_purchase_order`: Sends the completed PO order to the vendor once approved.

## Human-in-the-Loop (HITL) Flow

A purchase order represents a financial commitment. Thus, the workflow never submits a PO to a vendor directly. If stock is low:
1. The orchestrator drafts the PO text.
2. `post_orchestrator` raises a `RequestInput` interrupt with ID `approve`, pausing the workflow.
3. The playground UI captures the manager's `yes` or `no` response.
4. The `resume_router` detects the response, bypasses the orchestrator, and routes directly to the completion/reorder logic.

## Demo Walkthrough

Refer to the 3 standard cases described in `README.md` to see the step-by-step trace of standard reordering, sufficient stock skipping, and security checkpoint blocks.

## Impact & Value Statement

By automating the critical step of tracking stock levels while enforcing strict safety, policy, and human checkpoints:
- **Procurement managers** save hours checking spreadsheets.
- **Holding costs** are minimized by ordering only when required.
- **Stockouts** are mitigated by automatically accounting for sales velocity and lead times.
