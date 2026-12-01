# AWS deployment

LabLock declares its AWS backend in CloudFormation. The application stack includes two Bedrock AgentCore managed harnesses using Nova 2 Lite, a versioned Bedrock Guardrail, an IAM-authenticated AgentCore Gateway with Cedar in enforce mode, Lambda functions, DynamoDB, a Cognito user pool, a JWT-protected HTTP API, and CloudWatch log groups. A second stack owns a private encrypted S3 bucket for Lambda releases.

This workspace has no authenticated AWS profile or configured Region. An AWS account is required to verify provisioning, model calls, managed inline handoffs, JWT authentication, and Gateway policy decisions.

## Preflight

Install Python 3.13+ and the pinned SDK. Authenticate with your existing AWS CLI profile and set `LABLOCK_PROFILE`, `LABLOCK_REGION`, and `LABLOCK_ACCOUNT` in your shell. Set `LABLOCK_WEB_ORIGIN` to the final frontend's HTTPS origin. The deployer verifies the named profile against the explicit account ID before changing resources.

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-cloud.txt
python -m scripts.cloud preflight \
  --profile "$LABLOCK_PROFILE" --region "$LABLOCK_REGION" --account "$LABLOCK_ACCOUNT"
```

The script accepts `us-east-1`, `us-west-2`, and `ap-south-1`. Preflight checks that the selected Region exposes native CloudFormation AgentCore resource types and an active Nova 2 Lite global inference profile. Use synthetic data. The global profile can route prompts outside the source Region. Organization service control policies must allow the required cross-Region model invocations. The optional `--probe-model` flag verifies live invocation with an eight-token call. Deployment includes the same bounded call. [AgentCore Regions](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-regions.html) · [Nova 2 Lite model card](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-nova-2-lite.html)

Use a deployment principal allowed to manage both CloudFormation stacks and their resources, create and pass the application roles, and read and upload the release artifacts. The CloudFormation principal needs `bedrock-agentcore:InvokeGateway` on the LabLock Gateway to validate Cedar. The deployer needs `bedrock:GetInferenceProfile` and `bedrock:InvokeModel` for the model probe, DynamoDB item and transaction permissions for seeding, and `cognito-idp:AdminGetUser` for account binding. Runtime roles are narrower. Harness roles can invoke the chosen model and use the managed environment's workload identity, container image and telemetry services. The secured role can apply its versioned Guardrail. Booking data and Gateway access belong to the API and tool execution roles. [Gateway permissions](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-permissions.html) · [Harness permissions](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness-security.html)

## Deploy and sign in

```bash
python -m scripts.cloud deploy \
  --profile "$LABLOCK_PROFILE" --region "$LABLOCK_REGION" --account "$LABLOCK_ACCOUNT" \
  --web-origin "$LABLOCK_WEB_ORIGIN"
```

1. Set the frontend host build variables from the output. Set `LABLOCK_API_ORIGIN`, `NEXT_PUBLIC_COGNITO_DOMAIN`, and `NEXT_PUBLIC_COGNITO_CLIENT_ID`. Build from `apps/web` and publish to the supplied HTTPS origin. Enable server-side Next.js support for the API proxy.
2. Cognito registers `/auth/callback` and `/login` on that exact origin and uses authorization code with PKCE and the `openid` scope. Self-registration is disabled. Create each intended reviewer account in the LabLock Cognito pool and have that person complete initial sign-in and confirm their account.
3. Bind the confirmed Cognito account to a synthetic LabLock user. Set `LABLOCK_COGNITO_USERNAME` to the confirmed username and choose `student-ada`, `student-ben`, `supervisor-lee`, or `admin-rio`. Assign privileged users only to their intended operators.

```bash
python -m scripts.cloud map-user \
  --profile "$LABLOCK_PROFILE" --region "$LABLOCK_REGION" --account "$LABLOCK_ACCOUNT" \
  --username "$LABLOCK_COGNITO_USERNAME" --actor student-ada
```

Binding uses the Cognito user's verified subject. The API checks the JWT authorizer subject against the DynamoDB mapping and resolves the user's role from server-side data on each request. Disabling a LabLock user blocks access during the existing token's 15-minute lifetime. [API Gateway JWT authorizers](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-jwt-authorizer.html) · [Cognito authorization code grant](https://docs.aws.amazon.com/cognito/latest/developerguide/authorization-endpoint.html)

## Verify the live integration

- Confirm `GET /api/health` succeeds and an unauthenticated `GET /api/session` receives an authorization failure.
- Sign in as a student. Ask the agent to list equipment and inspect the verified tool receipt. Book a permitted slot, confirm it appears in personal bookings, and cancel it.
- Request a restricted booking that requires a supervisor. Review the request through a bound supervisor's dashboard. Check that the student can book the approved slot once.
- Run the administrator's fixed synthetic evaluation. The reference model can propose an eligibility check, and its callback uses isolated fixture data. The evaluation cannot write to the live booking table.
- Review the application logs and API access logs in CloudWatch. The API logs timing, status, route, and size. Find AgentCore's separate log groups by the actual underlying runtime IDs.

For a failed CloudFormation run, inspect the first failed resource in CloudFormation Events. Seeding is atomic and idempotent. If an authenticated API request times out after a write proposal, check bookings or approval status before repeating the request. The 29-second HTTP API integration limit includes model orchestration and tool handoffs.

## Cost and cleanup

The stack uses on-demand DynamoDB, Lambda reserved concurrency of four for the API and six for the tools, seven-day retention for app-controlled log groups, and disabled persistent AgentCore Memory. Both managed harnesses cap output at 800 tokens across up to four iterations per invocation and use a 20-second harness timeout. The app also limits inline handoffs. A runtime session expires after 60 seconds idle or 120 seconds total. [Harness cost controls](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness-operations.html)

At a demo scale of 200 Gateway operations and 100 policy authorization requests, published unit rates imply **$0.0035** for those request types. With 100 harness sessions, five active vCPU-seconds and 70 GiB-seconds per session, published v2 consumption rates would add about **$0.051** for runtime. Those session sizes are assumptions and need measurement in the account. Model inference, Guardrails, any separately billed policy token features, Cognito, API Gateway, Lambda, DynamoDB, S3, CloudWatch, and frontend hosting are separate. Estimate inference from measured input and output tokens and the Nova 2 Lite rates for the selected profile. Confirm pricing before deployment. [AgentCore pricing](https://aws.amazon.com/bedrock/agentcore/pricing/) · [Amazon Bedrock pricing](https://aws.amazon.com/bedrock/pricing/) · [AWS Pricing Calculator](https://calculator.aws/)

Cleanup deletes both LabLock stacks, their synthetic data, and Cognito users. Export any evidence you intend to keep. The command checks the expected account, stack tags, and S3 owner, and deletes only release artifacts from the verified bucket. External frontend hosting and AWS service-created CloudWatch groups are managed separately.

```bash
python -m scripts.cloud cleanup \
  --profile "$LABLOCK_PROFILE" --region "$LABLOCK_REGION" --account "$LABLOCK_ACCOUNT" \
  --delete-lablock-data
```

To review the IaC without AWS access, run `python -m scripts.cloud render` and `python -m scripts.cloud render --artifacts`. Offline rendering uses example model ARNs. Deployment resolves the actual model profile and destination model ARNs.
