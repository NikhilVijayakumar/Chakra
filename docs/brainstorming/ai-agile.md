Yes. Your understanding is correct. You are essentially designing an **AI-native Agile project management methodology**, where traditional Scrum concepts are retained, but sprint planning is based on AI execution capacity, token budgets, runtime performance and human availability rather than a fixed two-week calendar.

This makes Yojana much more than a conventional project tracker, without requiring it to become another OpenSpec or BMAD implementation.

## **1. Project management hierarchy**

I would standardize the following hierarchy across Dharma and Karma.

### **Project**

Product Owner

Vision, objectives, scope and success criteria

### **Milestones**

Product Owner

Major outcomes, priorities and delivery expectations

### **Story backlog**

Project Manager / Scrum Master + Business Analyst

Identify, detail, review and prioritize stories

### **Sprint**

Project Manager / Scrum Master

Select stories based on execution capacity and constraints

### **Story execution**

Team Lead

Own the story, prepare plan and consult specialists

### **Tasks**

Specialist AI Employees

Execute atomic tasks according to the approved plan

### **Feedback and corrections**

Team Lead + Responsible Specialists

Review, correct, verify and approve

The important principle is **progressive decomposition**.

The Product Owner does not create individual tasks. The Project Manager does not need to plan the technical implementation of every story in advance. The Team Lead decomposes a story into executable tasks only when that story is selected for an upcoming sprint.

## **2. Roles and responsibilities**

| Role             | Ownership              | Responsibilities                                            |
| ---------------- | ---------------------- | ----------------------------------------------------------- |
| Product Owner    | Project and milestones | Vision, scope, priorities, milestone acceptance             |
| Project Manager  | Project delivery       | Dependencies, resources, risks and delivery planning        |
| Scrum Master     | Sprint                 | Capacity planning, execution coordination and impediments   |
| Business Analyst | Story requirements     | Detailed requirements, constraints and acceptance criteria  |
| Team Lead        | Story                  | Planning, consultation, task decomposition and verification |
| Specialist       | Task                   | Generation, implementation, analysis or correction          |
| QA Lead          | Quality assurance      | Independent verification planning                           |
| Audit Lead       | Audit                  | Independent assessment of process and deliverables          |
| HR Director      | Workforce improvement  | Employee, model, harness and workflow performance           |

Initially, the Project Manager and Scrum Master could be a single AI employee. You can separate them later if the operational complexity justifies it.

## **3. The same planning and feedback methodology at every level**

Your previous team workflow should not be restricted to generation teams. It should apply at every level of the organization.

**Project level**

Product Owner

Define milestones → Consult management team → Refine → Approve

**Milestone level**

Project Manager + Business Analyst

Identify stories → Detail requirements → Review → Refine → Approve

**Sprint level**

Scrum Master / Project Manager

Estimate capacity → Select stories → Consult leads → Approve

**Story level**

Team Lead

Prepare plan → Consult specialists → Refine → Assign tasks

**Task level**

Specialist

Execute → Receive feedback → Correct → Submit for verification

This provides a consistent organizational methodology instead of having different planning mechanisms for different employees.

## **4. Story lifecycle**

A story should be the primary unit of delivery and accountability.

Story identified

Business Analyst details requirements

Management review and feedback

Story approved and added to backlog

Story selected for sprint

Team Lead prepares execution plan

Specialists consult and refine plan

Tasks created and assigned

Tasks executed

Feedback, correction and verification

Story approved and completed

All milestone stories can initially be identified and added to the backlog. Detailed requirements can be progressively refined, but technical task decomposition should primarily happen for stories entering the sprint.

This avoids spending tokens planning implementation details that may change before execution.

## **5. AI-native sprint planning**

This is where your methodology fundamentally differs from traditional Scrum.

