# Working on LabLock

LabLock manages synthetic makerspace reservations. The Python application owns
authorization and records. AgentCore proposes tool calls. The web app presents
server receipts and observable policy decisions.

- Preserve the trust boundary. Derive actor IDs from authenticated server
  context. Re-evaluate role, scope, certification, approvals, and availability
  at the operation boundary. Keep booking, occupancy, approval consumption,
  and audit updates in the same transaction.
- Treat prompts, proposed tool arguments, and retrieved text as untrusted data.
  Keep the model tool inventory explicit. Leave supervisor and administrator
  actions on their authenticated human routes.
- Keep fixtures synthetic and evaluation isolated. Report local policy checks
  and cloud results from their respective runs. A cloud claim requires live
  AWS evidence. A model claim requires an observed model response.
- Keep local credentials, SQLite state, cloud credentials, tokens, and private
  notes out of commits and shared artifacts. Use Munim Virtual for desktop
  checks. Upload only the intended artifact to a verified, authorized target.
- Coordinate in-scope edits through a single owner per path. Before finishing,
  run the relevant CI commands and document unfinished verification in TASKS.md.

## Local checks

From the repository root, set up Python with
`python3 -m venv .venv`, then run
`.venv/bin/python -m pip install -r requirements-dev.txt`
and `.venv/bin/python -m pytest`. In `apps/web`, run
`npm ci`, `npm run lint`, `npm run typecheck`, and `npm run build`.

Use `docs/aws-deployment.md` to verify account, region, model access, and bounded
AWS usage before provisioning project-owned resources.
