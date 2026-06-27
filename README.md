# Inventory Planner

![AI Inventory Planner Cover Banner](assets/cover_banner.png)

An agentic workflow built on the Google ADK (Agent Development Kit) framework to automate inventory analysis, detect low stock levels, and coordinate vendor purchase orders (POs) with Human-in-the-Loop (HITL) manager approval.

## Prerequisites

Before running the project, make sure you have:
- **Python 3.11+** installed on your system.
- **uv**: Astral's high-performance Python package manager. [Install uv](https://docs.astral.sh/uv/getting-started/installation/).
- **Gemini API Key**: Obtain a free API key from Google AI Studio. [Get API Key](https://aistudio.google.com/apikey).

## Quick Start

1. Clone the repository:
   ```bash
   git clone <repo-url>
   cd inventory-planner
   ```

2. Set up your environment variables:
   ```bash
   cp .env.example .env
   # Open .env and add your GOOGLE_API_KEY
   ```

3. Install dependencies:
   ```bash
   make install
   ```

4. Launch the local development playground:
   ```bash
   make playground
   # This will open the playground interface at http://localhost:18081
   ```

## Architecture Diagram

The inventory planner is structured as a stateful ADK Workflow where deterministic mock database lookups are routed efficiently through Python nodes, minimizing API rate-limit errors on the free tier.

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

## How to Run

- **Playground (Interactive UI)**:
  ```bash
  make playground
  ```
  Runs the local playground web server on [http://localhost:18081](http://localhost:18081) with agent hot-reloading enabled.
- **Production runtime API server**:
  ```bash
  make run
  ```
  Launches the production-ready API server on port `8080` (utilizing `app.agent_runtime_app:agent_runtime`).
- **Tests**:
  ```bash
  make test
  ```
  Runs the automated unit and integration tests using `pytest`.

## Sample Test Cases

### 1. Low Stock Detection & PO Generation (Standard Approval Flow)
- **Input**: `Check inventory for prod-100`
- **Expected**: The system determines that stock level 12 is below the calculated reorder point of 42.5 (sales velocity 4.5 * lead time 5 days + safety stock 20). It calculates a reorder qty of 28, drafts a Purchase Order for vendor "Alpha Supplies", and halts asking for approval.
- **Check**: The playground UI prompts: `⚠️ ATTENTION: Reorder required for Product: prod-100... Do you approve this Purchase Order? (yes/no)`

### 2. Sufficient Stock (No Action Flow)
- **Input**: `Check inventory for prod-200`
- **Expected**: The system detects that `prod-200` has 85 units in stock, which is above the reorder point of 64.7. It sets the status to `NO_ACTION` and completes the run.
- **Check**: The playground outputs: `No action taken. Reason: Stock is sufficient. Stock=85, Reorder Point=64.7...`

### 3. Security Blocked Flow
- **Input**: `Check inventory for banned-vendor`
- **Expected**: The security checkpoint node flags the restricted vendor query, generates a JSON audit log showing `domain_rule_violation=True` with severity `CRITICAL`, routes to `security_error_node`, and ends execution safely.
- **Check**: The playground UI outputs: `Security Checkpoint Blocked Request: Restricted vendor/banned supplier accessed.`

## Troubleshooting

1. **Gemini API 429 Rate Limits (`RESOURCE_EXHAUSTED`)**
   - *Cause*: Standard free-tier keys are limited to 5 requests per minute.
   - *Fix*: The core inventory calculation runs entirely in fast, local Python logic rather than making sequential LLM calls. In addition, the SDK is patched to support automatic retry with exponential backoff on 429 errors. Simply wait a few seconds and try again.

2. **ValidationError: `1 validation error for dict[any,any]`**
   - *Cause*: Workflow nodes with strict `dict` annotations getting intermediate `types.Content` stream events from LLM nodes.
   - *Fix*: Changed parameters in `app/agent.py` to `Any` and added type checks (`if not isinstance(node_input, dict): return`). Ensure your custom nodes check for dictionary inputs.

3. **ValidationError: `actions.state_delta` expect dictionary**
   - *Cause*: Instantiating `Event` and passing `state=ctx.state` (which is a State object) instead of a plain delta dict.
   - *Fix*: Change all events to pass raw dict state deltas: `state={"approved": True, "status": "approved"}`.

## Demo Script

A spoken presentation script is available at [DEMO_SCRIPT.txt](DEMO_SCRIPT.txt). It provides a step-by-step walkthrough narration timed for approximately 3-4 minutes to demo this inventory planner.

## Push to GitHub

1. Create a new repo at https://github.com/new
   - Name: inventory-planner
   - Visibility: Public or Private
   - Do NOT initialize with README (you already have one)

2. In your terminal, navigate into your project folder:
   ```bash
   cd inventory-planner
   git init
   git add .
   git commit -m "Initial commit: inventory-planner ADK agent"
   git branch -M main
   git remote add origin https://github.com/<your-username>/inventory-planner.git
   git push -u origin main
   ```

3. Verify `.gitignore` includes:
   ```
   .env          ← your API key — must NEVER be pushed
   .venv/
   __pycache__/
   *.pyc
   .adk/
   ```

⚠️ **NEVER push `.env` to GitHub. Your API key will be exposed publicly.**
