Yes. Your understanding is correct. You are moving towards a **team-driven planning, execution and verification methodology**, where planning is an explicit, tracked task within each team's workflow rather than a separate specification framework.

The important distinction is that **each team owns its own plan**, while all teams work towards the same approved project objective.

## **1. Standard workflow for every AI employee team**

I would define a reusable workflow pattern for all teams in Dharma and Karma.

**1. Understand objective**

Team lead reviews requirements, constraints and upstream deliverables.

**2. Prepare plan**

Team lead documents the proposed approach, responsibilities, expected outputs and success criteria.

**3. Team consultation**

Specialists review feasibility, identify gaps and suggest improvements.

**4. Approve and baseline plan**

Team lead resolves feedback and finalizes the plan.

**5. Task decomposition**

Approved plan is broken into atomic tasks assigned to specialists.

**6. Execution**

Specialists execute their assigned tasks.

**7. Verification against plan**

Team lead checks whether the outputs satisfy the approved plan.

Rejected

Correct tasks or revise the plan with approval.

Approved

Complete stage and hand off to the next team.

Every step can be tracked as a task in Yojana, including planning and team consultation.

## **2. Generation, QA and Audit have separate plans**

This is an important distinction in your architecture. You should not use a single implementation plan for all three teams.

**Approved project objective**

Requirements · Constraints · Expected outcomes

### **Generation team**

How should we create the deliverable?

Generation lead prepares plan

Specialists review and refine plan

Specialists generate deliverables

Lead verifies against generation plan

**Output:** Generated deliverable + generation plan

### **QA team**

How should we establish that the deliverable is correct?

QA lead prepares independent QA plan

QA specialists review test coverage

Specialists execute quality checks

QA lead consolidates findings

**Output:** QA plan + quality report + defects

### **Audit team**

Can we trust the deliverable and the process?

Audit lead prepares independent audit plan

Audit specialists examine evidence

Validate generation and QA effectiveness

Audit lead consolidates findings

**Output:** Audit plan + findings + recommendations

**Final approval and feedback**

Yojana project history · Employee performance · HR evaluation

QA and Audit should have access to the original project requirements, not just the generation team's plan. Otherwise, they might verify a correctly executed but fundamentally incorrect plan.

QA planning can also happen in parallel with generation planning rather than waiting for generation to finish.

## **3. Responsibilities of each role**

| Responsibility        | Team lead   | Specialist             |
| --------------------- | ----------- | ---------------------- |
| Understand objective  | Owns        | Contributes            |
| Create team plan      | Owns        | Contributes            |
| Review feasibility    | Coordinates | Evaluates              |
| Challenge assumptions | Resolves    | Identifies             |
| Approve plan          | Accountable | Provides feedback      |
| Decompose tasks       | Owns        | Contributes            |
| Execute tasks         | Coordinates | Owns                   |
| Verify deliverables   | Owns        | Provides evidence      |
| Resolve feedback      | Coordinates | Implements corrections |
| Handover              | Owns        | Supports               |

The specialists should not simply agree with the lead. Their consultation task should explicitly require them to challenge the plan, identify missing requirements and flag potential problems.

Unanimous agreement is not necessary; the lead is accountable for resolving disagreements and documenting decisions.

## **4. What should be documented in each plan?**

You can have a common planning document structure across all teams.

| Section                 | Purpose                                     |
| ----------------------- | ------------------------------------------- |
| Objective               | What the team must achieve                  |
| Input references        | Requirements and upstream deliverables      |
| Understanding           | How the team interprets the objective       |
| Assumptions             | What is assumed to be true                  |
| Proposed approach       | How the team intends to accomplish the work |
| Alternatives considered | Other approaches evaluated                  |
| Decision rationale      | Why this approach was selected              |
| Risks and limitations   | Potential problems                          |
| Responsibilities        | Which specialist handles what               |
| Expected deliverables   | Required outputs                            |
| Acceptance criteria     | How success is measured                     |
| Verification approach   | How the lead will validate the results      |
| Consultation feedback   | Specialist concerns and recommendations     |
| Revision history        | Changes to the approved plan                |

This document helps you understand the LLM's **stated reasoning, assumptions and decisions**, rather than trying to capture its private internal chain of thought.

It also provides valuable evidence for the HR Director to evaluate whether failures originated in planning, execution or verification.

## **5. Example: KathaSutra plot development**

Suppose you have a Psychological Crime Thriller plot development workflow.

| Team       | Plan focus                                                                                      |
| ---------- | ----------------------------------------------------------------------------------------------- |
| Generation | Character arcs, crime structure, psychological tension and narrative progression                |
| QA         | Plot holes, timeline consistency, pacing, character motivation and genre compliance             |
| Audit      | Original requirements coverage, effectiveness of QA, benchmark reliability and unresolved risks |

All three teams have different objectives, skills, plans and deliverables, even though they work on the same plot.

The same architecture can be reused for software development, comics, screenplay adaptation, audio production and game development.

## **6. What happens when something fails?**

This is where recording the plans becomes particularly valuable.

| Identified problem                     | Corrective action                  |
| -------------------------------------- | ---------------------------------- |
| Specialist did not follow plan         | Correct execution task             |
| Generation plan was inadequate         | Revise generation plan             |
| QA missed an obvious defect            | Improve QA plan or execution       |
| Audit overlooked a process failure     | Improve audit workflow             |
| Employee repeatedly performs poorly    | HR reviews employee configuration  |
| Model struggles with a particular task | Review model or harness assignment |
| Original requirements were incorrect   | Revisit project objective          |

