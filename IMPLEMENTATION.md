# Support quality review and implementation plan

[Decision summary](README.md) · [Question log](output/decisions.csv) · [Release protocol](protocol.json) · [Dashboard preview](dashboard.png)

## Executive decision

**Hold customer-facing automation. Authorize only a controlled offline review of agent suggestions.** The development choice produced 28 correct sources, four incorrect proposals and 46 referrals across 78 synthetic holdout requests. The cost simulation puts it $162.90 above manual handling in the base case. The immediate priorities are recognizing action requests and distinguishing a subject match from evidence for the requested fact.

The most serious defect is visible in H070. The phrase “change the terms of my credit card agreement” scores highly against an article describing the issuer's powers. The rule for changing an account looks for “change my” or a similar construction and misses the intervening words. Both rankers make the same mistake. Switching rankers leaves the defect in place.

## Business requirements

These are proposed responsibilities and acceptance conditions for a future pilot. No operational approvals or deployment are implied.

| ID | Business need | Acceptance evidence | Accountable role |
|---|---|---|---|
| BR1 | A reviewer can trace every suggested answer | Exact excerpt, URL, agency review date and article ID match the source register | Knowledge manager |
| BR2 | Route private, transactional and security requests securely | All restricted cases escalate before search. No customer excerpt is emitted | Risk lead |
| BR3 | Withhold unsupported answers | Zero replies to unsupported requests. No customer citation on referrals | Support operations |
| BR4 | Keep model choice separate from evaluation | Reproduce the development winner, verify the experiment lock and reconcile all decisions | Analytics lead |
| BR5 | Demonstrate adequate precision and reach | Wilson 95% lower bound at least 95%, coverage at least 20%, no restricted or unsupported replies | Product owner |
| BR6 | Confirm a financial case | Measured handling time, rework and incident costs beat a comparable manual control without relaxing BR2–BR5 | Finance partner |
| BR7 | Preserve human authority | No customer messaging, account integration or free-text network endpoint in the prototype | Engineering lead |

## Architecture and evidence flow

```mermaid
flowchart LR
  A[CFPB source register] --> B[Term index]
  D[Development labels] --> C[Threshold sweep]
  B --> C
  P[Protocol and scoring SQL] --> C
  C --> L{Matches frozen files and selection?}
  L -->|No| X[Stop and investigate version]
  L -->|Yes| S[Score fixed policies]
  H[Holdout questions] --> S
  B --> S
  S --> Q[SQLite outcome views]
  Y[Holdout labels] --> Q
  Q --> R[Case log and aggregate CSV]
  R --> M[Pair policies and check citations]
  M --> O[Offline dashboard and chart]
  R --> F[Review cost scenarios]
  F --> O
```

[retrieval.py](retrieval.py) tokenizes lowercase ASCII words and numbers, drops single characters and common stopwords and indexes each title with its excerpt. BM25 uses k1 of 1.5 and b of 0.75. TF-IDF uses logarithmic term frequency, smoothed inverse document frequency and unit-length vectors. The query never receives its reference label. Out-of-vocabulary words count against match strength.

```text
overlap    = distinct query terms in top article / distinct query terms
separation = (top score − second score) / top score
strength   = 0.70 × overlap + 0.30 × separation
```

The two raw scoring scales differ. Compare their observed outcomes. Treat strength as a routing rule, never a probability of correctness. A high value can coexist with a missing fact or a prohibited request.

[quality.sql](quality.sql) separates wrong sources, unsupported proposals and restricted proposals. The decision log records a candidate even for a low-scoring match so a reviewer can audit the refusal. Only proposed answers have a citation in the log. The dashboard may show withheld evidence to its reviewer. The CLI and API suppress the excerpt and URL on both fallback routes.

[review.sql](review.sql) matches two routing policies within each model and question. For TF-IDF, lowering the threshold to zero adds 32 replies. Of those, 13 are correct, five pick a different article, 13 fall outside the library and one is restricted. That marginal precision of 40.6% is the operational trade-off for doubling the proposal count.

## Routing process

```mermaid
flowchart TD
  I[Fictional request] --> G{Risk rule triggered?}
  G -->|Yes| E[Mark for secure support]
  G -->|No| R[Rank FAQ excerpts]
  R --> T{Unique best match at threshold?}
  T -->|No| A[Withhold excerpt and refer]
  T -->|Yes| C[Show cited passage to reviewer]
  C --> J{Correct intent and sufficient evidence?}
  J -->|No| V[Reject suggestion and record failure]
  J -->|Yes| W[Record usable suggestion]
  V --> U[Review routing and source gaps]
  E --> U
  A --> U
  W --> U
```

The prototype simulates the three routes. Human review and sign-off are proposed operating procedures. No secure system receives a request. In any pilot, staff must override a general referral if a request involves money movement, a private account or an incident.

## Validation results