| Dimension       | Traditional Scrum     | Your AI-native methodology            |
| --------------- | --------------------- | ------------------------------------- |
| Sprint duration | Usually 1–4 weeks     | Hours or execution windows            |
| Capacity        | Employee availability | AI runtime and human availability     |
| Estimation      | Story points or hours | Benchmarked time and tokens           |
| Execution cost  | Human working hours   | Tokens, API cost and GPU hours        |
| Productivity    | Team velocity         | Task throughput and quality           |
| Availability    | Working hours         | Potentially 24/7                      |
| Bottleneck      | Human resources       | GPU, model, rate limits and approvals |
| Improvement     | Sprint retrospective  | HR and benchmark-driven optimization  |

Rather than committing to a two-week sprint, you could define a sprint using multiple constraints:

- Maximum execution hours.
- Maximum token budget.
- Maximum financial cost.
- Available AI harnesses and models.
- Available GPU and compute resources.
- Human supervision availability.
- Story priorities and dependencies.

The sprint completes when its committed stories satisfy their acceptance criteria, or reaches its configured resource limit and requires replanning.

## **6. Benchmark-driven estimation**

You should maintain historical benchmarks for each combination of:

**Task type × Employee × Harness × Model × Execution configuration**

For example, the following numbers are illustrative, not measured benchmarks.

| Task type             | Harness     | Avg. tokens | Avg. time | Supervision |
| --------------------- | ----------- | ----------- | --------- | ----------- |
| Requirements analysis | LM Studio   | 6,000       | 5 min     | Unattended  |
| Story planning        | LM Studio   | 8,000       | 8 min     | Unattended  |
| Code implementation   | Claude Code | 20,000      | 12 min    | Conditional |
| Screenplay generation | LM Studio   | 15,000      | 15 min    | Unattended  |
| Quality review        | Codex       | 12,000      | 8 min     | Conditional |
| Security audit        | OpenCode    | 25,000      | 20 min    | Conditional |

The HR Director can continuously improve these estimates using actual execution history.

### **Metrics to collect**

| Category          | Metrics                                                |
| ----------------- | ------------------------------------------------------ |
| Tokens            | Input, output, cached and total tokens where available |
| Performance       | Prompt processing speed, generation tokens per second  |
| Time              | Execution time, queue time, tool execution time        |
| Human involvement | Approval count, approval waiting time                  |
| Quality           | Benchmark score, first-pass success rate               |
| Rework            | Feedback count, correction attempts                    |
| Reliability       | Failures, retries, timeouts                            |
| Cost              | Cloud cost, local GPU hourly cost                      |

Do not use token generation speed alone to estimate completion time. Coding agents may spend significant time reading files, executing commands, running tests and waiting for permissions.

Also, an employee that generates quickly but requires five correction cycles may be less efficient than a slower employee that produces an acceptable result on the first attempt.

## **7. Human-assisted vs unattended execution**

I would introduce three execution modes instead of just two.

**Unattended execution**

Runs without human interaction using preapproved capabilities.

Suitable for LM Studio generation, analysis, planning and automated verification.

**Conditionally unattended execution**

Runs automatically within approved permissions but pauses when additional authorization is required.

Potentially suitable for Claude Code, Codex, OpenCode and other configurable harnesses.

**Human-supervised execution**

Requires a human for decisions, permissions or creative approvals.

Suitable for sensitive changes, major decisions and final approvals.

One correction to your assumption: Claude Code, Codex and other agent harnesses do not necessarily require human presence for every task. Some support non-interactive execution and configurable permission policies.

Similarly, LM Studio is an inference runtime; whether its employees can work unattended depends on the orchestration and tools you provide.

Therefore, execution mode should be determined by the **employee, task, harness configuration and permission policy**, not hardcoded solely against the harness name.

The user should retain control over which execution modes are permitted.

## **8. Sprint capacity calculator**

This is an example of how Yojana could estimate sprint capacity based on the selected runtime and available execution window.

## **AI sprint capacity planner**

Illustrative single-runtime, sequential execution estimate

Execution window (hours)

Output tokens per task

Output token budget

GPU cost per hour (₹)

Generation speed

**25 tokens/sec**

Non-generation overhead

**25%**

Additional rework tokens

**20%**

Estimated task capacity

