# ChainState

**An AI-powered security and deployment middleware between users and cloud providers (AWS first).**

Users submit an application. ChainState scans it, fixes or reports vulnerabilities, deploys it to AWS with AI-designed infrastructure, protects it with an ML-based WAF, and keeps monitoring it afterwards.

---

## 1. Problem Statement

Developers deploy apps to the cloud with hidden vulnerabilities, weak infrastructure and no runtime protection. Security tools and cloud setup are separate, complex and manual. ChainState combines them into one automated pipeline.

## 2. Workflow

```
Connect GitHub (or ZIP) -> Ownership check -> Vulnerability Scan -> Report

STEP 1: FIX (always the client's choice)
  -> "Close backdoors and fix issues?"
       -> Yes: remove backdoors, patch CVE-affected dependencies, fix payload-exploitable bugs
               (with backup + approval) -> re-scan to verify -> updated report
       -> No:  report only, issues stay open and tracked

STEP 2: DEPLOY (client answers Yes or No per project; the feature is always built)
  -> "Deploy to AWS with ChainState?"
       -> Yes -> "Describe infrastructure?"
             -> Yes: user describes in plain language -> AI creates + connects resources -> Connection Report
             -> No:  AI analyzes app -> AI designs infrastructure -> Connection Report
             -> Also: export as Terraform
       -> No (already deployed elsewhere / on AWS, or not ready): skip deployment.
              ChainState only scans and reports. No infrastructure is created or changed.

STEP 3: MONITOR (client answers Yes or No; the feature is always built)
  -> "Monitor this application through ChainState?"
       -> Yes: daily scans + push-triggered scans + log/traffic watching
               -> new bugs/backdoors detected -> fix (per client's chosen mode) -> verify
               -> results feed the models, which retrain over time
               -> WAF protection in front of the app
       -> No:  one-time scan only. The user can enable monitoring later from the dashboard.
```

A client is not forced to deploy through ChainState. Users who already run their app in the cloud connect their repo and read-only AWS access, get scanned, fix issues, and enroll in monitoring. ChainState supports every one of these paths.

### Second entry path: existing projects

Users who already have a running project can bring it into ChainState without redeploying.

```
Connect existing project (repo link / ZIP upload / read-only AWS access)
  -> Ownership check -> Scan (same scanner) -> Report
  -> Enroll in Monitoring (continuous scans + traffic/log watching)
  -> Backdoor/bug found -> Alert client -> "Close it?"
        -> Yes: ChainState applies the fix (with approval + rollback) -> Re-scan to verify
        -> No:  Issue stays open and is tracked in the dashboard
  -> Put WAF in front of the existing app
```

### Primary onboarding: GitHub integration (no re-uploading)

Instead of uploading a ZIP every time, the user connects their GitHub account once. ChainState pulls the code directly and reacts automatically to every change.

```
User clicks "Connect GitHub" -> installs the ChainState GitHub App
  -> selects repositories (all or specific ones) -> ownership verified via GitHub
  -> ChainState clones the repo and runs the first full scan -> Report
  -> Webhook registered for push / pull_request events

Later, user commits and pushes new code
  -> GitHub sends a webhook to ChainState (signature verified)
  -> ChainState fetches only the changed files (commit diff)
  -> Incremental scan (changed files + affected dependencies)
  -> Result posted to dashboard AND back on GitHub (commit status / PR comment)
  -> Issue found?
       -> Alert client -> "Close it?"
            -> Yes: ChainState opens a fix Pull Request (or patches after approval) -> re-scan to verify
            -> No: stays open and tracked
  -> Clean? -> auto-redeploy to AWS if the client enabled deploy-on-push
```

ZIP upload is also built, for users who do not use GitHub.

## Scope: everything is built

Every feature in this document is part of the project and will be built in full. Nothing is treated as optional or left for later. Where this README shows a "Yes / No" question, that is a **choice the client makes at runtime** (for example whether to deploy through ChainState), and ChainState must fully support both answers.

## 3. Modules

| # | Module | Purpose |
|---|--------|---------|
| 1 | Portal & API Gateway | Login, upload, ownership check, dashboard, report viewer |
| 2 | Vulnerability Scanner | Static + dynamic scan using PayloadsAllTheThings, CVE/NVD, OWASP Top 10 |
| 3 | WAF Engine | Real-time request inspection (SQLi, XSS, RCE, path traversal) |
| 4 | AutoML Engine | Trains many models, scores them, selects the best, retrains over time |
| 5 | Deployment Assistant | Plain-language or AI-designed AWS infrastructure via boto3, with report |
| 6 | Monitoring & Auto-Remediation | Continuous scans, log/traffic analysis, auto-close or alert |
| 7 | Core Services | Database, audit logs, secrets, IAM least privilege, approvals, rollback |

### Module details

**1. Portal & API Gateway**
Upload ZIP or GitHub URL, or connect an **existing project** (already running locally, on AWS or elsewhere). User must confirm they own or are authorized to scan the app. Dashboard shows scans, deployments, monitored projects, open/closed issues, WAF stats and downloadable reports.

Existing-project onboarding options:
- Code access (preferred): **Connect GitHub** by installing the ChainState GitHub App with read access to chosen repos. No manual re-upload is ever needed. ZIP upload is also supported.
- Repository settings per project: branches to watch, scan on push / pull request, block-or-warn on failed scan, deploy-on-push on or off.
- Runtime access: read-only cross-account IAM role (STS AssumeRole) so ChainState can read logs, security groups and configuration without changing anything.
- Each project gets a status: Scanned, Monitored, Protected (WAF on).

