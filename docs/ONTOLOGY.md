# Ontology and semantic layer

## Principle

HarnessLab uses ontology only where it earns its place. It is a tool for **querying runs and attributing failures**, not a feature on its own. Every use below has a decision gate: if it does not measurably help, it is cut or reduced.

## Where it is used (and where it is not)

| Area | Used? | Why |
|---|---|---|
| Trace schema (`observe`) | Yes, Week 4 | Typed entities and relations make runs queryable instead of flat logs; tenants make the queries per-tenant ([B2B.md](B2B.md)) |
| Failure taxonomy (`lab`) | Yes, Week 8 | A hierarchy lets the diagnosis engine reason from evidence to cause |
| Ablation result queries (`lab`) | Yes, Week 7-8 | Questions like "all retrieval runs that ended in timeout" become graph queries |
| Agent loop, sandbox, orchestrator | No | No semantic need; adding it would only add complexity |
| RDF/OWL/SPARQL stack | Optional, Week 10 | JSON-LD/RDF export only if time remains |

## Core entities (draft)

- `Tenant`, `Quota`
- `Task`, `Run`, `Step`
- `ModelCall`, `ToolCall`, `SandboxEvent`
- `Artifact` (file, patch, test output)
- `Failure`, `Evidence`, `Verdict`
- `Config` (prompt variant, context strategy, tool set, retry policy)

## Core relations (draft)

- `Tenant owns Run`, `Tenant owns Config`, `Tenant hasQuota Quota`
- `Run hasStep Step`, `Step precedes Step`
- `Step invokes ToolCall`, `ToolCall produces Artifact`
- `Failure observedIn Step`, `Failure supportedBy Evidence`
- `Failure causedBy Failure` (causal chains)
- `Run usesConfig Config`, `Run attemptsTask Task`

## Failure ontology (draft hierarchy)

```
Failure
  harness
    output-truncation
    parse-error
    tool-bug
    state-loss
  context
    missing-information
    misleading-information
    context-overflow
  model
    wrong-reasoning
    wrong-edit
    tool-misuse
  runtime
    timeout
    resource-limit
    sandbox-fault
    inference-server-fault
```

Example rule: a `tool-output` that was truncated, followed by a model step that ignores the missing part, implies `harness/output-truncation` as the root cause and `context/missing-information` as the effect.

## Implementation (kept light)

- Schema and ontology defined with typed Python models and JSON Schema.
- Runs stored in SQLite as entity and relation tables; no graph database.
- Causal rules written as plain Python predicates over the relation tables.
- Optional JSON-LD export in Week 10.

## Decision gates

1. **Week 4:** can a run be fully reconstructed from the typed trace alone? If not, the schema is revised before anything is built on it. **Result (Day 9): yes.** All 16 benchmark runs, plus error, tool-error and multi-step runs, rebuild to the same message list as the live run ([spec 003](specs/003-trace-schema.md)). The gate covers what the loop records today; it will be re-run whenever the schema changes.
2. **Week 8:** run the fault-injection experiment on two diagnosers, flat rules and ontology-based rules. Report accuracy for both, whatever the result.
3. If the ontology-based diagnoser is not at least as accurate and clearly easier to extend, reduce it to a documented taxonomy and say so in the write-up.