# **41 tasks**

Average time per task

# **10.7 min**

Estimated output tokens

# **4,92,000**

Estimated GPU cost

# **₹72.89**

Actual planning must also account for input tokens, task dependencies, resource contention, planning tasks, approval delays and model-specific performance.

For your local setup, multiple AI employees do not necessarily mean multiple employees can execute simultaneously. If they share the same GPU, Yojana needs to schedule them against that shared resource.

Cloud harnesses can potentially execute concurrently while LM Studio processes local tasks.

## **9. User-selectable sprint strategies**

The user could choose a sprint strategy when initiating a sprint.

| Strategy          | Execution approach                                       |
| ----------------- | -------------------------------------------------------- |
| Local only        | LM Studio for all supported tasks                        |
| Cloud only        | Selected cloud agent harnesses                           |
| Hybrid            | Local generation, cloud review and correction            |
| Fully unattended  | Only tasks with unattended permission policies           |
| Human supervised  | Tasks requiring interactive decisions allowed            |
| Cost optimized    | Lowest expected cost while meeting quality thresholds    |
| Time optimized    | Fastest suitable execution configuration                 |
| Quality optimized | Best-performing employees and models based on benchmarks |

These can be presets rather than separate workflows. The story requirements and acceptance criteria remain unchanged; only the execution strategy changes.

## **10. Example of a 24-hour execution plan**

Assume the user has selected a hybrid execution strategy.

### **Illustrative daily execution schedule**

Local unattended

Cloud execution

Human interaction

Local work can continue while the user is unavailable. Permission-dependent tasks can be scheduled around human availability.

This is particularly aligned with your original objective of allowing LM Studio to perform heavy work while you are sleeping or away, and using cloud agents for higher-quality review and targeted improvements.

## **11. Sprint completion and retrospective**

At the end of each sprint, the Project Manager and HR Director should evaluate both delivery and workforce performance.

| Project Manager         | HR Director                       |
| ----------------------- | --------------------------------- |
| Stories completed       | Employee effectiveness            |
| Stories carried forward | Model effectiveness               |
| Milestone progress      | Harness effectiveness             |
| Planned vs actual time  | Planned vs actual tokens          |
| Dependency issues       | Correction frequency              |
| Delivery risks          | Quality vs cost                   |
| Next sprint priorities  | Recommended configuration changes |

These results feed into the next sprint's capacity planning.

Over time, Yojana should become increasingly accurate at estimating how much work can be completed with a particular employee team and runtime configuration.

## **12. Final architecture**

## **Yojana**

Project · Milestone · Backlog · Sprint · Story · Task

**Mula & Rita**

Employees, teams, skills and workflows

**Kaala**

Supporting operational data and history

**Benchmark-driven sprint planning**

Time · Tokens · Cost · Quality · Human availability

**AI employee execution**

LM Studio · Claude Code · Codex · OpenCode · Antigravity

**HR Director**\
Performance analysis and continuous improvement

Historical benchmarks inform the next sprint

## **13. What this methodology becomes**

You are combining five methodologies into one common operating model.

| Methodology                | Application                                           |
| -------------------------- | ----------------------------------------------------- |
| Agile                      | Milestones, backlog, stories and sprints              |
| Spec-driven development    | Approved story requirements and execution plans       |
| BMAD                       | Specialized AI employees and role-based collaboration |
| Resource-driven scheduling | Time, token, cost and compute capacity                |
| Continuous improvement     | Feedback, corrections, benchmarks and HR evaluation   |

I would call this **AI-Native Agile Workforce Orchestration**.

You don't need to recreate OpenSpec, Spec Kit or BMAD separately. Their useful principles become part of your employee workflows.

The main architectural addition I am proposing is benchmark-driven resource scheduling, including permission-aware execution modes. I haven't verified whether Yojana or Kaala already implements these capabilities.

**The most important distinction is that a sprint is no longer planned around how many humans are available for two weeks. It is planned around how much verified work your AI workforce can deliver within the available time, compute, token budget and human supervision constraints.**