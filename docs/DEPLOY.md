# Deploying Blanket Run (Stage 2 to 7)

> Stage 7 (security pass) adds three things. Nothing in Stage 7 has been run against AWS.
> 1. **`DELETE /me`** on the me function. Its role can now also delete a profile (`DeleteItem` on Profiles),
>    read and add AuditLog entries (`GetItem`, `PutItem`), and remove a user from **this** user pool only
>    (`cognito-idp:AdminDeleteUser` on the pool's ARN). The function gets `USER_POOL_ID` from the template.
> 2. **One CloudWatch alarm**, `blanket-run-errors`. It counts the HTTP API's 5xx answers plus the sweeper's
>    Lambda errors, in 5-minute windows, and goes to ALARM at 1 or more. Why not Lambda Errors for every
>    function: our handlers catch every exception and answer 500 themselves, so Lambda never counts those as
>    errors. API Gateway does, in its `5xx` metric. The alarm has no email action, so no address goes into
>    the repo. To see it: console, **CloudWatch**, **Alarms**, `blanket-run-errors`. "Insufficient data" or
>    "OK" is normal while nothing fails. To get an email, a team member can add an action there by hand.
> 3. **Security headers** for the website, from `customHttp.yml` in the repository root (the monorepo format:
>    `applications`, `appRoot: frontend`, `customHeaders`). Classic Amplify Hosting reads it. **Stage 7c:** our
>    live site is on the new AWS Amplify, which ignores this file, and a static single-page site there cannot set
>    response headers. So the built `index.html` now carries the same CSP (without `frame-ancestors`) and a
>    no-referrer policy as `<meta>` tags, read from this file at build time (`frontend/csp.ts`).
>
> Commands: run section "Deploy" again with the same `sam deploy`. Then check the headers from any computer,
> with your Amplify address:
> ```bash
> curl -s -D - -o /dev/null https://main.d1234abcd.amplifyapp.com/
> ```
> On the new Amplify, expect only `strict-transport-security` and `x-content-type-options: nosniff` (Amplify
> sends these itself). `content-security-policy`, `x-frame-options`, `referrer-policy` and `permissions-policy`
> will not be there (see `docs/SECURITY.md` section 7). Check the policy inside the page instead:
> ```bash
> curl -s https://main.d1234abcd.amplifyapp.com/ | grep -o '<meta http-equiv="Content-Security-Policy"[^>]*>\|<meta name="referrer"[^>]*>'
> ```
> Both tags must be printed. Then sign in on a phone, play the demo story once, and open the browser console on
> a laptop: it must show no "Content Security Policy" errors.

> Stage 5 adds routes and one function. `POST /stops/{id}/accept` and `/reject` go to the stops function.
> `POST /loads/{id}/hold`, `/return` and `/confirm-return` go to the loads function, whose role can now also
> write Notices and look up a profile by `ref`. `GET /notices` goes to the me function, whose role can now
> query Notices. A new `sweeper` function runs every 5 minutes (EventBridge Scheduler, `rate(5 minutes)`)
> with its own role. No new commands: run section "Deploy" again with the same `sam deploy`. To check
> "20 to 8 on the live site": after `seed.py --reset`, claim and pick up the 20 blankets as the demo
> volunteer, then as the shelter lower its need to 8. The volunteer's My run page shows "Your route changed"
> within 5 seconds. To see the sweeper work, open CloudWatch Logs for `<stack>-sweeper`: each run logs counts
> only. Nothing in Stage 5 has been run against AWS.

> Stage 4 adds the routes `POST /loads/{id}/claim`, `/release`, `/pickup` and `GET /my-runs` to the loads
> function, and a new stops function (`POST /stops/{id}/deliver`) with its own role. The loads, requests and
> stops roles can now also read the Organisations table in a batch, so matching skips suspended shelters.
> No new commands: run section "Deploy" again with the same `sam deploy`. To check "two phones race, one
> wins", sign in on two phones as the two demo volunteers (after `seed.py --reset`) and claim the same load
> at the same time. Or, from a computer, run `scripts/race.py` with `RACE_API_URL`, `RACE_TOKEN_A`,
> `RACE_TOKEN_B` and `RACE_LOAD_ID` set in the environment (see the top of that file). Nothing in Stage 4
> has been run against AWS.

> Stage 3 adds four Lambda functions (orgs, stock, requests, admin) and their roles to `template.yaml`, and
> widens `me`. No new commands: run section "Deploy" again with the same `sam deploy`. Then, as the admin
> made by `scripts/seed.py`, open the site and approve a test application to check "pending is blocked,
> approved works". Nothing in Stage 3 has been run against AWS.

Region is always **ap-south-1** (Mumbai). Everything except the website is created by one file, `template.yaml`.
The website is connected in the Amplify console.

You never type AWS keys. You sign in with `aws login`, and the tools borrow short-lived access from that.

**Main path:** Terminal on a Mac with Apple silicon (arm64). **Alternative:** AWS CloudShell (last section).

Do not paste command output into chat, issues or screenshots. Some of it contains the account number.

---

## 0. What you need
- An AWS account, and a sign-in that is allowed to create IAM roles, Cognito, DynamoDB, Lambda and API Gateway.
  For this hackathon account, an IAM user with `AdministratorAccess` is the simplest. Turn on MFA for it.
- A GitHub account that can read this repository (for Amplify).
- A phone, to test at the end.

## 1. Set the USD 10 budget alert first (console, about 3 minutes)
1. Sign in to the AWS console. Open **Billing and Cost Management**, then **Budgets**, then **Create budget**.
2. Choose **Use a template (simplified)**, then **Monthly cost budget**.
3. Budget name `blanket-run-10-usd`. Amount **10** USD. Type your own email for alerts. Create budget.
4. If **Budgets** is missing or greyed out, sign in once as the account's root user and open
   **Account, IAM user and role access to Billing information**, then turn it on.

This alert only warns you. It does not stop spending. Deleting everything (section 9) is what stops it.

## 2. Install the tools on your Mac (once)
Open **Terminal** (press Cmd+Space, type Terminal).

AWS CLI. You need version **2.32 or newer**, because older versions do not have `aws login`:
```bash
curl "https://awscli.amazonaws.com/AWSCLIV2.pkg" -o "$HOME/Downloads/AWSCLIV2.pkg"
```
```bash
sudo installer -pkg "$HOME/Downloads/AWSCLIV2.pkg" -target /
```
```bash
aws --version
```
The first words should look like `aws-cli/2.32.0` or a higher number. If the number is lower, run the two
install commands again.

SAM CLI, the arm64 package (for Apple silicon Macs):
```bash
curl -L "https://github.com/aws/aws-sam-cli/releases/latest/download/aws-sam-cli-macos-arm64.pkg" -o "$HOME/Downloads/aws-sam-cli-macos-arm64.pkg"
```
```bash
sudo installer -pkg "$HOME/Downloads/aws-sam-cli-macos-arm64.pkg" -target /
```
```bash
sam --version
```
Turn off SAM's usage reports if you like: `export SAM_CLI_TELEMETRY=0`.

Python 3 is needed for the seed script. `python3 --version` should print 3.9 or newer. If macOS offers to
install the developer tools, accept.

Get the code:
```bash
git clone https://github.com/ayushkumar9122006/blanket-run-winterhack.git
```
```bash
cd blanket-run-winterhack
```

## 3. Sign in without access keys
```bash
aws login --profile blanket
```
When it asks for a region, type `ap-south-1`. A browser tab opens. Sign in as your AWS user and allow the
request. Come back to Terminal. The sign-in lasts a few hours. When it ends, run the same command again.

SAM and Python scripts may not understand `aws login` profiles directly. So add a second profile that hands
them temporary keys from the first one. Open the config file:
```bash
open -e ~/.aws/config
```
Add these lines at the **end** of the file and save. Leave the `[profile blanket]` part that `aws login`
wrote exactly as it is:
```ini
[profile blanket-tools]
credential_process = aws configure export-credentials --profile blanket --format process
region = ap-south-1
```
If a later step says it cannot find `aws`, replace `aws` in that line with the full path printed by `which aws`.

Check that the tools profile works. This prints your account number, so look at it but do not share it:
```bash
aws sts get-caller-identity --profile blanket-tools
```
From now on, **`sam deploy` and `seed.py` use the `blanket-tools` profile.**

## 4. Deploy the backend
Check the template (works offline):
```bash
sam validate --lint --region ap-south-1
```
Deploy. There is no `sam build` step: the Lambda code in `backend/src` uses only Python's standard library
and boto3, which Lambda already has.
```bash
sam deploy --template-file template.yaml --stack-name blanket-run --region ap-south-1 --profile blanket-tools --resolve-s3 --capabilities CAPABILITY_IAM --no-confirm-changeset --no-fail-on-empty-changeset --parameter-overrides SiteUrl=https://placeholder.invalid
```
It takes a few minutes. At the end, print the three values the website needs:
```bash
aws cloudformation describe-stacks --stack-name blanket-run --region ap-south-1 --profile blanket-tools --query "Stacks[0].Outputs[].[OutputKey,OutputValue]" --output text
```
Keep `ApiUrl`, `UserPoolId` and `UserPoolClientId`. Their values are not secret.

## 5. Add the simulated Patna data
```bash
python3 -m venv .venv
```
```bash
source .venv/bin/activate
```
```bash
pip install boto3
```
```bash
python3 scripts/seed.py --stack blanket-run --profile blanket-tools
```
It asks you for a demo password, twice. Choose one with 10 or more characters, with a lower case letter, an
upper case letter and a number. It is not shown and not saved anywhere. It is used for all demo users.

It makes these sign-ins (all invented; `example.com` cannot receive mail): `demo.admin@example.com`,
`demo.keeper@example.com`, `demo.lantern@example.com`, `demo.asha@example.com`, `demo.riverside@example.com`,
`demo.volunteer1@example.com` and `demo.volunteer2@example.com`. It also puts one load of 20 double blankets
at Gandhi Maidan and three shelter requests (20, 12 and 5) in Kankarbagh, Rajendra Nagar and Boring Road.
Running it again is safe.

### Start the demo again (`--reset`)

Run this before a rehearsal, or in the middle of a run if something goes wrong. Deploy first with `sam deploy`
if the code changed.
```bash
python3 scripts/seed.py --reset --stack blanket-run --profile blanket-tools
```
(In CloudShell use `--profile none`.) It prints the stack name and the region and makes you type the stack name.
Anything else cancels and nothing is deleted. It only clears the tables that belong to that stack (it checks them
against the stack first): loads, requests, stops, stock, notices and the audit history. It frees every volunteer's
active load and puts the demo accounts right. It also deletes every organisation that is not a demo one and lets
volunteers apply again (a person whose organisation is deleted becomes a plain volunteer). Sign-in accounts are
kept, so no password is asked.
Result: one load of 20 blankets, Lantern House needs 20 tonight, Asha Night Shelter needs 12.

## 6. Put the website on Amplify Hosting (console)
1. In the console, open **AWS Amplify**, then **Create new app**, then **GitHub**. Authorise GitHub and choose
   the repository `blanket-run-winterhack` and the branch that was merged (normally `main`).
2. Tick **My app is a monorepo** and type `frontend` as the folder. Amplify finds `amplify.yml` in the repository.
3. Under **Environment variables** add these three, with the values from section 4:

   | Name | Value |
   | --- | --- |
   | `VITE_API_URL` | the `ApiUrl` value |
   | `VITE_USER_POOL_ID` | the `UserPoolId` value |
   | `VITE_USER_POOL_CLIENT_ID` | the `UserPoolClientId` value |
4. Choose **Save and deploy**. Wait until all steps are green.
5. Copy the app address. It looks like `https://main.d1234abcd.amplifyapp.com`.

## 7. Let the website call the API (CORS)
The API accepts calls only from your Amplify address and from `localhost`. Run the deploy again with the
real address. No slash at the end:
```bash
sam deploy --template-file template.yaml --stack-name blanket-run --region ap-south-1 --profile blanket-tools --resolve-s3 --capabilities CAPABILITY_IAM --no-confirm-changeset --no-fail-on-empty-changeset --parameter-overrides SiteUrl=https://main.d1234abcd.amplifyapp.com
```
Replace the address with yours.

## 8. Test on a phone
1. Open the Amplify address. You should see **Sign in** and, at the bottom, "Prototype with simulated shelters and volunteers."
2. Sign in as `demo.volunteer1@example.com` with the demo password. You should see "20 blankets, double" with
   the shelter name and distance. The list refreshes by itself every 5 seconds.
3. Optional: **New here? Create an account**, use your own email, and type the code Cognito emails you. Cognito's
   built-in email allows only 50 messages a day, so use the demo users for demos. A new account is always a volunteer.

If sign-in works but the list shows an error, the usual cause is a wrong `SiteUrl` (section 7) or a typo in an
Amplify variable (section 6, then **Redeploy this version**).

## 9. Delete everything (stops all charges)
1. **Amplify:** console, open the app, **App settings**, **General settings**, **Delete app**.
2. **The stack** (API, Lambda, Cognito users, all 8 tables and their data, log groups):
   ```bash
   sam delete --stack-name blanket-run --region ap-south-1 --profile blanket-tools --no-prompts
   ```
3. **SAM's upload bucket.** `--resolve-s3` made a bucket named `aws-sam-cli-managed-default-samclisourcebucket-...`.
   In the console open **S3**, choose that bucket, then **Empty**, then run:
   ```bash
   aws cloudformation delete-stack --stack-name aws-sam-cli-managed-default --region ap-south-1 --profile blanket-tools
   ```
4. **Budget:** console, **Budgets**, delete `blanket-run-10-usd` (optional, it costs nothing).
5. **Check nothing is left:**
   ```bash
   aws cloudformation list-stacks --region ap-south-1 --profile blanket-tools --stack-status-filter CREATE_COMPLETE UPDATE_COMPLETE --query "StackSummaries[].StackName"
   ```
   The list should be empty (or not contain `blanket-run`).
6. **Sign out and tidy up:**
   ```bash
   aws logout --profile blanket
   ```
   Then remove the `[profile blanket-tools]` lines from `~/.aws/config`.

---

## Alternative: AWS CloudShell
Use this if Terminal is not possible. CloudShell is already signed in as you, so there are no profiles.

1. In the console, switch the region to **Asia Pacific (Mumbai) ap-south-1**, then click the CloudShell icon
   (a small terminal at the top).
2. Check the tools: `aws --version` and `sam --version`. If `sam` is missing, install it from the
   [SAM install page](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html)
   (Linux, arm64 or x86_64, whichever `uname -m` shows).
3. Get the code: `git clone https://github.com/ayushkumar9122006/blanket-run-winterhack.git`, then
   `cd blanket-run-winterhack`.
4. Do sections 1, 6, 7 and 8 as written. For sections 4, 5 and 9, use the same commands **without**
   `--profile blanket-tools`. For the seed script use `python3 scripts/seed.py --stack blanket-run --profile none`
   (after `pip install --user boto3`).
5. CloudShell removes files after 120 days without use. Nothing in AWS depends on them.
