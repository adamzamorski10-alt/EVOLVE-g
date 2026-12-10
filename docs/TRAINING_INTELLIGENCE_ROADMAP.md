# EVOLVE — Training Intelligence Roadmap

**Status:** Active development direction  
**Last reviewed:** 2026-12-10  
**Scope:** Training-plan generation, exercise selection, loading, progression, execution evidence, evaluation and whole-plan adaptation.  
**Repository:** [adamzamorski10-alt/EVOLVE-g](https://github.com/adamzamorski10-alt/EVOLVE-g)

> This is the active execution roadmap for making EVOLVE's training system genuinely useful and reliable. It complements [STRENGTH_TRAINING_SYSTEM_DIRECTION.md](STRENGTH_TRAINING_SYSTEM_DIRECTION.md), which defines product requirements. It does not claim that planned work is already implemented. Always verify the actual checked-out commit, working tree, tests and runtime behavior before changing code.

## 1. Product outcome

EVOLVE should produce and adapt training plans with the judgement of a careful, experienced personal trainer: individualised, effective, feasible, progressive, explainable and appropriately conservative.

The goal is not to maximize exercise count, volume, complexity or benchmark scores. The goal is to find a sustainable training dose that fits the person's goal, training age, actual capabilities, equipment, schedule, constraints and recovery.

The deterministic system must remain useful without an LLM. AI may later help explain results or provide coaching, but must not bypass deterministic feasibility, progression or safety rules.

## 2. What success means

A plan is successful only when it is good in practice, not merely valid JSON or compliant with internal rules.

Every generated week should be assessed for:

- **Goal fit:** does the plan meaningfully serve the stated goal and priorities?
- **Exercise quality:** are the movements suitable, learnable, useful and compatible with the user's equipment and abilities?
- **Whole-week design:** are movement patterns, muscle groups, frequency and session order sensibly distributed?
- **Dose:** are sets, reps, effort and weekly volume appropriate to training experience and recovery?
- **Progression:** can the user progress from recorded performance without arbitrary or unsafe jumps?
- **Recovery and constraints:** does the plan avoid accumulating avoidable fatigue or ignoring known limitations?
- **Feasibility:** can the sessions realistically fit the available time, equipment and schedule?
- **Robustness:** does the system behave sensibly with missing, noisy, contradictory or sparse data?
- **Explainability:** can important choices and changes be explained in plain language?

A plan that passes structural tests can still fail the coaching-quality review.

## 3. Development principles

1. **Improve the existing system.** Do not rewrite the product or replace working subsystems without evidence that they block quality.
2. **Evidence before complexity.** Every new rule or model must address an observed failure mode and demonstrate improvement on representative cases.
3. **Quality over rule count.** Avoid accumulating arbitrary coefficients, thresholds and special cases.
4. **Deterministic core.** Exercise feasibility, safety constraints, prescriptions and adaptation remain testable and reproducible.
5. **Actual performance over demographic guesses.** Body measurements and generic experience labels must not be used as substitutes for observed exercise performance.
6. **Uncertainty is explicit.** Sparse or unreliable data should lead to conservative provisional decisions, not false precision.
7. **Adaptation is bounded and explainable.** One unusual session must not cause a major plan rewrite.
8. **No silent scope expansion.** Prioritise the strength-training MVP. Dedicated basketball integration, AI Coach/Manager, RAG, predictive ML and unrelated product domains remain deferred unless a concrete dependency is demonstrated.
9. **Benchmark decisions, not identical outputs.** Different plans can both be good; scoring must reward coaching quality rather than conformity to one template.
10. **Protect the user's working tree.** Never reset, overwrite, force-push or bulk-stage user changes. Establish the exact repository state before implementation.

## 4. Execution roadmap

The order below is intentional. Combine related work into meaningful deliveries; do not split work into tiny stages that do not produce a measurable product improvement.

### Stage A — Establish a trustworthy baseline

**Purpose:** ensure everyone is working from the same code and can distinguish committed implementation from local experiments.

Work:
- Identify the exact local HEAD, upstream HEAD, branch relationship and working-tree changes.
- Preserve all user changes; classify implementation, tests, reports, benchmark outputs and temporary scripts before deciding what belongs in version control.
- Bring the Training Intelligence Lab Phase 0 implementation and its documentation into the shared repository through a safe, reviewable integration.
- Run the relevant CI/test suite on the exact candidate commit.
- Fix only blockers that invalidate the training-system baseline or prevent reliable verification; avoid unrelated cleanup.

**Exit gate:** a reproducible shared commit, a clear account of remaining local changes, and a known test/CI baseline. No destructive Git operation is acceptable.

### Stage B — Make the Training Intelligence Lab a trustworthy evaluator

**Purpose:** use the Lab to reveal real coaching-quality failures, not to reward the code for following its own rules.

Work:
- Audit trace completeness and correctness across generation, execution, evaluation, progression and adaptation.
- Verify that traces describe actual decisions and inputs, not reconstructed or guessed explanations.
- Review evaluator criteria, weighting, evidence requirements and failure severity.
- Keep independent coaching judgement separate from implementation-rule compliance.
- Build and maintain a compact but representative benchmark suite using only profile fields the application truly supports.
- Include varied goals, experience levels, equipment, schedules, session durations, constraints and incomplete/noisy histories where supported.
- Compare candidate outputs with a stable baseline and record concrete failure examples.
- Check for evaluator blind spots and reward hacking; do not tune the generator solely to maximise its own evaluator score.

**Exit gate:** benchmark results are repeatable and useful for identifying meaningful strengths and weaknesses; human review can override a misleading score.

### Stage C — Raise the quality of generated training weeks

**Purpose:** make the first plan good before adding more adaptation complexity.

Work:
- Review exercise selection as part of the complete plan, not as isolated muscle-group matching.
- Enforce equipment and restriction compatibility as hard constraints.
- Evaluate movement-pattern coverage, exercise suitability, skill demands, progression potential and useful alternatives.
- Review weekly split, frequency, overlap, muscle contribution and session ordering.
- Calibrate volume and effort to goal, training age and available recovery; treat MEV/MRV/MAV as contextual heuristics, not universal physiological constants.
- Validate session duration against realistic set time, rest, transitions, warm-up and equipment changes.
- Check that priorities influence the plan without neglecting foundational balance.
- Prefer the minimum effective, sustainable dose over unnecessary volume.

**Exit gate:** representative benchmark profiles produce balanced, practical, goal-appropriate plans with no critical equipment, safety, scheduling or dose failures.

### Stage D — Make loading and progression evidence-led

**Purpose:** ensure prescriptions and progression respond to what the person can actually do.

Work:
- Audit the full path from planned sets/reps/load/effort to logged results and subsequent recommendations.
- Reconcile overlapping progression decisions in the exercise progression engine and whole-plan adaptation so they cannot issue inconsistent prescriptions.
- Use exercise-specific performance evidence (completed reps, actual load, set effort/RIR where reliable, consistency and technique confidence where available).
- Treat initial loads as provisional until calibrated through safe, submaximal normal training.
- Do not infer working strength from body mass, sex, height or generic multipliers.
- Handle equipment increments, bodyweight movements, unilateral exercises, substitutions and changed exercise variants explicitly.
- Require sufficient evidence before progressing, reducing or declaring stagnation.
- Make recommendations bounded, reversible and explainable.

**Exit gate:** repeated realistic training histories produce coherent, conservative and useful progression decisions, including sparse-data and edge cases.

### Stage E — Improve recovery-aware whole-plan adaptation

**Purpose:** make the plan respond to sustained evidence without overreacting.

Work:
- Verify how recovery constraints affect the effective plan and whether those constraints survive through execution and adaptation.
- Separate a single poor session from a sustained trend.
- Consider completion, performance, effort, user-reported recovery and schedule adherence only where the data is genuinely available and reliable.
- Ensure adaptation respects hard safety and equipment constraints.
- Avoid treating heuristic recovery-decay formulas as established physiology.
- Explain what changes, why, how confident the system is and what evidence would change the recommendation.
- Keep meaningful plan revisions reviewable and auditable.

**Exit gate:** adaptation improves fit over multiple sessions without oscillation, unexplained changes or excessive response to noisy data.

### Stage F — Validate the first genuinely usable release

**Purpose:** demonstrate that the complete training loop works for real use.

Work:
- Validate onboarding/profile inputs → plan generation → TODAY/session → set logging → results → progression/adaptation → next effective plan.
- Test realistic end-to-end scenarios and data histories, not just isolated functions.
- Review generated plans manually as a coach would, including exercise substitutions and imperfect adherence.
- Verify persistence, ownership, migration safety and regression behavior for the touched flows.
- Check practical usability on desktop and mobile.
- Document known limitations honestly; do not claim trainer-level quality where evidence is insufficient.

**Exit gate:** a user can repeatedly use the complete training loop, receive sensible plans and adaptations, and understand the important recommendations. No unresolved critical safety, data-integrity or core-flow defect remains.

## 5. Research and external references

External projects are sources of patterns to inspect, not codebases to copy wholesale.

- **GymCoach** — useful ideas to evaluate: readiness check-ins, return-to-training calibration, equipment-aware loading, transparent decision context and weekly review. Reimplement only when a specific EVOLVE gap is demonstrated.
- **wger** — potential reference for exercise catalogue coverage and metadata. Do not replace EVOLVE's catalogue or import data without checking licensing, quality, mapping and user-facing consistency.
- **FitForge** — recovery-decay logic is heuristic; do not copy its time constants as physiological facts.
- **FitDSA** — time-allocation algorithms are only worth considering if EVOLVE benchmarks expose a real scheduling/optimisation problem.
- **FitCoach AI / TrainerAI** — possible future AI evaluation or knowledge-system ideas, not a reason to add RAG, vector databases or predictive ML to the current deterministic core.

Use current, high-quality exercise-science sources and age-appropriate evidence when changing training rules. Adult resistance-training guidance must not automatically be generalised to adolescents or every athletic population. Research informs judgement; it does not replace validation in EVOLVE's actual user scenarios.

## 6. Explicitly deferred

Unless a concrete blocker or product need changes the decision, do not prioritise:
- LLM-controlled plan generation or autonomous training decisions;
- AI Coach / AI Manager integration;
- RAG, vector databases or predictive ML;
- broad recovery-model simulation;
- dedicated basketball programming and automatic basketball/strength scheduling;
- unrelated UI redesigns, migrations or infrastructure projects;
- copying another project's architecture or code wholesale.

## 7. Definition of done for every substantial change

A substantial change is complete only when:

1. The observed problem and intended user benefit are stated.
2. The relevant code path and data flow are understood.
3. The implementation is narrow, maintainable and consistent with existing architecture.
4. Tests cover normal, boundary, missing-data and regression cases as appropriate.
5. The benchmark demonstrates a meaningful improvement or confirms that quality did not regress.
6. Generated plans/adaptations receive a coaching-quality review, not only a code-rule check.
7. Limitations and remaining risks are documented.
8. The exact commit and test results are reported.

Do not claim tests were run unless they were actually executed. Do not claim a plan is trainer-quality based on evaluator score alone.

## 8. Working protocol for AI agents

Before editing:
- inspect repository instructions and relevant documentation;
- verify branch, HEAD, upstream and working-tree status;
- read the current implementation and tests;
- identify user changes and preserve them;
- propose a bounded implementation plan for the selected substantial delivery.

During implementation:
- avoid unrelated refactors and broad formatting churn;
- do not create duplicate sources of truth;
- do not add dependencies or data models without a demonstrated need;
- keep deterministic decisions explainable;
- update tests and documentation with behavior changes.

After implementation:
- run targeted tests, then the relevant broader suite;
- inspect the diff for accidental changes;
- report exact commands, outcomes, skipped tests and unresolved failures;
- compare benchmark outputs against the baseline;
- leave commits and merges reviewable; never force-push or discard user work.

## 9. Current checkpoint and handoff

The local working copy reported by the user on 2026-12-10 had:
- branch `main` one commit ahead of `origin/main`;
- local HEAD `d1b17533ab327bf535df8d0f8fad47cf3934095e` (`feat(evolve): complete training intelligence lab phase 0`);
- numerous modified application, test, documentation and UI screenshot files;
- additional benchmark reports/results and temporary validation scripts.

The public GitHub `main` inspected while preparing this roadmap did **not** contain that local commit. The commit was not fetchable from GitHub at the time of writing. Therefore this document is initially published on a planning branch and must not be mistaken for proof that Phase 0 or the user's uncommitted work has been merged to `main`.

**Next action:** safely reconcile the local worktree and local Phase 0 commit with the remote repository, inspect the benchmark/evaluator work already present locally, then update this checkpoint on the shared development branch. Do not reset, force-push, or blindly stage all files.