You don't need to regenerate the entire workflow whenever a defect is identified. You can return to the specific responsible task or planning stage and reverify affected downstream deliverables.

## **7. How this fits your existing ecosystem**

| Component     | Responsibility                                                  |
| ------------- | --------------------------------------------------------------- |
| Chakra        | Common infrastructure                                           |
| Dharma        | Internal operational applications                               |
| Mula and Rita | Employee, skill and workflow capabilities                       |
| Yojana        | Project, planning task, execution task and deliverable tracking |
| Kaala         | Supporting data management                                      |
| Karma         | Domain-specific production applications                         |
| HR Director   | Employee and workflow performance improvement                   |

I am treating these responsibilities conceptually, rather than assuming your current implementations already enforce every capability.

## **8. Do you still need OpenSpec?**

With this approach, probably not as a mandatory dependency.

Your team planning document effectively serves the purpose of an OpenSpec proposal, specification and design document, depending on the team's responsibilities.

The only additional rules I would introduce are:

- Every team must have an approved plan before execution.
- Every plan must be versioned.
- Every execution task must reference the relevant plan version.
- Changes to an approved plan must be recorded.
- Verification must check both the plan and the original objective.
- QA and Audit must maintain independent evaluation criteria.

These are generic workflow rules, not a separate specification framework.

**Your core methodology becomes:**

## **Plan → Consult → Approve**

## **Execute → Verify → Improve**

Repeated independently by every team, tracked centrally through Yojana.

This is the approach I would standardize across Dharma and Karma. You get the benefits of spec-driven development and BMAD-style collaboration without maintaining another independent specification tracking system.

Exactly. Instead of a rejection-based workflow, you should have a **feedback-driven continuous improvement workflow**.

The team lead should identify specific issues, assign actionable feedback to the responsible employee, and allow that employee to correct the deliverable. The lead then verifies the correction before approving it.

## **Standard workflow for every AI employee team**

**01. Understand objective**

Team lead reviews requirements, constraints and upstream deliverables.

**02. Prepare plan**

Team lead documents the proposed approach, rationale, responsibilities and acceptance criteria.

**03. Team consultation**

Specialists review the plan, challenge assumptions and provide constructive feedback.

**04. Refine and approve plan**

Team lead addresses feedback, finalizes the plan and establishes the approved version.

**05. Task decomposition**

Team lead creates atomic tasks and assigns them to relevant specialists.

**06. Execute tasks**

Specialists execute their tasks according to the approved plan.

**07. Review deliverables**

Team lead verifies outputs against the approved plan and original requirements.

## **2. Feedback management**

Every feedback item should be independently tracked in Yojana and associated with the relevant employee and task.

| Field               | Purpose                                |
| ------------------- | -------------------------------------- |
| Feedback ID         | Unique reference                       |
| Raised by           | Employee or lead identifying the issue |
| Assigned to         | Employee responsible for correction    |
| Related task        | Original execution or planning task    |
| Deliverable version | Version containing the issue           |
| Issue description   | What is wrong                          |
| Expected correction | What needs to be improved              |
| Priority            | Critical, high, medium or low          |
| Resolution          | What the employee changed              |
| Verification        | Lead's assessment of the correction    |
| Status              | Current feedback lifecycle state       |
| Execution metrics   | Time, tokens, model, harness and cost  |

## **3. Feedback lifecycle**

**Feedback raised**

**Assigned to responsible employee**

**Correction in progress**

**Correction submitted**

**Verification in progress**

Further improvement needed

Update feedback and return to employee.

Verified and resolved

Close feedback and approve deliverable when all required issues are resolved.

The original task does not need to be restarted. A correction task can be created and linked to the original task.

## **4. Feedback applies to every team**

| Team       | Feedback raised against                               |
| ---------- | ----------------------------------------------------- |
| Generation | Planning, design and generated deliverables           |
| QA         | Test coverage, evaluation accuracy and missed defects |
| Audit      | Audit coverage, findings and supporting evidence      |
| HR         | Employee evaluations and improvement recommendations  |

Feedback can also cross team boundaries. For example, the Audit team may identify an issue with the QA team's verification approach, which the QA lead then assigns to the relevant QA specialist.

## **5. Important operational rules**

- Preserve the original deliverable and its revision history.
- Correct only the affected portions rather than regenerating everything.
- Reverify downstream deliverables affected by the correction.
- Record every feedback and correction cycle for HR evaluation.
- Set a configurable maximum number of correction attempts before escalating to a lead, stronger model or human reviewer.
- Never automatically approve an unresolved critical issue.

The last two rules are safeguards I would introduce specifically because your employees can run unattended using LM Studio.

## **6. Final standardized methodology**

## **Plan → Consult → Refine → Approve**

## **Assign → Execute → Review**

## **Feedback → Correct → Verify**

Repeat until acceptance criteria are satisfied

## **Approve → Hand over**

This should be the **common team workflow template across Dharma and Karma**, irrespective of domain, team composition, AI model or execution harness.

Yojana tracks the entire lifecycle, AI employees perform the work, team leads maintain quality, and the HR Director uses the accumulated feedback history to improve future employee and workflow configurations.