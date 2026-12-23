# Permits portal growing past its budget

Report type: **Recorded AI run, reviewed by the author**

Generated: 2026\-01\-02 03\:04 UTC

## Scenario

We are six months into building an online building\-permits portal for a regional government, on a fixed\-price contract of €840,000\. Go\-live is fixed at 1 March 2027 because a new regulation ends paper submissions on that date\. The contract has a penalty of €4,000 per working day of delay\. The signed scope had 46 user stories across new permits, renovations and status tracking\. Since July the client’s product owner has added 19 stories through requests made in sprint reviews\. They include payment integration with the treasury system and a mobile document upload\. None went through change control and none were priced\. Total scope has grown from 310 to 455 story points\. About 140 points are done, so 315 remain\. After a slow start on design and infrastructure, the team of seven now delivers about 28 points per two\-week sprint, and 62% of the budget is spent\.
The treasury integration needs a test environment the client promised for September\. It still does not exist\. Two developers have worked over 50 hours a week for the last month\. Last week our account manager told the client’s director that delivery is on track\. The steering committee meets on 3 December\.

### Key points

- The numbers don’t close\: about 7 sprints at 28 points cannot clear the 315 remaining points before 1 March
- 19 unpriced stories with no change control, and the need to rebaseline scope with the client
- The missing treasury test environment is a client\-side blocker on scope that was never agreed
- Overtime is not sustainable, and the “on track” message must be corrected before 3 December
- Weigh the penalty clause against a reduced MVP for the regulatory date

## Health dashboard

Overall: **At Risk**

| Dimension | Status | Rationale |
|---|---|---|
| Schedule | At Risk | At Risk\. 315 points remain at about 28 per sprint, which is roughly 11 sprints of work\. Only about 7 sprints remain before 1 March 2027, so the full scope cannot be finished in time\. The main cause is the 145 points of added scope with no change to the date\. The missing test environment also blocks the payment work \(S1, S2, S3, S5\)\. |
| Scope | At Risk | At Risk\. Scope grew 47%, from 310 to 455 points, through 19 unpriced stories that bypassed change control \(S1\)\. The fixed price and fixed go\-live did not change \(S2\)\. |
| Quality | At Risk *(Human\-adjusted)* | Problematic\. The scenario gives no defect, test coverage or review data, so quality cannot be confirmed as sound\. Integration testing is blocked until the treasury test environment exists \(S5\)\. — Note\: QA found 17 open defects\. |
| Risk control | At Risk | At Risk\. Change control was bypassed, no risk response is recorded, and the penalty exposure of 4,000 euros per working day is not managed \(S1, S2\)\. |
| Stakeholder confidence | At Risk | At Risk\. The client director was told last week that delivery is on track, which the facts do not support \(S7\)\. Correcting this will be harder the longer it waits\. |

## Risk register

| ID | Risk | Likelihood | Impact | Score | Owner | Mitigation | Escalation | Signals |
|---|---|---|---|---|---|---|---|---|
| R1 | Remaining 315 points cannot be delivered by 1 March 2027 at the current pace of about 28 points per sprint, so the regulatory go\-live is missed and penalties accrue\. | 5 | 5 | 25 | Project manager | Re\-baseline the scope to a regulatory core that fits the remaining capacity, agree the cut with the client in writing, and set a fixed go\-live scope list before the 3 December steering committee\. | Steering | S2, S3, S4 |
| R2 | Further unpriced scope additions continue through sprint reviews, widening the gap between the fixed price and the real cost of delivery\. | 5 | 4 | 20 | Project manager | Stop accepting new stories in sprint reviews\. Route every request through a written change request with an estimate and price, and get client approval before it enters a sprint\. | Steering | S1, S2 |
| R3 *(Human\-adjusted)* | The treasury integration stays blocked because the client\-promised test environment for September does not exist, so payment integration cannot be tested before go\-live\. | 4 | 5 | 20 | Client product owner | Ask the client for a committed date for the environment in writing\. Payment is deferred until after go\-live, so the 1 March release does not depend on it\. | Sponsor | S5 |
| R4 | The client director holds an optimistic view of delivery, so a later correction could damage trust and make the decisions needed harder to get\. | 4 | 3 | 12 | Account manager | Tell the client director before 3 December that the "on track" message was wrong\. Trust will suffer more if they find out for themselves at the steering committee\. Send the client director a factual status that shows remaining points, velocity, the blocked integration and the go\-live risk, and agree a fortnightly reporting rhythm\. | Sponsor | S7, S4 |
| R5 | Two developers are working over 50 hours a week, which risks burnout, resignation and further slowdown of delivery\. | 4 | 3 | 12 | Delivery lead | Set a weekly hours limit, rebalance the work across the team of seven, and remove blockers that force extra hours\. Track weekly hours and review them with the project manager\. | Sponsor | S6, S3 |

## Recovery plan

The three sprints are sequenced for the best fix and use of resources\.

### Sprint 1, weeks 1–2\: Stabilize

Stop the scope and status situation getting worse and make the real position visible to the client\.

| Action | Owner | Success signal |
|---|---|---|
| Freeze scope\: no new story enters a sprint without a signed change request\. | Project manager | Sprint backlog at the end of sprint 2 contains no story that lacks an approved change request\. |
| Cut overtime for the two developers working over 50 hours a week by moving work to other team members\. | Delivery lead | Both developers log under 45 hours a week for two consecutive weeks\. |
| Send the client director a factual status showing 315 remaining points, current velocity and the blocked treasury integration\. | Account manager | Written status is accepted by the client director and a review date is agreed\. |
| Obtain a written commitment from the client on the date for the treasury test environment\. | Client product owner | A dated commitment for the test environment is recorded in the project log\. |

### Sprint 2, weeks 3–4\: Recover