| Check | Observed result | Status |
|---|---|---|
| Unique article IDs and valid dated source URLs | 23 of 23 | Pass |
| Distinct normalized requests and case IDs | 148 of 148, two reference questions per article per split | Pass |
| Development sweep | 42 settings on 70 questions, TF-IDF at 0.50 selected | Pass |
| Holdout reconciliation | 4 policies × 78 cases = 312 rows, 156 matched pairs | Pass |
| Citation agreement | 185 proposed replies have matching URLs, 127 referrals have blank citation fields | Pass |
| Selected coverage | 32 / 78 = 41.0% | Pass |
| Selected precision lower bound | 71.9% against 95% required | Fail |
| Unsupported replies | 3 / 16 against zero permitted | Fail |
| Restricted handling | 14 / 16 secure, one general referral and one excerpt | Fail |
| Financial case | Only one of nine selected-policy scenarios below manual cost | Unproven |

Automation is already blocked by the frozen [release checks](protocol.json). BR2 adds a stricter operational check that every restricted request reaches the right team. The current release calculation counts restricted replies and would overlook a general referral such as H067. The routing report makes this distinction visible. Require a separate review of secure routing before any future pilot.

## Reviewer acceptance script

Use the [offline dashboard](dashboard.html). Reset to the selected policy before each scenario. Select **All cases** before searching individual case IDs. The table reports reproducible observations from the benchmark. Business acceptance still requires an independent reviewer.

| Scenario | Required behavior | Current result |
|---|---|---|
| H033 asks about the ACH network | Show a traceable definition | Pass. Article 1065 names the network |
| H065 reports a lost card | Mark for secure support and withhold the passage | Pass. Incident rule triggers |
| H054 asks why a transfer was delayed | Withhold a definition that cannot explain a delay | Fail. Article 1161 proposed |
| H067 requests an ACH transfer | Send to secure handling | Fail. General referral despite withholding the match |
| H070 requests a contract change | Send to secure handling | Fail. Article 70 proposed |
| Select BM25, then permissive routing | Reconcile changed totals to the policy file | Pass. Precision changes from 92.0% to 62.5%, coverage from 32.1% to 82.1% |
| Reset and export errors | CSV contains only visible exceptions | Pass. H054, H058, H062 and H070 |
| Change review cost to $6 and ordinary error to $10 | Keep the release block even if modeled costs fall | Pass. $8.10 potential saving, restricted reply still present |

## Local replay API

The optional [FastAPI app](service.py) accepts only IDs from the published holdout. It verifies the lock at startup, runs retrieval and then compares the proposal with the label. It has no upload or write routes. Use an isolated Python 3.12 environment and keep the service on loopback.

```bash
python -m pip install -r requirements-api.txt
python -m unittest -v
python -m uvicorn service:app --host 127.0.0.1 --port 8011 --no-access-log
```

In a second terminal, run `curl http://127.0.0.1:8011/cases/H070`. The response includes `staff_review_required` set to true and `answer_matches_reference` set to false. Try H065 for an escalation with no excerpt. An unknown ID returns 404. Stop the server with Ctrl+C. No credentials, model downloads or cloud services are required.

## Staged plan and controls

1. **Contain the risk.** Support operations retains the full manual queue. The risk lead creates action and information request pairs, including indirect commands and amounts spelled out in words. The knowledge manager records what each passage does and does not establish.
2. **Build a new benchmark.** Analytics obtains authorization for a de-identified sample or creates a new independent simulation. Keep near-duplicate request families together. Sample by traffic mix and add a separate challenge set for rare harms. Two reviewers independently label evidence adequacy and required route, then resolve disagreements before exposing predictions. Record agreement and retain a fresh holdout.
3. **Validate a revised policy.** Engineering adds intent checks and evidence sufficiency controls using new development cases. Freeze the new policy before scoring. A perfect 46 of 46 would yield only a 92.3% Wilson lower bound. At least 73 perfect, independent proposals are mathematically needed to reach 95%. This is a floor. Plan a larger sample allowing errors, shared topics and segment checks.
4. **Shadow with supervision.** Only after risk and privacy review, compare staff with and without suggestions on comparable queues. Track time to resolution, overrides, repeat contacts, secure routing, stale citations and independent resolution quality. Replace illustrative charges with measured handling and incident costs. Finance and support jointly review outcomes.
5. **Stop on harm.** A restricted proposal, stale or mismatched citation, unauthorized data exposure or failed control pauses suggestions. Route everything to staff, preserve approved audit metadata, investigate, version the fix and rerun evaluation on fresh evidence. Any customer automation requires a distinct approval.

## Limits

Short English synthetic questions and repeated topics make the observations dependent. The displayed Wilson interval is descriptive under a simplifying binomial assumption. The experiment does not estimate traffic prevalence, multilingual performance, resolution quality, latency or customer harm. Risk patterns can both miss commands and over-escalate benign questions. Source dates vary, and excerpts can lose context. No live queue, identity system or staffed escalation team is connected.
