# PawPal+ System Architecture

## Overview

PawPal+ is a pet care planning system that combines deterministic scheduling logic with retrieval-augmented generation (RAG) to provide grounded, explainable care recommendations.

```mermaid
graph TB
    subgraph "User Interfaces"
        UI["🖥️ Streamlit UI<br/>(app.py)"]
        DEMO["📟 Terminal Demo<br/>(main.py)"]
    end

    subgraph "Input & Processing"
        USER["👤 User Input<br/>Pet info, questions"]
        QUERY["Query Processing<br/>Pet description + question"]
    end

    subgraph "Retrieval Layer (rag.py)"
        KB["📚 Knowledge Base<br/>(knowledge/*.md)"]
        INDEX["TF-IDF Index<br/>Term frequencies & IDF weights"]
        RETRIEVE["🔍 Retriever<br/>Cosine similarity search"]
        CONTEXT["Context Formatter<br/>Source-tagged passages"]
    end

    subgraph "Generation Layer (advisor.py)"
        ADVISOR["🤖 AI Care Advisor<br/>Claude API"]
        SCHEMA["JSON Schema<br/>Structured output"]
        OFFLINE["⚡ Offline Fallback<br/>Retrieval-only mode"]
        PARSE["Response Parser<br/>Extract tasks & advice"]
    end

    subgraph "Core Logic Layer (pawpal_system.py)"
        OWNER["Owner"]
        PET["Pet"]
        TASK["Task"]
        SCHED["Scheduler<br/>Sorting, filtering,<br/>conflict detection"]
        PLAN["DailyPlan<br/>Reasoned schedule"]
    end

    subgraph "Guardrails & Verification"
        LOG["📋 Logging<br/>pawpal.rag, pawpal.advisor"]
        SOURCES["✓ Source Citations<br/>Grounding flag"]
        TESTS["🧪 Test Suite<br/>(tests/test_pawpal.py)"]
    end

    subgraph "Output"
        OUTPUT["📋 Daily Schedule<br/>Tasks with reasoning"]
        DISPLAY["Display Plan<br/>Streamlit / Terminal"]
    end

    %% Data flows
    USER -->|Input| UI
    USER -->|Input| DEMO
    UI -->|Pet data, questions| QUERY
    DEMO -->|Hardcoded tasks| QUERY
    
    QUERY -->|Query expansion| RETRIEVE
    KB -->|Load on startup| INDEX
    INDEX -->|TF-IDF vectors| RETRIEVE
    RETRIEVE -->|Top-k chunks| CONTEXT
    CONTEXT -->|Formatted passages| ADVISOR
    CONTEXT -->|Fallback passages| OFFLINE
    
    ADVISOR -->|System prompt + context| SCHEMA
    SCHEMA -->|JSON format| PARSE
    PARSE -->|Structured data| TASK
    OFFLINE -->|Retrieval-only answer| PARSE
    
    TASK -->|Add to pet| PET
    PET -->|List all tasks| SCHED
    OWNER -->|Preferences| SCHED
    SCHED -->|Sort, filter, check| PLAN
    PLAN -->|Explain reasoning| OUTPUT
    
    ADVISOR -.->|Log calls & results| LOG
    RETRIEVE -.->|Log queries & hits| LOG
    PARSE -.->|Verify grounding| SOURCES
    
    OUTPUT -->|Display| DISPLAY
    
    TASK -->|Unit tested| TESTS
    SCHED -->|Sorting, filtering, conflicts| TESTS
    ADVISOR -->|Offline mode tested| TESTS
    
    %% Styling
    classDef interface fill:#e1f5ff,stroke:#01579b,color:#000
    classDef rag fill:#f3e5f5,stroke:#4a148c,color:#000
    classDef advisor fill:#fff3e0,stroke:#e65100,color:#000
    classDef logic fill:#e8f5e9,stroke:#1b5e20,color:#000
    classDef guard fill:#fce4ec,stroke:#880e4f,color:#000
    classDef output fill:#f1f8e9,stroke:#33691e,color:#000
    
    class UI,DEMO interface
    class KB,INDEX,RETRIEVE,CONTEXT rag
    class ADVISOR,SCHEMA,OFFLINE,PARSE advisor
    class OWNER,PET,TASK,SCHED,PLAN logic
    class LOG,SOURCES,TESTS guard
    class OUTPUT,DISPLAY output
```

## Component Details

### 1. **User Interfaces** (Entry Points)
- **Streamlit UI** (`app.py`): Interactive web interface for adding pets, tasks, and viewing plans
- **Terminal Demo** (`main.py`): Demonstrates all scheduling features in the terminal

### 2. **Retrieval Layer** (`rag.py`)
- **Knowledge Base**: 6 markdown files covering dog care, cat care, seniors, nutrition, etc.
- **TF-IDF Index**: Built on startup; no external vector DB needed
- **Retriever**: Given a query, returns top-k most relevant passages by cosine similarity
- **Context Formatter**: Tags each passage with its source file for grounding