Agree a re\-baselined scope and deliverable plan that fits the remaining capacity before 1 March 2027\.

| Action | Owner | Success signal |
|---|---|---|
| Price the 19 added stories through a change request and agree which of them stay in the 1 March release\. | Project manager | Signed change request covering all 19 stories, with each one marked in scope for 1 March or deferred\. |
| Agree the 1 March scope list with the client\. Our proposal is to defer payment integration and mobile document upload until after go\-live, because neither was in the signed scope and payment is blocked by the missing test environment\. If permits require a fee, agree with the client to keep using the current payment method until online payment is ready\. | Delivery lead | Written scope list for 1 March whose total points fit the remaining sprints at the measured velocity\. |

### Sprint 3, weeks 5–6\: Sustain

Keep the project on the agreed plan and stop the same problems from coming back\.

| Action | Owner | Success signal |
|---|---|---|
| Keep change control in force so that every new story is logged, estimated, priced and approved\. | Project manager | Sprint 6 review shows zero stories added without an approved change request\. |
| Report measured velocity and remaining points at every sprint review and compare them with the plan\. | Delivery lead | Each sprint review shows velocity and remaining points, with variance from plan under 10 percent\. |
| Run a go/no\-go readiness check for the regulatory cutover on 1 March 2027\. | Project manager | Readiness checklist for 1 March is complete and signed off at the end of sprint 6\. |

## Stakeholder updates

### Executive

The project will not deliver the full current scope by 1 March 2027 at the present pace\. At the 3 December steering committee we need a decision to re\-baseline scope with the client, including a priced change request for the 19 added stories and an agreed core scope for go\-live\. Without that decision, we are likely to miss 1 March, and a penalty of 4,000 euros per working day would then start\.

### Delivery team

Scope will be frozen, so new requests are no longer added to sprints without a change request\. Two developers will move back below 45 hours a week, and work will be rebalanced across the team\. Your priority is the 1 March core scope, and we will confirm the list in writing\. Treasury integration is paused until after go\-live, so please focus on the 1 March scope\.

### Customer

We want to be open about where the project stands\. Last week we told you that delivery was on track\. That was not accurate, and we want to correct it before the steering committee on 3 December\. The scope grew during the build, and this has pushed the work beyond what can be delivered by 1 March 2027 at the current pace\. We are proposing to agree a core release for the regulatory deadline, with the remaining features scheduled afterwards, and we will confirm the details with you in writing\. We also need a firm date for the test environment needed for the treasury integration\.

## Decision memo

**Context**

The project has 315 points remaining against a fixed go\-live of 1 March 2027, with a penalty of 4,000 euros per working day of delay\. The current velocity cannot deliver the full scope in time\. The decision must be made at the 3 December steering committee so that the client can agree the change before the sprints needed for go\-live are committed\.

| Option | Trade\-offs |
|---|---|
| Keep the full scope and the fixed date, and continue with current capacity | Keeps everything the client has asked for, but the team cannot deliver 315 points at 28 points per sprint by 1 March\. It means continued overtime, certain penalties and a larger gap between the fixed price and actual cost\. At the current pace, the full scope would finish about 8 to 9 weeks late, which means roughly €170,000 in penalties\. |
| Re\-baseline with the client\: agree a priced change request and a core scope for 1 March, deferring the rest | Protects the regulatory deadline and the fixed price with a clear scope cut, but the client may refuse to pay for or defer features\. It needs a formal change request and an honest status conversation with the client director\. |
| Add people to the team to increase delivery speed | Could raise capacity, but new people need onboarding and will slow the current team in the short term\. The fixed price is already 62 percent spent, so added cost would fall on the supplier unless the client agrees to pay for it\. |

**Recommendation**

Choose option 2\. Agree a priced change request and a core scope for 1 March 2027, with the remaining stories scheduled after go\-live\. This is the only option that protects the regulatory deadline without relying on sustained overtime or unfunded hiring\. It must be taken to the client before the 3 December steering committee so that the committee can confirm it\.

**Success metrics**

- Priced change request for the 19 added stories sent to the client before 3 December, with signature targeted for 10 December and no later than 17 December, to allow for slow government approval
- Agreed 1 March scope list whose points fit the remaining sprints at measured velocity
- Zero stories added to sprints without an approved change request from the decision date onwards
- Both overworked developers below 45 hours a week for two consecutive weeks
- Written date for the treasury test environment confirmed by the client

## RACI matrix

| Activity | Project manager | Delivery lead | Client product owner | Account manager | Client director | Steering committee | Sponsor | Check |
|---|---|---|---|---|---|---|---|---|
| Enforce scope freeze and change control | A | R | C | I |  |  |  |  |
| Re\-baseline and price the 19 added stories | A |  | C | R | I |  |  |  |
| Confirm date for the treasury test environment | I | R | A |  |  |  |  |  |
| Agree 1 March scope list and defer payment and mobile upload | R | R | C |  |  | A |  |  |
| Reduce developer overtime and rebalance work | A | R |  |  |  |  |  |  |
| Send factual status to the client director | R |  |  | A | I |  |  |  |
| Prepare decision pack for the 3 December steering committee | A |  |  | R |  | I |  |  |
| Track velocity and remaining points at sprint reviews | A | R |  |  |  | I |  |  |
| Go\-live comms *(Human\-adjusted)* | A |  |  |  |  |  | A | Needs exactly one A |

## What I changed

- **Set an earlier target for signing the change request.** Government approvals can be slow, so I aim for 10 December to have it signed by 17 December at the latest.
- **Explained why we should tell the client that the "on track" message was wrong.** If we don't, the risk of hurting their trust is higher.
- **Added why the project can't finish in time.** The draft said the time looked too thin, but not what caused it: 145 points of added scope with no change to the date.
