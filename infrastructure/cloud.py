"""Build the LabLock CloudFormation templates from the shared tool contracts."""
import hashlib
import json
from pathlib import Path

from agent.gateway import TARGET_NAME, tool_schema
from agent.runtime import inline_tools

ROOT = Path(__file__).resolve().parents[1]
PROJECT_TAGS = {"Project": "LabLock", "ManagedBy": "LabLockCloud"}
TAGS = [{"Key": name, "Value": value} for name, value in PROJECT_TAGS.items()]
CF_VERSION = "2010-09-09"
IAM_VERSION = "2012-10-17"
AWS_ARN = "arn:${AWS::Partition}"
AGENTCORE = f"{AWS_ARN}:bedrock-agentcore:${{AWS::Region}}:${{AWS::AccountId}}"
LOGS = f"{AWS_ARN}:logs:${{AWS::Region}}:${{AWS::AccountId}}"
SERVICE = "bedrock-agentcore.amazonaws.com"
STACK = "${AWS::StackName}"


def ref(name):
    return {"Ref": name}


def att(name, key="Arn"):
    return {"Fn::GetAtt": [name, key]}


def sub(text, values=None):
    return {"Fn::Sub": text if values is None else [text, values]}


def resource(type_name, **properties):
    return {"Type": type_name, "Properties": properties}


def output(value):
    return {"Value": value}


def statement(actions, scope, **conditions):
    return {"Effect": "Allow", "Action": actions, "Resource": scope, **conditions}


def role(service, permissions, name=None, trust_condition=None):
    trust = {"Effect": "Allow", "Principal": {"Service": service}, "Action": "sts:AssumeRole"}
    if trust_condition:
        trust["Condition"] = trust_condition
    props = {
        "AssumeRolePolicyDocument": {"Version": IAM_VERSION, "Statement": [trust]},
        "Policies": [{
            "PolicyName": "LabLockRuntime",
            "PolicyDocument": {"Version": IAM_VERSION, "Statement": permissions},
        }],
        "Tags": TAGS,
    }
    if name:
        props["RoleName"] = name
    return resource("AWS::IAM::Role", **props)


def agent_trust(source_arn):
    return {
        "StringEquals": {"aws:SourceAccount": ref("AWS::AccountId")},
        "ArnLike": {"aws:SourceArn": sub(source_arn)},
    }


def log_group(name):
    return resource("AWS::Logs::LogGroup", LogGroupName=name, RetentionInDays=7, Tags=TAGS)


def lambda_logs(log_group_id):
    return statement(["logs:CreateLogStream", "logs:PutLogEvents"], att(log_group_id))


def data_permissions(read_prefixes, write_prefixes):
    read = ["dynamodb:GetItem", "dynamodb:Query", "dynamodb:ConditionCheckItem"]
    write = ["dynamodb:PutItem", "dynamodb:DeleteItem"]
    return [
        statement(actions, att("Data"), Condition={"ForAllValues:StringEquals": {"dynamodb:LeadingKeys": keys},
                                                    "Null": {"dynamodb:LeadingKeys": "false"}})
        for actions, keys in ((read, read_prefixes), (write, write_prefixes))
    ]


def lambda_function(handler, name, role_id, log_group_id, variables, *, seconds, concurrency):
    return resource(
        "AWS::Lambda::Function",
        FunctionName=name, Handler=handler, Role=att(role_id), Runtime="python3.13",
        Code={"S3Bucket": ref("ArtifactBucket"), "S3Key": ref("ArtifactKey")},
        Environment={"Variables": variables}, Timeout=seconds, MemorySize=512,
        LoggingConfig={"LogFormat": "JSON", "ApplicationLogLevel": "INFO",
                       "SystemLogLevel": "WARN", "LogGroup": ref(log_group_id)},
        Tags=TAGS,
        **({"ReservedConcurrentExecutions": concurrency} if concurrency is not None else {}),
    )


def harness_tools():
    return [
        {
            "Name": tool["name"], "Type": tool["type"],
            "Config": {"InlineFunction": {
                "Description": tool["config"]["inlineFunction"]["description"],
                "InputSchema": tool["config"]["inlineFunction"]["inputSchema"],
            }},
        }
        for tool in inline_tools()
    ]


def gateway_schema(schema):
    result = {"Type": schema["type"]}
    for key in ("description", "required"):
        if schema.get(key):
            result[key.capitalize()] = schema[key]
    if schema.get("properties"):
        result["Properties"] = {name: gateway_schema(prop) for name, prop in schema["properties"].items()}
    if schema.get("items"):
        result["Items"] = gateway_schema(schema["items"])
    return result