**2. Vulnerability Scanner**
- Static: code patterns, hard-coded secrets, dependency matching against CVE/NVD.
- Dynamic: runs the app in an isolated sandbox and fires PayloadsAllTheThings payloads at it.
- ML: classifies findings and reduces false positives, trained on CVE and repository data.
- Output: report with severity, file/line, explanation, fix suggestion. Safe fixes (dependency upgrades, config hardening) can be applied automatically.
- Modes: **full scan** (first connection or on demand) and **incremental scan** (on every push, only changed files plus affected dependencies, so results come back quickly).
- Results are written back to GitHub as a commit status or pull request comment, so developers see issues where they work.

**Code-level weakness detection (whole project)**

Besides known CVEs and payload-based tests, the scanner reads the code and flags weak or missing security controls, such as:
- Missing or weak **input validation or sanitization** (user input reaching a database query, shell command, file path, template or `eval`)
- Missing output encoding (XSS), missing CSRF protection, missing authentication or authorization checks on routes
- Unsafe functions (`eval`, `exec`, `os.system`, unsafe deserialization), hard-coded secrets, weak crypto, disabled TLS verification
- Unrestricted file upload, open redirects, verbose error messages, insecure CORS or cookie settings
- Hidden or suspicious code that looks like a backdoor (hard-coded credentials, secret admin routes, web shells, unexpected outbound calls)

**Every finding is explained in the final report**, with the exact location and the reason it matters:

| # | File : Line | Issue | Why it is dangerous | Severity | Suggested fix |
|---|-------------|-------|---------------------|----------|---------------|
| 1 | `app/routes/run.py : 42` | No validation on `cmd` before `os.system(cmd)` | Attacker input is executed by the server, leading to **remote code execution** | Critical | Remove shell call or allow-list commands, validate input |
| 2 | `api/users.py : 88` | User ID concatenated into SQL query | **SQL injection** can leak or modify the database | High | Use parameterized queries |
| 3 | `views/profile.js : 17` | Input rendered without escaping | **Cross-site scripting** can steal sessions | Medium | Escape output, add a content security policy |
| 4 | `package.json : 12` | `lodash 4.17.15` | Known CVE (prototype pollution) | High | Upgrade to a patched version |

Each row also links to the payload or CVE that supports it when one applies, and carries a confidence score from the ML model so the client can tell likely issues from possible false positives.

**Report first, fix only on approval.** The scanner never changes code during scanning. The report ends with: "Close these backdoors and fix these issues?" Fixes are applied only if the client clicks Yes, and the client can approve all findings or select individual ones. Each fix shows a before/after code diff, is backed up, and is re-scanned to confirm the issue is closed.

**3. WAF Engine**
- Reverse proxy or AWS WAF integration inspecting each request.
- Supervised models detect known attacks. Unsupervised models (Isolation Forest, Autoencoder) flag zero-day anomalies.
- Decision: allow, block or log, with a confidence score.

**4. AutoML Engine** (shared by Modules 2, 3, 5)
- Trains a candidate pool, cross-validates, scores, ranks and stores the winner in a model registry.
- Generates the **Model Justification Report** (Section 4).
- Retrains when new data or feedback arrives.

**5. Deployment Assistant** *(built in full; the client decides per project whether to use it)*
- Only runs if the user answers Yes to "Deploy to AWS with ChainState?". Users who already deployed to the cloud skip this and still get scanning, fixing and monitoring.

**Replacing the manual cloud setup**

In the real world a client finishes the project, logs into their cloud console and builds the servers, database and network by hand. ChainState does this step for them: the client connects their AWS account, and the AI builds and connects the infrastructure.