**Key Design Choice**: No dependencies on heavy vector DBs or embedding APIs — everything runs locally with deterministic TF-IDF scoring.

### 3. **Generation Layer** (`advisor.py`)
- **AI Care Advisor**: Calls Claude API with retrieved context + system prompt
- **Structured Output**: Forces JSON schema to ensure reliable task parsing
- **Offline Fallback**: If no API key or network fails, returns retrieval-only summary (honest degradation)
- **Response Parser**: Extracts advice text, sources used, and proposed tasks

**Key Design Choice**: Grounding guardrails prevent hallucination; the model can only cite retrieved passages and must explicitly flag when the knowledge base is insufficient.

### 4. **Core Logic Layer** (`pawpal_system.py`)
- **Owner**: Manages pets and preferences (day start time)
- **Pet**: Holds a list of care tasks
- **Task**: A schedulable unit of work (title, duration, priority, time, frequency)
- **Scheduler**: Implements deterministic algorithms:
  - `sort_by_time()`: Chronological ordering
  - `filter_by_pet()`, `filter_by_status()`: Subset queries
  - `detect_conflicts()`: Warn on overlapping times
  - `generate_plan()`: Priority-fitted packing with reasoning
  - `mark_task_complete()`: Handle recurring tasks
- **DailyPlan**: Output structure with explanation of why tasks were scheduled/skipped

**Key Design Choice**: All logic is testable and deterministic; the AI advisor proposes tasks, but the scheduler makes the final plan.

### 5. **Guardrails & Verification**
- **Logging**: 
  - `pawpal.rag`: Every retrieval query and its top-k hits
  - `pawpal.advisor`: Every model call, fallback, and refusal
- **Source Citations**: Each advice response includes the files it relied on
- **Test Suite** (`tests/test_pawpal.py`): Covers sorting, filtering, conflict detection, recurrence, and edge cases

### 6. **Output**
- **Daily Schedule**: List of tasks with reasoning (why included/skipped)
- **Display**: Rendered in Streamlit UI or terminal

## Data Flow

### Scenario: "How should I care for my senior dog?"

```
1. User types question in Streamlit UI
                ↓
2. Query expands: "senior dog, how should I care"
                ↓
3. Retriever searches knowledge base → ["senior_pets.md", "dog_care.md"]
                ↓
4. Advisor receives context + question → Claude API
                ↓
5. Claude responds with:
   - Advice text (grounded in passages)
   - Suggested tasks (e.g., "Gentle 20-min walk, low impact")
   - Source list + grounding flag
                ↓
6. Tasks converted to Task objects → added to pet
                ↓
7. Scheduler generates daily plan (sorts by priority, checks time conflicts)
                ↓
8. Plan displayed with reasoning + logged sources
```

## Integration Points

| Input | Processing | Output | Validation |
|-------|-----------|--------|-----------|
| User question | RAG retrieval | Context passages | Logged queries & hits |
| Retrieved context | Claude generation | Structured JSON | Schema validation |
| Generated tasks | Task creation | Task objects | Unit tests |
| All tasks | Scheduler | Daily plan | Conflict detection + test suite |
| Human review | Logging system | Audit trail | Source citations |

## Testing Strategy

1. **Unit tests** (`tests/test_pawpal.py`):
   - Task creation and completion
   - Sorting (chronological + priority)
   - Filtering (by pet, by status)
   - Conflict detection
   - Recurring task logic
   - Budget edge cases

2. **Integration tests**:
   - Advisor offline fallback (no API key required)
   - Context formatting (source tags preserved)
   - Task-to-scheduler pipeline

3. **Manual/Human validation**:
   - Review advisor's grounding flag (is advice truly from knowledge base?)
   - Check daily plan reasoning (does the schedule make sense?)
   - Verify source citations (can user find passages in knowledge base?)

## Reproducibility

- **No external services required**: RAG runs with local TF-IDF; advisor gracefully degrades offline
- **No API key required to demo**: Set `ANTHROPIC_API_KEY` only if you want Claude; otherwise uses retrieval-only fallback
- **Deterministic scheduling**: Same inputs → same plan (no randomness in scheduler)
- **Logged audit trail**: Every retrieval and advisor call is logged for inspection

## Architecture Decisions

| Decision | Why | Tradeoff |
|----------|-----|----------|
| TF-IDF instead of embeddings | No external dependencies; deterministic; transparent scoring | Limited semantic understanding vs. embeddings |
| Offline fallback | Honest degradation; demo works anywhere | Less capable without API |
| Structured JSON output | Reliable parsing; direct Task mapping | Less creative/conversational responses |
| Guardrails in system prompt | Prevent hallucination; force source citation | More verbose, sometimes refusals |
| Deterministic scheduler | Testable, explainable, predictable | Less flexible than greedy/heuristic approaches |