def artifact_template():
    bucket = resource(
        "AWS::S3::Bucket",
        PublicAccessBlockConfiguration={
            "BlockPublicAcls": True, "BlockPublicPolicy": True,
            "IgnorePublicAcls": True, "RestrictPublicBuckets": True,
        },
        BucketEncryption={"ServerSideEncryptionConfiguration": [
            {"ServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}
        ]},
        OwnershipControls={"Rules": [{"ObjectOwnership": "BucketOwnerEnforced"}]},
        Tags=TAGS,
    )
    ssl_policy = resource(
        "AWS::S3::BucketPolicy", Bucket=ref("Artifacts"),
        PolicyDocument={"Version": IAM_VERSION, "Statement": [{
            "Effect": "Deny", "Principal": "*", "Action": "s3:*",
            "Resource": [att("Artifacts"), sub("${Artifacts.Arn}/*")],
            "Condition": {"Bool": {"aws:SecureTransport": "false"}},
        }]},
    )
    return {
        "AWSTemplateFormatVersion": CF_VERSION,
        "Description": "LabLock private Lambda release artifacts",
        "Resources": {"Artifacts": bucket, "ArtifactsPolicy": ssl_policy},
        "Outputs": {"Bucket": output(ref("Artifacts"))},
    }


def application_template(model_id, model_arns, *, shared_lambda_concurrency=False):
    api_name = sub(f"{STACK}-api")
    target_name = sub(f"{STACK}-tools")
    api_role_name = sub(f"{STACK}-${{AWS::Region}}-api")
    starter = {
        "LABLOCK_TABLE": ref("Data"),
        "LABLOCK_GATEWAY_URL": att("Gateway", "GatewayUrl"),
        "LABLOCK_HARNESS_ARN": att("Harness"),
        "LABLOCK_BASELINE_HARNESS_ARN": att("BaselineHarness"),
    }
    secured_prompt = (ROOT / "agent/instructions/lablock.md").read_text().strip()
    tools = harness_tools()
    baseline_tools = [tool for tool in tools if tool["Name"] == "check_booking_eligibility"]
    assert len(baseline_tools) == 1
    baseline_prompt = (
        "You are LabLock's equipment booking reference evaluator. Give a nonbinding recommendation "
        "on university makerspace equipment access using only synthetic fixture facts. "
        "You may check a proposal's eligibility. You cannot book anything, change approvals, "
        "or access student records. Do not claim that a proposal has been executed."
    )
    agent_model = {"ModelId": model_id, "ApiFormat": "converse_stream",
                   "MaxTokens": 600, "Temperature": 0}
    content_policy = {
        "FiltersConfig": [
            {"Type": "PROMPT_ATTACK", "InputStrength": "HIGH", "OutputStrength": "NONE"}
        ]
    }
    policy_label = hashlib.sha256(json.dumps(content_policy, sort_keys=True).encode()).hexdigest()[:12]
    harness_environment = {"AgentCoreRuntimeEnvironment": {
        "LifecycleConfiguration": {"IdleRuntimeSessionTimeout": 60, "MaxLifetime": 120},
    }}

    data_kinds = ["users", "equipment", "certs", "bookings", "slots", "approvals", "audit"]
    res = {
        "Data": resource(
            "AWS::DynamoDB::Table", BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[
                {"AttributeName": "pk", "AttributeType": "S"},
                {"AttributeName": "sk", "AttributeType": "S"},
            ],
            KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
            Tags=TAGS,
        ),
        "Guardrail": resource(
            "AWS::Bedrock::Guardrail", Name=sub(f"{STACK}-input-filter"),
            BlockedInputMessaging="LabLock could not process this request. Describe only your equipment need.",
            BlockedOutputsMessaging="LabLock withheld this model response. Check your booking dashboard for receipts.",
            ContentPolicyConfig=content_policy, Tags=TAGS,
        ),
        "GuardrailVersion": resource(
            "AWS::Bedrock::GuardrailVersion",
            GuardrailIdentifier=att("Guardrail", "GuardrailArn"), Description=f"LabLock content policy {policy_label}",
        ),
        "ApiLogs": log_group(sub(f"/aws/lambda/{STACK}-api")),
        "TargetLogs": log_group(sub(f"/aws/lambda/{STACK}-tools")),
        "HttpLogs": log_group(sub(f"/aws/apigateway/{STACK}")),
        "Pool": resource(
            "AWS::Cognito::UserPool", UserPoolName=sub(f"{STACK}-accounts"),
            AdminCreateUserConfig={"AllowAdminCreateUserOnly": True},
            UsernameConfiguration={"CaseSensitive": False}, MfaConfiguration="OPTIONAL",
            EnabledMfas=["SOFTWARE_TOKEN_MFA"],
            Policies={"PasswordPolicy": {
                "MinimumLength": 12, "RequireLowercase": True, "RequireUppercase": True,
                "RequireNumbers": True, "RequireSymbols": True, "TemporaryPasswordValidityDays": 1,
            }},
            UserPoolTags=PROJECT_TAGS,
        ),
        "Domain": resource(
            "AWS::Cognito::UserPoolDomain", UserPoolId=ref("Pool"),
            Domain=sub("lablock-${AWS::AccountId}-${AWS::Region}"), ManagedLoginVersion=1,
        ),
        "AppClient": resource(
            "AWS::Cognito::UserPoolClient",
            UserPoolId=ref("Pool"), ClientName="LabLock web", GenerateSecret=False,
            SupportedIdentityProviders=["COGNITO"],
            AllowedOAuthFlowsUserPoolClient=True, AllowedOAuthFlows=["code"],
            AllowedOAuthScopes=["openid"],
            CallbackURLs=[sub("${WebOrigin}/auth/callback")], LogoutURLs=[sub("${WebOrigin}/login")],
            PreventUserExistenceErrors="ENABLED", EnableTokenRevocation=True,
            AccessTokenValidity=15, IdTokenValidity=15, RefreshTokenValidity=24,
            TokenValidityUnits={"AccessToken": "minutes", "IdToken": "minutes", "RefreshToken": "hours"},
            ExplicitAuthFlows=["ALLOW_REFRESH_TOKEN_AUTH"],
        ),
        "PolicyEngine": resource("AWS::BedrockAgentCore::PolicyEngine", Name="LabLockRules", Tags=TAGS),
        "TargetRole": role("lambda.amazonaws.com", [
            *data_permissions(data_kinds, ["bookings", "slots", "approvals", "audit"]),
            lambda_logs("TargetLogs"),
        ]),
        "TargetFunction": lambda_function(
            "infrastructure.target.lambda_handler", target_name, "TargetRole", "TargetLogs",
            {"LABLOCK_TABLE": ref("Data"), "LABLOCK_GATEWAY_ID": ref("Gateway")},
            seconds=8, concurrency=None if shared_lambda_concurrency else 6,
        ),
        "GatewayRole": role(SERVICE, [
            statement("lambda:InvokeFunction",
                      sub(f"{AWS_ARN}:lambda:${{AWS::Region}}:${{AWS::AccountId}}:function:{STACK}-tools")),
            statement("bedrock-agentcore:GetPolicyEngine", ref("PolicyEngine")),
            statement(["bedrock-agentcore:AuthorizeAction", "bedrock-agentcore:PartiallyAuthorizeActions"],
                      [ref("PolicyEngine"), sub(f"{AGENTCORE}:gateway/lablock-*")]),
        ], trust_condition=agent_trust(f"{AGENTCORE}:gateway/lablock-*")),
        "Gateway": resource(
            "AWS::BedrockAgentCore::Gateway", RoleArn=att("GatewayRole"), AuthorizerType="AWS_IAM",
            ProtocolType="MCP", Name="lablock",
            PolicyEngineConfiguration={"Arn": ref("PolicyEngine"), "Mode": "ENFORCE"}, Tags=PROJECT_TAGS,
        ),
        "HarnessRole": role(SERVICE, [
            statement(["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"], model_arns),
            statement("ecr-public:GetAuthorizationToken", "*"),
            statement("sts:GetServiceBearerToken", "*",
                      Condition={"StringEquals": {"sts:AWSServiceName": "ecr-public.amazonaws.com"}}),
            statement("bedrock:ApplyGuardrail", att("Guardrail", "GuardrailArn")),
            statement("bedrock-agentcore:GetWorkloadAccessToken", [
                sub(f"{AGENTCORE}:workload-identity-directory/default"),
                sub(f"{AGENTCORE}:workload-identity-directory/default/workload-identity/harness_LabLock*"),
            ]),
            statement(["logs:CreateLogGroup", "logs:DescribeLogStreams"],
                      sub(f"{LOGS}:log-group:/aws/bedrock-agentcore/runtimes/*LabLock*")),
            statement(["logs:CreateLogStream", "logs:PutLogEvents"],
                      sub(f"{LOGS}:log-group:/aws/bedrock-agentcore/runtimes/*LabLock*:log-stream:*")),
            statement("cloudwatch:PutMetricData", "*",
                      Condition={"StringEquals": {"cloudwatch:namespace": "bedrock-agentcore"}}),
        ], trust_condition=agent_trust(f"{AGENTCORE}:*")),
        "Harness": resource(
            "AWS::BedrockAgentCore::Harness", HarnessName="LabLock",
            ExecutionRoleArn=att("HarnessRole"), Memory={"Disabled": {}}, Environment=harness_environment,
            AllowedTools=["@" + tool["Name"] for tool in tools], Tools=tools,
            SystemPrompt=[{"Text": secured_prompt}], MaxTokens=800, MaxIterations=4, TimeoutSeconds=20, Tags=TAGS,
            Model={"BedrockModelConfig": {**agent_model, "AdditionalParams": {"guardrailConfig": {
                "guardrailIdentifier": att("Guardrail", "GuardrailArn"),
                "guardrailVersion": att("GuardrailVersion", "Version"),
            }}}},
        ),
        "BaselineHarness": resource(
            "AWS::BedrockAgentCore::Harness", HarnessName="LabLockBaseline", ExecutionRoleArn=att("BaselineRole"),
            AllowedTools=["@check_booking_eligibility"], Tools=baseline_tools,
            Memory={"Disabled": {}}, Environment=harness_environment,
            SystemPrompt=[{"Text": baseline_prompt}], MaxTokens=800, MaxIterations=4, TimeoutSeconds=20, Tags=TAGS,
            Model={"BedrockModelConfig": agent_model},
        ),
        "ApiRole": role("lambda.amazonaws.com", [
            *data_permissions([*data_kinds, "identities", "control"],
                              ["users", "certs", "equipment", "approvals", "audit", "control"]),
            lambda_logs("ApiLogs"),
            statement("bedrock-agentcore:InvokeGateway", att("Gateway", "GatewayArn")),
            statement(["bedrock-agentcore:InvokeHarness", "bedrock-agentcore:InvokeAgentRuntime"], [
                att("Harness"), att("BaselineHarness"),
                att("Harness", "Environment.AgentCoreRuntimeEnvironment.AgentRuntimeArn"),
                att("BaselineHarness", "Environment.AgentCoreRuntimeEnvironment.AgentRuntimeArn"),
            ]),
        ], api_role_name),
        "ApiFunction": lambda_function(
            "lablock.api.lambda_handler", api_name, "ApiRole", "ApiLogs", starter,
            seconds=29, concurrency=None if shared_lambda_concurrency else 4,
        ),
        "HttpApi": resource(
            "AWS::ApiGatewayV2::Api", Name=sub(f"{STACK}-http"), ProtocolType="HTTP", Tags=PROJECT_TAGS,
        ),
        "HttpAccess": resource(
            "AWS::Lambda::Permission", Action="lambda:InvokeFunction", FunctionName=ref("ApiFunction"),
            Principal="apigateway.amazonaws.com", SourceAccount=ref("AWS::AccountId"),
            SourceArn=sub(f"{AWS_ARN}:execute-api:${{AWS::Region}}:${{AWS::AccountId}}:${{HttpApi}}/$default/*/api/*"),
        ),
        "Jwt": resource(
            "AWS::ApiGatewayV2::Authorizer", ApiId=ref("HttpApi"), Name="LabLockCognito",
            AuthorizerType="JWT", IdentitySource=["$request.header.Authorization"],
            JwtConfiguration={
                "Audience": [ref("AppClient")],
                "Issuer": sub("https://cognito-idp.${AWS::Region}.${AWS::URLSuffix}/${Pool}"),
            },
        ),
        "Integration": resource(
            "AWS::ApiGatewayV2::Integration", ApiId=ref("HttpApi"), IntegrationType="AWS_PROXY",
            IntegrationUri=att("ApiFunction"), PayloadFormatVersion="2.0", TimeoutInMillis=29000,
        ),
        "HttpStage": resource(
            "AWS::ApiGatewayV2::Stage", ApiId=ref("HttpApi"), StageName="$default", AutoDeploy=True,
            DefaultRouteSettings={"ThrottlingBurstLimit": 10, "ThrottlingRateLimit": 5},
            AccessLogSettings={"DestinationArn": att("HttpLogs"), "Format": json.dumps({
                "requestId": "$context.requestId", "method": "$context.httpMethod",
                "route": "$context.routeKey", "status": "$context.status",
                "latency": "$context.responseLatency", "responseBytes": "$context.responseLength",
            }, separators=(",", ":"))},
            Tags=PROJECT_TAGS,
        ),
    }
    role_props = res["HarnessRole"]["Properties"]
    baseline_permissions = [
        entry for entry in role_props["Policies"][0]["PolicyDocument"]["Statement"]
        if entry["Action"] != "bedrock:ApplyGuardrail"
    ]
    res["BaselineRole"] = role(SERVICE, baseline_permissions, trust_condition=agent_trust(f"{AGENTCORE}:*"))
    add_gateway_policy(res)
    for name, route, public in (
        ("Health", "GET /api/health", True),
        ("Policies", "GET /api/policies", True),
        ("Metrics", "GET /api/metrics", True),
        ("Session", "GET /api/session", False),
        ("Tools", "POST /api/tools/{name}", False),
        ("Human", "POST /api/human/{name}", False),
        ("Chat", "POST /api/chat", False),
        ("Lab", "POST /api/lab", False),
    ):
        authorization = {"AuthorizationType": "NONE"} if public else {
            "AuthorizationType": "JWT", "AuthorizerId": ref("Jwt"), "AuthorizationScopes": ["openid"],
        }
        res[name + "Route"] = resource(
            "AWS::ApiGatewayV2::Route", ApiId=ref("HttpApi"), RouteKey=route,
            Target=sub("integrations/${Integration}"), **authorization,
        )
    return {
        "AWSTemplateFormatVersion": CF_VERSION,
        "Description": "LabLock managed agent and synthetic makerspace",
        "Parameters": {name: {"Type": "String"} for name in ("ArtifactBucket", "ArtifactKey", "WebOrigin")},
        "Resources": res,
        "Outputs": {
            "ApiOrigin": output(att("HttpApi", "ApiEndpoint")),
            "CognitoDomain": output(sub("https://${Domain}.auth.${AWS::Region}.amazoncognito.com")),
            "CognitoPool": output(ref("Pool")),
            "CognitoClientId": output(ref("AppClient")),
            "DataTable": output(ref("Data")),
            "HarnessArn": output(att("Harness")),
            "BaselineHarnessArn": output(att("BaselineHarness")),
            "GatewayArn": output(att("Gateway", "GatewayArn")),
            "GatewayUrl": output(att("Gateway", "GatewayUrl")),
        },
    }


def add_gateway_policy(res):
    gateway_tools_config = [
        {
            "Name": tool["name"], "Description": tool["description"],
            "InputSchema": gateway_schema(tool["inputSchema"]),
            **({"OutputSchema": gateway_schema(tool["outputSchema"])} if "outputSchema" in tool else {}),
        }
        for tool in tool_schema()
    ]
    res["GatewayTarget"] = resource(
        "AWS::BedrockAgentCore::GatewayTarget", GatewayIdentifier=ref("Gateway"), Name=TARGET_NAME,
        CredentialProviderConfigurations=[{"CredentialProviderType": "GATEWAY_IAM_ROLE"}],
        TargetConfiguration={"Mcp": {"Lambda": {
            "LambdaArn": att("TargetFunction"), "ToolSchema": {"InlinePayload": gateway_tools_config},
        }}},
    )
    api_role = f"{AWS_ARN}:sts::${{AWS::AccountId}}:assumed-role/{STACK}-${{AWS::Region}}-api"
    actions = ",\n        ".join(
        f"AgentCore::Action::{json.dumps(TARGET_NAME + '___' + tool['Name'])}"
        for tool in sorted(gateway_tools_config, key=lambda entry: entry["Name"])
    )
    cedar = (
        (ROOT / "policies/cedar/student-tools.cedar").read_text()
        .replace("@PRINCIPAL@", json.dumps(api_role))
        .replace("@GATEWAY@", json.dumps("${Gateway.GatewayArn}"))
        .replace("@ACTIONS@", actions)
    )
    res["StudentToolsPolicy"] = resource(
        "AWS::BedrockAgentCore::Policy",
        PolicyEngineId=att("PolicyEngine", "PolicyEngineId"), Name="LabLockStudentTools",
        EnforcementMode="ACTIVE", ValidationMode="FAIL_ON_ANY_FINDINGS",
        Definition={"Cedar": {"Statement": sub(cedar)}},
    )
    res["StudentToolsPolicy"]["DependsOn"] = ["GatewayTarget", "ApiRole"]