Connecting the AWS account (client's choice):
1. **IAM Role (recommended):** ChainState gives the client a CloudFormation template or link that creates a role in their account. ChainState assumes it through AWS STS with an External ID, gets short-lived credentials, and never stores a permanent key. The client can delete the role at any time to cut access.
2. **Access keys:** the client pastes an IAM user's access key and secret. ChainState encrypts them (AWS KMS / Secrets Manager), uses them only for the approved task, and shows a reminder to rotate or delete the key afterwards. Root keys are rejected.

Permission levels:
- *Read-only*: scanning and monitoring existing infrastructure.
- *Deploy*: limited to creating the approved resource types (EC2, RDS, ALB, Auto Scaling, VPC, security groups, S3, IAM roles for the app), in the chosen region, and tagged `managed-by=chainstate` so ChainState only touches what it created.

How the AI builds infrastructure:
1. Client describes the needs in plain language, or ChainState analyzes the app and proposes a design.
2. ChainState shows the **plan** (resources, connections, estimated monthly cost) and waits for approval.
3. After approval it creates the resources in the client's account (through boto3, or Terraform if the client wants IaC) and connects them: VPC and subnets, security groups, EC2 or containers, database, load balancer, auto scaling, monitoring, with the WAF in front.
4. It verifies health checks, rolls back on failure, and gives the client a **connection report** (what was created, how each piece is connected, costs, and how to remove it).

**Self-learning across projects**
- Each completed deployment is stored as a training record: app type, language and framework, traffic size, chosen architecture, cost, failures, and whether the client later changed it.
- The AutoML engine trains the recommender on these records, compares several models (Decision Tree, Random Forest, XGBoost, kNN) and publishes a model comparison report, so the next client's project gets a better design suggestion and cost estimate.
- Only anonymized, non-sensitive metadata is used for learning (no source code, credentials, account IDs or business data). Clients opt in to contributing their data, and can opt out.
- Described mode: user says "2 EC2 instances, PostgreSQL, load balancer, auto scaling". AI provisions, wires and reports.
- Undescribed mode: AI detects language, framework, dependencies and expected load, then designs the setup.
- Recommendation model learns from past deployments.
- Terraform export.
- Human approval before creating or destroying resources. Rollback on failure.

**6. Monitoring & Auto-Remediation**
Works for projects deployed through ChainState **and** existing projects the user uploads or connects.

- Watches CloudWatch logs and traffic.
- **Event-driven scanning:** a GitHub webhook fires on every push or pull request, and ChainState scans the new commit automatically. A scheduled scan (for example nightly) also runs, to catch newly published CVEs against unchanged code.
- Fixes for GitHub projects are delivered as a **pull request** the user can review and merge, which keeps the user in control and leaves a clear history.

**Commit-triggered alerts for monitored projects (users and roles)**

Each monitored project has a team with roles. When anyone commits or pushes, ChainState scans immediately and tells the right people.

| Role | Gets notified | Can approve fixes |
|------|---------------|-------------------|
| Owner / Admin | All findings, all projects they own | Yes (all) |
| Security engineer | Critical and high findings, backdoors | Yes |
| Developer | Findings in their own commits and branches | Yes, for their own code (if allowed by the owner) |
| Viewer / Auditor | Reports only | No |

Flow:
1. A commit is pushed to a monitored repository, and the webhook reaches ChainState.
2. The scan starts immediately on the changed files (incremental scan) and is linked to the commit, author and branch.
3. If nothing is found, a green status is posted on the commit and the dashboard.
4. If a **backdoor, missing input validation, bug or vulnerable dependency** is found, ChainState creates a report containing the file and line, the reason it is dangerous, severity, ML confidence, and a suggested fix.
5. The report is sent as a **notification** to the users and roles responsible for that project, based on severity and who made the commit. Channels: in-app (Supabase Realtime), email, Slack or Teams, and a GitHub commit status or PR comment.
6. The notification asks: **"Fix these issues? Yes / No"**, and the client can also pick individual findings.
   - **Yes:** ChainState prepares the fix (before/after diff, backup) and applies it as a pull request or approved patch, then re-scans to verify and notifies the team that it is closed.
   - **No:** the issue stays open, is tracked on the dashboard, and the decision is recorded in the audit log with who chose it and when.
7. **No response:** reminders are sent, and critical findings (for example a confirmed backdoor) are escalated to the Owner or Security engineer. Nothing is changed without a Yes, unless the project is set to auto-fix low-risk issues.

Each user can set their own notification preferences (channels, minimum severity, quiet hours), and every alert, decision and fix is stored in the audit log.

**Cloud infrastructure scanning and monitoring (after deployment)**

Backdoors and weaknesses can live in the cloud setup itself, not just in the code. If the client says Yes to monitoring, ChainState also scans and watches the AWS account for the project, whether ChainState built it or the client built it earlier.

What is checked, by resource:

| Resource | Examples of what is looked for |
|----------|-------------------------------|
| **VPC and networking** | Security groups open to the whole internet (0.0.0.0/0) on SSH, RDP or database ports, unexpected route table or peering changes, public subnets that should be private, disabled VPC Flow Logs |
| **EC2** | Unknown or extra key pairs, instances with public IPs that should not have them, suspicious user-data scripts, unexpected instances or open ports, outdated or unpatched AMIs, IMDSv1 enabled |
| **Auto Scaling and launch templates** | Launch templates or scripts modified to install hidden software, unknown AMIs, new instances that do not match the approved template |
| **IAM** | New users, roles or access keys nobody approved, wildcard permissions, unused old keys, roles that trust unknown external accounts (a common persistence backdoor), missing MFA |
| **S3** | Public buckets, disabled encryption, unexpected bucket policy changes |
| **RDS / databases** | Public access, no encryption, weak or default settings, open security groups |
| **Load balancer / WAF** | Listeners without HTTPS, WAF rules removed or set to count-only, unexpected targets |
| **Logging** | CloudTrail or logs switched off (attackers often do this first), missing alarms |

How it works:
1. **Read-only access:** ChainState uses the read-only IAM role to read configuration and logs. It never changes anything while scanning.
2. **Baseline:** right after deployment, the approved configuration is saved as the baseline. Anything that later differs from it is flagged as **drift**.
3. **Event-driven plus daily:** AWS events (through CloudTrail and EventBridge) trigger an immediate check when something risky changes, for example a security group opened or a new access key created. A full scan also runs daily.
4. **AWS signals used:** CloudTrail (who changed what), VPC Flow Logs (unusual traffic), AWS Config (configuration history), and GuardDuty, Security Hub and Inspector as extra evidence.
5. **ML on cloud activity:** an unsupervised anomaly model (for example Isolation Forest) learns the normal pattern of API calls and network traffic for the project and flags unusual behaviour such as logins from new locations, large data transfers or calls at odd hours. Confirmed findings later become labels for supervised retraining.
6. **Host checks:** with the client's consent, checks inside EC2 (unknown users, cron jobs, listening ports, changed system files) can run through AWS Systems Manager.

Reports and fixes follow the same rules as code findings:
- Each finding lists the resource (for example `sg-0abc123`), what is wrong, **why it is dangerous** (for example "port 22 open to the internet allows brute-force access to the server"), who or what changed it (from CloudTrail), severity and a suggested fix.
- The responsible roles are notified and asked **"Fix this? Yes / No"**. Only on Yes does ChainState change the cloud resource, using a limited write role, with a saved copy of the previous setting for rollback.
- Fixes are limited to resources tagged `managed-by=chainstate` unless the client explicitly approves others. Risky fixes (removing a role, stopping an instance) always need an explicit approval, and a suspected active compromise is escalated first.
- Every scan, finding, decision and cloud change goes into the audit log with its blockchain proof.

**Future enhancements and infrastructure changes (keeping monitoring and models up to date)**

Projects grow: a client may later add a cache, a second database, more servers or a new region. ChainState treats this as a normal, managed change, and updates monitoring and learning automatically.

Change flow when the client edits the infrastructure through ChainState:
1. The client describes the change in plain language ("add Redis and double the servers") or edits the connected Terraform.
2. The AI creates a **change plan**: what will be added, changed or removed, the cost difference, the security impact (new ports, new IAM permissions) and the rollback steps.
3. The client approves (Yes / No). Only on Yes does the AI apply it, with a saved copy of the previous state for rollback.
4. After applying, ChainState automatically:
   - **Updates the baseline** to a new version, so the new setup is the approved normal and is not flagged as drift
   - **Updates monitoring**: the new resources are added to the scan list and alarms, with the same security checks as the existing ones
   - **Scans the new resources** immediately for misconfigurations
   - **Updates the connection report** and architecture diagram
   - **Logs everything** in the blockchain-backed audit trail
5. The change is stored as a training record (see below).

Change flow when someone edits the cloud directly (AWS console or CLI), outside ChainState:
1. CloudTrail and AWS Config events show the change, who made it and when.
2. ChainState compares it with the baseline and notifies the responsible roles: **"Was this change made by you?"**
   - **Yes, accept it:** the baseline is updated and monitoring adapts (recorded as an approved change)
   - **No / unknown:** treated as possible tampering or a backdoor, ChainState offers to revert it (on approval) and escalates if it looks serious
   - **Not sure:** it stays open and is investigated
3. The decision and the person who made it go in the audit log.

Training from changes (the loop that improves the models):
- **Infrastructure recommender:** every approved change (what was added, why, resulting cost and performance, failures, rollbacks) becomes new training data, so future suggestions for scaling and enhancement improve. Compared and selected by the AutoML engine as before.
- **Drift classifier (supervised):** answers "normal change or suspicious change?". The client's answers to "Was this change made by you?" become its labels, with features such as who made it, time, resource type, permissions touched, and whether it matches past approved changes.
- **Cloud anomaly detector (unsupervised):** retrained on the new normal after each approved change, so a legitimate enhancement does not cause false alarms.
- Retraining is triggered automatically after enough new data or after any major change, and the new model is released only if it scores better than the current one in the model comparison report.
- Only anonymized metadata is used for learning across clients (opt-in), never credentials, account IDs, code or business data.

Baselines are versioned (v1, v2, v3...) so the client can see how the infrastructure evolved and roll back to any approved version.
- Detects new bugs, vulnerable dependencies, exposed secrets, suspicious files and backdoor patterns (for example web shells, hidden admin routes, unexpected outbound connections, unauthorized open ports).
- **Closing issues is the client's choice.** Each finding gets a "Close it" option. If chosen, ChainState applies the fix (patch dependency, remove malicious code, tighten security group, rotate exposed key), re-scans to confirm, and logs the action.
- Can be set per project to: *alert only*, *ask before fixing*, or *auto-fix low-risk issues*.
- Starts only after the user says Yes to "Monitor this application through ChainState?". Users can turn it on or off at any time.
- **Daily monitoring:** a scheduled scan every day plus push-triggered scans, so new CVEs and new code are both covered.
- **Learning loop:** confirmed findings, false positives marked by users, and fix outcomes are stored as labeled data. The AutoML engine uses them to retrain the scanner and WAF models and regenerate the model comparison report, so accuracy improves with each project.
- Every fix is backed up and reversible (rollback).
- Suspected active compromise (a confirmed backdoor already being used) triggers a high-priority alert with recommended steps such as isolating the instance and rotating credentials.

**7. Core Services**
Supabase (PostgreSQL + Auth + Row Level Security), audit logs, AWS Secrets Manager with KMS for AWS credentials (never plain Supabase tables), least-privilege IAM roles (cross-account via STS AssumeRole), approvals, rollback.

**Audit trail with blockchain-backed logs**

Every important action in ChainState is recorded in an audit log that nobody, including admins and ChainState staff, can quietly edit or delete.

What is logged (who, what, when, where):
- Logins, role changes, GitHub and AWS connections (not the secrets themselves)
- Scans: who or what triggered them (commit, author, schedule), and the findings
- Notifications sent, and who answered **Yes or No** to "Fix these issues?"
- Fixes: who approved, who applied (user or ChainState), before/after diff hash, backup ID, and the verification re-scan result
- Infrastructure actions: plan approved, resources created or removed, rollbacks
- Model events: which model was selected, retraining runs, model versions

Each record holds: timestamp, user and role, action, project, finding ID, commit ID, IP address, result, and a hash of the details.

How the blockchain part works:
1. Each log record is hashed (SHA-256) and linked to the previous record's hash, which forms a hash chain, so changing any old record breaks every hash after it.
2. Records are grouped into batches, and a **Merkle root** (one hash representing the whole batch) is written to a blockchain at regular intervals or for critical events.
3. Only hashes go on the chain. Source code, reports, personal data and credentials stay in Supabase and are never written to the blockchain.
4. A **Verify integrity** button recomputes the hashes and compares them with the blockchain. If anything was altered, ChainState shows exactly which records do not match.

Blockchain implementation (decided):
- Hash chain in the database for every record, so tampering is detectable immediately.
- Merkle roots anchored on an Ethereum-compatible testnet (Sepolia or Polygon Amoy) through a smart contract, giving public proof that anyone can verify.
- Be ready to explain the choice in your review: a public testnet gives independent, free verification without running a private network. Hyperledger Fabric is listed under future scope for enterprise-private deployments.

Audit features in the dashboard:
- Searchable timeline: "who fixed this vulnerability?", "who said No to this fix?", "who changed this project's role settings?"
- Per-finding history from detection to closure, with the person, time and commit
- Exportable audit reports (PDF/CSV) for clients and compliance reviews, each with its blockchain proof
- Read-only **Auditor** role, and audit logs that are append-only (no update or delete permission for any role)

---

## 4. Model Selection and Justification (shown to the client)

For every ML task, ChainState trains multiple algorithms, compares them on the same data, picks the best and **shows the client why**.

### Choosing the learning type from the input data

ChainState does **not** use only supervised learning. The AutoML engine first looks at the input data for each task and decides which learning types are valid, then compares models inside those types (and across them, where they solve the same problem).

| Input data available | Learning type used | Example in ChainState |
|----------------------|--------------------|-----------------------|
| Labeled data (each sample marked attack/normal, vulnerable/safe) | **Supervised** | WAF attack classifier, scanner finding classifier, infrastructure recommender |
| Unlabeled data, or labels are rare or unknown | **Unsupervised** (anomaly detection, clustering) | Zero-day traffic detection, unusual behaviour after deployment, grouping similar findings |
| Small labeled set plus a large unlabeled set | **Semi-supervised** (self-training, label propagation) | Scanner on new frameworks where few labeled examples exist |
| Feedback from outcomes over time (fix worked or failed, client accepted or changed a design) | **Feedback-driven retraining** (periodic supervised retraining, plus reinforcement or bandit methods) | Monitoring fixes, improving infrastructure suggestions |

Rules the engine follows:
1. Check whether labels exist and how many, how balanced they are, and whether the data is tabular, text or time-series.
2. If labels are plentiful, train supervised models. If not, train unsupervised models. If both exist, train both and combine them (for example supervised for known attacks plus unsupervised for unknown ones).
3. Evaluate every candidate with the metrics that fit its type: precision, recall, F1, ROC-AUC and FPR when labels exist; for unsupervised models, evaluate on a small labeled validation set where possible, plus stability and alert-rate checks.
4. Pick the best model per task by score and record the reason in the client report. A supervised model is never chosen by default, only if its scores win.

### Candidate pool

| Task | Type | Candidates |
|------|------|-----------|
| WAF known attacks | Supervised | Logistic Regression, Naive Bayes, SVM, Random Forest, XGBoost, LightGBM, MLP |
| WAF zero-day | Unsupervised | Isolation Forest, One-Class SVM, Autoencoder, Local Outlier Factor |
| Scanner classification | Supervised | Random Forest, XGBoost, LightGBM, text-based models (TF-IDF + linear, CodeBERT) |
| Infra recommendation | Supervised | Decision Tree, Random Forest, XGBoost, kNN |

### Metrics

Accuracy, Precision, Recall, F1, ROC-AUC, False Positive Rate, inference latency (ms), training time.

For security, **recall** (missed attacks) and **false positive rate** (blocked real users) matter more than raw accuracy.

### Selection rule

1. Discard models below the minimum recall and above the maximum false positive rate.
2. Rank the rest by weighted score:
   `Score = 0.35*Recall + 0.25*F1 + 0.15*Precision + 0.15*(1 - FPR) + 0.10*(latency score)`
3. Winner is deployed. Runner-ups are kept as fallbacks.

### Example client report (illustrative placeholder values; replace with your real results)

**WAF: supervised comparison**

| Model | Accuracy | Precision | Recall | F1 | FPR | Latency | Final Score | Verdict |
|-------|---------|-----------|--------|----|-----|---------|-------------|---------|
| Logistic Regression | 0.91 | 0.90 | 0.88 | 0.89 | 0.07 | 1 ms | 0.88 | Rejected: misses too many attacks |
| Naive Bayes | 0.88 | 0.86 | 0.85 | 0.85 | 0.10 | 1 ms | 0.84 | Rejected: highest false positives |
| SVM | 0.95 | 0.94 | 0.93 | 0.93 | 0.04 | 12 ms | 0.92 | Rejected: slow for live traffic |
| Random Forest | 0.97 | 0.96 | 0.96 | 0.96 | 0.03 | 8 ms | 0.95 | Runner-up |
| **XGBoost** | **0.98** | **0.97** | **0.97** | **0.97** | **0.02** | **5 ms** | **0.97** | **Selected** |

**Why the client should trust this:** the selected model catches the most attacks, blocks the fewest legitimate users and stays fast enough for live traffic. Each rejected model has a stated, score-backed reason.

**WAF: unsupervised comparison (zero-day detection)**

| Model | Precision | Recall | F1 | Verdict |
|-------|-----------|--------|----|---------|
| One-Class SVM | 0.70 | 0.72 | 0.71 | Rejected: slow, unstable on large data |
| Local Outlier Factor | 0.74 | 0.70 | 0.72 | Rejected: poor for streaming |
| Autoencoder | 0.81 | 0.84 | 0.82 | Runner-up |
| **Isolation Forest** | 0.80 | 0.86 | 0.83 | **Selected** (best recall, fast, lightweight) |

The report is generated automatically (PDF/HTML) with bar charts, confusion matrices, ROC curves and a plain-language explanation, for each module (WAF, scanner, deployment recommender).

---

## 5. Tech Stack (suggested)

- **Backend:** Python, FastAPI (scanner, WAF, AutoML and AWS builder run here, not in Supabase Edge Functions, because scans and training are long jobs)
- **Frontend:** React (dashboard, reports, approval screens, live scan progress via Supabase Realtime)
- **ML:** scikit-learn, XGBoost, LightGBM, PyTorch/TensorFlow (Autoencoder), MLflow (model registry), Optuna (tuning)
- **Scanning:** Semgrep, Bandit, pip-audit/npm audit, OWASP ZAP, PayloadsAllTheThings, NVD API
- **Sandbox:** Docker (isolated network, resource limits)
- **AWS:** boto3, Terraform, CloudWatch, AWS WAF, Secrets Manager, IAM
- **GitHub integration:** GitHub App, webhooks (push / pull_request events), GitHub REST API (clone, commit diff, commit status, PR comments, open fix PRs)
- **Database and auth:** Supabase (hosted PostgreSQL, Auth with email and GitHub login, Storage for scan reports and uploaded ZIPs, Realtime for live progress, **Row Level Security enabled on every table** so each client sees only their own data)
- **Model storage:** MLflow or S3 for model files and registry (Supabase Storage only for small files)
- **Queue:** Celery + Redis

## 6. Datasets

- CSIC 2010 HTTP dataset, CICIDS, and payload collections from PayloadsAllTheThings (for WAF)
- NVD/CVE feeds, OSV, GitHub Advisory Database (for scanner)
- Synthetic or collected deployment configs (for infra recommender)

Always combine malicious samples with a large set of normal traffic to avoid biased models.

## 7. Safety and Ethics

- Scan only apps the user owns or is authorized to test (ownership confirmation required).
- Dynamic testing only inside an isolated sandbox, never against third-party live systems.
- Human approval before creating, changing or destroying AWS resources and before applying auto-fixes.
- Existing projects are connected with read-only access by default. Write access (to apply fixes) is granted separately and can be revoked at any time.
- Back up code or configuration before every fix, so any change can be rolled back.
- GitHub App with minimum permissions (read code and metadata; write access to open pull requests only if the user allows it).
- Verify the signature of every incoming webhook, reject unsigned or replayed requests, and never log access tokens.
- Cloned repositories are processed in the sandbox and deleted after scanning. Scanned code is never executed outside the sandbox.
- Least-privilege IAM, encrypted secrets, full audit logging, rollback on failure.

## 8. Roadmap (6 months, all modules built)

| Month | Goal |
|-------|------|
| 1 | Supabase schema and Row Level Security, Portal and API, GitHub App and webhooks, core audit log (hash chain), AutoML engine, dataset preparation |
| 2 | WAF engine (supervised, unsupervised, semi-supervised) with model comparison reports |
| 3 | Vulnerability scanner (CVE, payloads, code-level weaknesses), reports, approved auto-fix through pull requests, roles and notifications |
| 4 | Deployment Assistant (IAM role and keys connection, described and undescribed modes, Terraform export), infrastructure recommender |
| 5 | Monitoring: commit-triggered and daily scans, cloud scanning (VPC, EC2, Auto Scaling, IAM, S3, RDS), baselines and drift, infrastructure change flow, drift classifier and anomaly detector |
| 6 | Blockchain anchoring and Verify integrity, learning loops across all models, full integration, testing, demo and documentation |

Everything above is delivered. A project this large is best built by a team, with work split across modules (for example: scanner, WAF and ML, cloud and deployment, portal and audit). Build in this order so each step has something working to demo: portal and GitHub scan, then WAF, then fixes, then deployment, then monitoring, then blockchain.

## 9. Limitations

- ML models depend on dataset quality; results must be validated on unseen data.
- Auto-fix is limited to low-risk changes.
- AI-created infrastructure must be reviewed by the user before approval.
- AWS only in the first version.

## 10. Future Scope

Azure and GCP support, LLM-based code fix generation, cost optimization engine, compliance reports (SOC 2, ISO 27001), multi-tenant SaaS.

---

## 11. Build Prompt (paste into an AI assistant or coding tool)

```
You are a senior cloud security architect and ML engineer. Help me build "ChainState",
my final-year major project, step by step. Start with the MVP.

PROJECT
ChainState is middleware between users and a cloud provider (AWS first). Users submit an
app (ZIP or GitHub). ChainState scans it, reports/fixes vulnerabilities, deploys it to AWS
with AI-designed infrastructure, protects it with an ML WAF, and monitors it continuously.

MODULES
1. Portal & API (FastAPI + React): auth, "Connect GitHub" (GitHub App, pick repos, no manual
   re-upload), ZIP upload also supported, ownership confirmation, per-repo settings (branches,
   scan on push/PR, deploy-on-push), dashboard, reports.
2. Vulnerability Scanner: static (Semgrep, Bandit, dependency audit vs CVE/NVD) and dynamic
   (Docker sandbox + PayloadsAllTheThings payloads). ML classifier to reduce false positives.
   Report: severity, file/line, explanation, fix. Auto-fix only safe issues.
3. WAF Engine: inspect requests for SQLi, XSS, RCE, path traversal. Supervised models for
   known attacks, unsupervised (Isolation Forest, Autoencoder) for zero-days.
4. AutoML Engine: for each task train many algorithms (Logistic Regression, Naive Bayes,
   SVM, Random Forest, XGBoost, LightGBM, MLP; unsupervised: Isolation Forest, One-Class SVM,
   Autoencoder, LOF), cross-validate, compute accuracy/precision/recall/F1/ROC-AUC/FPR/latency,
   rank with a weighted score that favors recall and low false positives, pick the best, store
   it in MLflow, and retrain on new data.
5. Deployment Assistant (build in full; the client chooses per project): ask "Deploy to AWS with ChainState?".
   If No (already deployed elsewhere or not ready), skip it: only scan, report and fix, and
   never create or change infrastructure. If Yes, ask "Describe infrastructure?".
   Described: parse plain-language needs, create EC2/RDS/ALB/Auto Scaling via boto3, connect
   them, return a connection report. Undescribed: analyze the app and design infrastructure.
   Offer Terraform export. Train a recommender on past deployments. Require human approval
   before changes and implement rollback.
6. Monitoring & Auto-Remediation: works for ChainState-deployed projects AND existing projects
   users upload or connect (GitHub link, ZIP, read-only cross-account IAM role). Watch
   CloudWatch logs/traffic, rescan on repo change or schedule, detect bugs and backdoors, and
   let the client choose per finding whether to close it. Closing = apply fix with approval,
   backup and rollback, then re-scan to verify. Per-project modes: alert only, ask before
   fixing, auto-fix low-risk. WAF in front of the existing app.

CODE-LEVEL FINDINGS AND REPORT
Besides CVEs and payload tests, scan the whole project's code for missing or weak controls:
missing input validation/sanitization (input reaching SQL, shell, file paths, templates,
eval), missing output encoding, missing auth/authorization checks, CSRF gaps, unsafe
functions, hard-coded secrets, weak crypto, insecure upload/CORS/cookies, and suspicious
backdoor-like code. The final report must list every finding with file and line number, the
issue, a plain-language reason it is dangerous (for example "no validation before os.system
can cause remote code execution"), severity, ML confidence score, supporting CVE/payload
reference, and a suggested fix. Never modify code while scanning. End the report with
"Close these backdoors and fix these issues?" and apply fixes only if the client clicks Yes
(all findings or selected ones), showing a before/after diff, taking a backup, and re-scanning
to verify.

AWS CONNECTION AND AI-BUILT INFRASTRUCTURE
Instead of the client building infrastructure manually in the console, the client connects
their AWS account and the AI builds it. Support two connection methods: (1) IAM role via
CloudFormation template + STS AssumeRole with External ID, short-lived credentials, no stored
keys (recommended); (2) access keys, encrypted with KMS/Secrets Manager, used
only for the approved task, root keys rejected. Offer read-only and deploy permission levels;
tag everything ChainState creates with managed-by=chainstate. Flow: client describes needs or
the AI analyzes the app -> show plan with resources, connections and cost estimate -> client
approves -> create and connect resources (boto3, or Terraform if requested) -> verify health,
roll back on failure -> connection report. Store anonymized metadata from each deployment (app
type, framework, traffic, architecture, cost, failures, client edits; no code, credentials or
account IDs, opt-in only) and use the AutoML engine to retrain and compare recommender models
so future projects get better designs, with a model comparison report.

COMMIT-TRIGGERED ALERTS AND ROLES
For monitored projects, support teams with roles (Owner/Admin, Security engineer, Developer,
Viewer/Auditor). On every commit/push, scan immediately (incremental), tie the result to the
commit, author and branch, and if a backdoor, missing validation, bug or vulnerable dependency
is found, create a report (file and line, reason, severity, ML confidence, suggested fix) and
notify the responsible users and roles by severity and commit author through in-app (Supabase
Realtime), email, Slack/Teams and GitHub status or PR comment. The notification asks
"Fix these issues? Yes / No" (all or selected findings). Yes: prepare the fix with diff and
backup, apply as a PR or approved patch, re-scan to verify, notify the team. No: keep the issue
open and tracked, and log who decided and when. If nobody responds, send reminders and escalate
critical findings. Never change code without a Yes unless the project is set to auto-fix
low-risk issues. Support per-user notification preferences and keep a full audit log.

AUDIT TRAIL AND BLOCKCHAIN LOGS
Add an append-only audit log of who did what and when: logins, role changes, GitHub/AWS
connections, scans (trigger, commit, author), notifications, Yes/No fix decisions, who approved
and applied each fix (diff hash, backup ID, re-scan result), infrastructure actions and
rollbacks, and model selection/retraining events. Each record has timestamp, user, role, action,
project, finding ID, commit ID, IP, result and a SHA-256 hash linked to the previous record
(hash chain). Batch records into Merkle roots and anchor them on a blockchain (Hyperledger
Fabric, or an Ethereum-compatible testnet such as Sepolia/Polygon for the demo). Store only
hashes on-chain, never code, personal data or credentials. Provide a "Verify integrity" button
that recomputes hashes and compares them to the chain, and shows exactly which records were
altered. Dashboard: searchable timeline ("who fixed this?"), per-finding history, exportable
PDF/CSV audit reports with blockchain proof, a read-only Auditor role, and no update/delete
permission on audit logs for any role.

CLOUD SCANNING AND MONITORING
If the client enables monitoring, also scan and watch the AWS account for the project (built by
ChainState or by the client). Use a read-only IAM role. Check VPC and security groups (open
ports, route changes, flow logs), EC2 (unknown keys, public IPs, suspicious user-data, unpatched
AMIs, IMDSv1), Auto Scaling and launch templates (tampered scripts, unknown AMIs), IAM (new
users/roles/keys, wildcard permissions, roles trusting unknown accounts, no MFA), S3, RDS, load
balancer/WAF (HTTP listeners, removed rules) and logging (CloudTrail disabled). Save the approved
configuration as a baseline and flag drift. Trigger immediate checks from CloudTrail/EventBridge
events and run a full daily scan. Use CloudTrail, VPC Flow Logs, AWS Config,
GuardDuty, Security Hub and Inspector. Add an unsupervised anomaly model (for example Isolation
Forest) on API calls and traffic, and retrain with confirmed findings. Host checks via
Systems Manager with consent. Each finding shows resource ID, issue, why it is dangerous, who
changed it (CloudTrail), severity and suggested fix, then asks the responsible roles "Fix this?
Yes / No". Change cloud resources only on Yes, with a limited write role and a saved previous
setting for rollback, limited to resources tagged managed-by=chainstate unless approved
otherwise. Log everything in the blockchain-backed audit trail.

INFRASTRUCTURE CHANGES AND FUTURE ENHANCEMENTS
Support later edits to the cloud setup. Through ChainState: the client describes the change (or
edits the connected Terraform), the AI produces a change plan (additions/changes/removals, cost
difference, security impact, rollback steps), the client approves, the AI applies it with a saved
previous state, then automatically updates the baseline to a new version, adds the new resources
to monitoring and alarms, scans them immediately, updates the connection report and diagram, and
writes to the blockchain-backed audit trail. Direct edits in the AWS console/CLI: detect via
CloudTrail/AWS Config, compare with the baseline, notify the responsible roles "Was this change
made by you?" (Yes: accept and update the baseline; No/unknown: treat as possible tampering,
offer to revert on approval and escalate; Not sure: keep open and investigate), and log the
decision. Training: store each approved change as a training record for the infrastructure
recommender; train a supervised drift classifier (normal vs suspicious change) using the
client's answers as labels; retrain the unsupervised cloud anomaly detector on the new normal
after each approved change; retrain automatically after major changes or enough new data, and
release a new model only if it beats the current one in the model comparison report. Use only
anonymized, opt-in metadata across clients. Version baselines (v1, v2, v3) with rollback.

MAIN FLOW (every step is the client's choice)
Scan -> report -> STEP 1 "Close backdoors and fix issues?" (Yes: remove backdoors, patch CVE
dependencies, fix payload-exploitable bugs with backup + approval, re-scan; No: report only)
-> STEP 2 "Deploy to AWS with ChainState?" (client chooses; always built) -> STEP 3 "Monitor this
application through ChainState?" (Yes: daily + push-triggered scans, fix per chosen mode,
verify, feed confirmed findings and false positives back to AutoML for retraining; No: one-time
scan, monitoring can be enabled later).

EXISTING PROJECT FLOW
Connect existing project -> ownership check -> scan -> report -> enroll in monitoring ->
finding detected -> alert -> "Close it?" -> fix + verify, or leave open and track.

GITHUB TRIGGER FLOW
User connects GitHub once (GitHub App). ChainState clones the repo and runs a full scan.
A webhook on every push/pull request (verify signature) makes ChainState fetch only the
changed files, run an incremental scan, post the result as a commit status or PR comment,
and show it on the dashboard. If an issue is found, alert the client and, if they choose,
open a fix pull request, then re-scan to verify. If deploy-on-push is enabled and the scan
is clean, redeploy to AWS automatically (with approval rules). Also run a nightly scan to
catch newly published CVEs. Clone repos only inside the sandbox and delete after scanning.
7. Core Services: Supabase (PostgreSQL, Auth, Storage, Realtime) with Row Level Security on
   every table, audit logs, Secrets Manager/KMS for credentials, least-privilege IAM, approvals.

TECH STACK
Backend: Python + FastAPI (scanner, WAF, AutoML, AWS builder), Celery + Redis for background
jobs. Frontend: React. Database/auth/storage: Supabase. Model registry: MLflow or S3. Never
store AWS keys in normal Supabase tables; use Secrets Manager + KMS. Webhooks hit FastAPI,
which queues scans. Use Supabase Realtime to show live scan progress in React.

LEARNING TYPE SELECTION
Do not use only supervised learning. The AutoML engine must inspect the input data for each
task (labels present or not, how many, class balance, data type) and choose the learning type
accordingly: supervised when labeled data is plentiful; unsupervised (Isolation Forest,
One-Class SVM, Autoencoder, LOF, clustering) when data is unlabeled or labels are rare;
semi-supervised when there is a small labeled set and a large unlabeled one; and feedback-driven
retraining (periodic retraining, plus reinforcement or bandit methods) from fix outcomes
and client decisions. Where useful, combine types (supervised for known attacks plus
unsupervised for zero-days). Evaluate each candidate with metrics that fit its type, and choose
the winner by score only, never by default.

KEY REQUIREMENT: MODEL JUSTIFICATION REPORT
For every ML task, generate a client-facing report (HTML/PDF) with a table of all candidate
models and their scores, charts (bar chart, confusion matrix, ROC curve), the selected model,
and a plain-language reason why it won and why each other model was rejected, based on scores.

CONSTRAINTS
Only scan authorized apps. Sandbox all dynamic testing. Human approval for destructive actions.

DELIVERABLES (step by step, ask me clarifying questions first)
1. Architecture diagram and data flow
2. Folder structure
3. Database schema and API endpoints
4. ML plan per module: datasets, features, algorithms, evaluation, retraining
5. Starter code: AutoML pipeline with the justification report generator
6. Starter code: AWS resource creation module (boto3) with approval and rollback
7. 4-month roadmap with milestones
8. Demo script for a college project review

Begin with the AutoML engine and WAF module.
```
