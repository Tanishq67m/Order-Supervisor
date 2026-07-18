# Architecture Diagrams

All diagrams are [Mermaid](https://mermaid.js.org/). They render automatically on
GitHub and inside Notion (paste as a `mermaid` code block). Each one is reused in
the README and the Notion write-up.

---

## 1. System architecture (components & ports)

```mermaid
flowchart TB
    subgraph Client
        UI["Next.js UI · Tailwind<br/>localhost:3000"]
    end

    subgraph Backend["Python backend"]
        API["FastAPI · orchestration layer<br/>localhost:8000"]
        WORKER["Temporal Worker<br/>runs workflow + activities"]
    end

    subgraph Temporal["Temporal (Docker)"]
        TS["Temporal Server<br/>localhost:7233"]
        TUI["Temporal Web UI<br/>localhost:8080"]
    end

    subgraph Brain["Agent runtime"]
        CLS["Classifier<br/>cheap wake policy"]
        AGT["Main Agent<br/>Claude"]
    end

    DB[("PostgreSQL<br/>supervisors · runs · activity_log")]

    UI -- "REST" --> API
    API -- "start / signal / query" --> TS
    API -- "read/write" --> DB
    TS <-- "poll & execute" --> WORKER
    WORKER -- "activities do all I/O" --> DB
    WORKER --> CLS
    WORKER --> AGT
    AGT -- "messages API" --> CLAUDE["Anthropic Claude"]
    TS -.-> TUI
```

---

## 2. The workflow lifecycle — sleep / wake loop

```mermaid
stateDiagram-v2
    [*] --> Start
    Start --> Think : trigger 1 · workflow start
    Think --> Sleep : set next wake-up
    Sleep --> Think : trigger 3 · scheduled wake-up timer fires
    Sleep --> Classify : trigger 2 · signal event arrives
    Classify --> Think : important → wake main agent
    Classify --> Sleep : routine → stay asleep
    Sleep --> Paused : pause signal
    Paused --> Sleep : resume signal
    Think --> Finalize : terminal event / terminate / max age
    Sleep --> Finalize : terminal event / terminate / max age
    Finalize --> [*] : final report written
```

---

## 3. Processing one event (end-to-end sequence)

```mermaid
sequenceDiagram
    autonumber
    participant U as UI
    participant A as FastAPI
    participant T as Temporal
    participant W as Workflow/Worker
    participant C as Classifier
    participant G as Agent-Claude
    participant D as Postgres

    U->>A: POST /runs/{id}/events {shipment_delayed}
    A->>T: signal submit_event
    T-->>W: deliver signal (wakes the sleeping workflow)
    W->>C: classify(event) [activity]
    C-->>W: wake = true (high importance)
    W->>D: log event + wake decision
    W->>G: run_agent(memory + timeline + event) [activity]
    G-->>W: {reasoning, actions, new_memory, sleep_seconds}
    W->>D: log reasoning + update memory
    W->>D: execute_action → store activity record
    W->>D: go_to_sleep(next_wakeup)
    U->>A: GET /runs/{id} (poll every 2s)
    A->>D: read run + timeline
    A-->>U: live timeline + memory
```

---

## 4. The three inference triggers

```mermaid
flowchart LR
    S1["🟢 Workflow start"] --> AGENT
    S2["📩 Signal / event<br/>(passes classifier)"] --> AGENT
    S3["⏰ Scheduled wake-up<br/>(sleep timer fires)"] --> AGENT
    AGENT["🧠 Main agent inference"] --> OUT["actions · new memory · sleep duration · reasoning"]
```

---

## 5. Wake vs. sleep — the classifier decision

```mermaid
flowchart TD
    E["Incoming event"] --> K{"Known event type?"}
    K -- "No" --> ESC["⚠️ Escalate → wake<br/>(unknown-event safety)"]
    K -- "Yes" --> G{"Matches agent<br/>wake-up guidance?"}
    G -- "Yes" --> WAKE["Wake main agent"]
    G -- "No" --> IMP["Rank importance<br/>low / medium / high"]
    IMP --> TH{"importance ≥<br/>aggressiveness threshold?"}
    TH -- "Yes" --> WAKE
    TH -- "No" --> SLEEP["Log event · stay asleep<br/>until next scheduled wake-up"]
```

---

## 6. Workflow-owned completion rules

```mermaid
flowchart LR
    subgraph Advisory
        REC["Agent recommends close<br/>(logged only)"]
    end
    subgraph Owned["Workflow-owned rules (authoritative)"]
        T1["Terminal event<br/>e.g. delivered"]
        T2["Manual terminate<br/>from UI"]
        T3["Max workflow age<br/>reached"]
    end
    T1 --> FIN["Final agent pass →<br/>summary · actions · learnings · feedback"]
    T2 --> FIN
    T3 --> FIN
    REC -. "does NOT end the run" .-> FIN
    FIN --> DONE["Workflow completes"]
```

---

## 7. Data model

```mermaid
erDiagram
    SUPERVISORS ||--o{ RUNS : "template for"
    RUNS ||--o{ ACTIVITY_LOG : "timeline of"

    SUPERVISORS {
        uuid id PK
        text name
        text base_instruction
        jsonb available_actions
        text wakeup_aggressiveness
        int  default_wakeup_seconds
        text model
        int  max_age_seconds
    }
    RUNS {
        uuid id PK
        uuid supervisor_id FK
        text order_id
        text workflow_id
        text status
        text memory_summary
        text sleep_state
        timestamptz next_wakeup_at
        text wakeup_guidance
        jsonb final_output
    }
    ACTIVITY_LOG {
        bigserial id PK
        uuid run_id FK
        timestamptz ts
        text kind
        text name
        text summary
        jsonb payload
    }
```
