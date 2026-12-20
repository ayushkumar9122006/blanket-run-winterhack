# Blanket Run: working rules for Claude Code

Read `PLAN.md` fully before doing anything. It is the source of truth. If something in it is
unclear or looks wrong, ask before you build.

## How we work
- Build one stage at a time, in the order in `PLAN.md`. Never start the next stage by yourself.
- Start each stage by showing a short plan and any questions. Wait for a yes.
- End each stage with: tests run and their real results, one commit named `Stage N: <result>`,
  the branch pushed, and a short summary in simple English. Then stop.
- A team member reviews and merges the pull request. Merging is the team's approval.
- Update the progress list in `docs/PROGRESS.md` in every stage.
- Never say something works unless you ran it. If a test was skipped, say so.

## AWS
- Never run a command that creates, changes or deletes AWS resources. Never ask for AWS keys.
- Write the exact commands in `docs/DEPLOY.md`. A team member runs them in AWS CloudShell.
- Region is `ap-south-1`. Everything is defined in `template.yaml` (AWS SAM), except Amplify
  Hosting, which a team member connects in the console.

## Code
- Backend: Python 3.12 in `backend/src`, standard library and `boto3` only, so `sam deploy` works
  without a build step. Tests in `backend/tests` with pytest.
- Frontend: React + Vite + TypeScript in `frontend/`.
- Concurrency tests run against DynamoDB Local (`docker run -p 8000:8000 amazon/dynamodb-local`).
  Do not use a mock for them.
- Keep business rules in plain functions, separate from the Lambda handlers.
- Short functions, clear names, comments only where the reason is not obvious. Every team member
  must be able to explain the claim and re-match code to a judge.

## Security and privacy
- No secrets, account IDs or personal emails in the repo. The single exception is the throwaway demo password in README.md for the simulated demo accounts.
- The server decides role, status and ownership on every call. Never trust the browser.
- Do not collect phone numbers, documents, photos, volunteer location, or anything about the people
  who receive blankets.

## Honesty
- All shelters, collection points and volunteers are simulated. Use invented names.
- Never claim real users, real deliveries or a measured shortage.
- List Claude Code, and every library with its licence, in `WRITEUP.md`.
