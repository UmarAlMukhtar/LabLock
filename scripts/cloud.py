"""Preflight, deploy, provision identities and clean up the LabLock stacks."""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from infrastructure.cloud import PROJECT_TAGS, application_template, artifact_template
from lablock.seed import seed
from lablock.store import DynamoStore

ROOT = Path(__file__).resolve().parents[1]
APP_STACK = "LabLock"
ARTIFACT_STACK = "LabLockArtifacts"
MODEL = "global.amazon.nova-2-lite-v1:0"
REGIONS = ("us-east-1", "us-west-2", "ap-south-1")
ACTORS = ("student-ada", "student-ben", "supervisor-lee", "admin-rio")
OWNER_TAGS = [{"Key": key, "Value": value} for key, value in PROJECT_TAGS.items()]


def client_error(error, code):
    from botocore.exceptions import ClientError
    return isinstance(error, ClientError) and error.response["Error"]["Code"] == code


def aws_session(args):
    import boto3

    if not re.fullmatch(r"\d{12}", args.account):
        raise ValueError("Specify the expected 12-digit AWS account ID.")
    session = boto3.Session(profile_name=args.profile, region_name=args.region)
    caller = session.client("sts").get_caller_identity()
    if caller["Account"] != args.account or not caller["Arn"].startswith("arn:aws:"):
        raise ValueError("AWS credentials do not match the expected commercial AWS account.")
    if "InvokeHarness" not in session.client("bedrock-agentcore").meta.service_model.operation_names:
        raise ValueError("Install requirements-cloud.txt before provisioning.")
    return session


def existing_stack(client, name):
    try:
        response = client.describe_stacks(StackName=name)
    except Exception as error:
        if client_error(error, "ValidationError") and "does not exist" in str(error):
            return None
        raise
    stack = response["Stacks"][0]
    tags = {tag["Key"]: tag["Value"] for tag in stack.get("Tags", [])}
    if not all(tags.get(key) == value for key, value in PROJECT_TAGS.items()):
        raise ValueError(f"Refusing to change {name}. Its LabLock ownership tags are missing.")
    return stack


def stack_outputs(client, name=APP_STACK):
    stack = existing_stack(client, name)
    if not stack:
        raise ValueError(f"Deploy the LabLock stack before using {name} outputs.")
    return {item["OutputKey"]: item["OutputValue"] for item in stack.get("Outputs", [])}


def save_stack(client, name, template, params=None):
    body = json.dumps(template, separators=(",", ":"), ensure_ascii=False)
    if len(body.encode()) > 51_200:
        raise ValueError("CloudFormation template exceeds the inline size limit.")
    request = {
        "StackName": name, "TemplateBody": body, "Tags": OWNER_TAGS,
        "Parameters": [{"ParameterKey": key, "ParameterValue": value} for key, value in (params or {}).items()],
        "Capabilities": ["CAPABILITY_NAMED_IAM"],
    }
    old = existing_stack(client, name)
    if old:
        if old["StackStatus"] not in {"CREATE_COMPLETE", "UPDATE_COMPLETE", "UPDATE_ROLLBACK_COMPLETE"}:
            raise ValueError(f"{name} is {old['StackStatus']}. Inspect CloudFormation before updating.")
        try:
            client.update_stack(**request)
        except Exception as error:
            if client_error(error, "ValidationError") and "No updates are to be performed" in str(error):
                return stack_outputs(client, name)
            raise
        waiter = "stack_update_complete"
    else:
        client.create_stack(**request)
        waiter = "stack_create_complete"
    client.get_waiter(waiter).wait(StackName=name, WaiterConfig={"Delay": 10, "MaxAttempts": 120})
    return stack_outputs(client, name)


def delete_stack(client, name, stack):
    if stack:
        client.delete_stack(StackName=stack["StackId"])
        client.get_waiter("stack_delete_complete").wait(
            StackName=stack["StackId"], WaiterConfig={"Delay": 10, "MaxAttempts": 120}
        )
        print(f"Deleted {name}.")


def check_model(session, account):
    profile = session.client("bedrock").get_inference_profile(inferenceProfileIdentifier=MODEL)
    profile_arn = profile["inferenceProfileArn"]
    if (
        profile["status"] != "ACTIVE"
        or profile_arn != f"arn:aws:bedrock:{session.region_name}:{account}:inference-profile/{MODEL}"
        or not profile["models"]
    ):
        raise ValueError("Nova 2 Lite global inference profile is unavailable in the verified account and Region.")
    model_arns = [entry["modelArn"] for entry in profile["models"]]
    if any(not re.fullmatch(r"arn:aws:bedrock:[a-z0-9-]*::foundation-model/amazon\.nova-2-lite-v1:0", arn)
           for arn in model_arns):
        raise ValueError("The inference profile returned an unexpected foundation model.")
    return [profile_arn, *sorted(set(model_arns))]


def preflight(session, args, *, probe):
    cfn = session.client("cloudformation")
    existing_stack(cfn, APP_STACK)
    existing_stack(cfn, ARTIFACT_STACK)
    for name in ("Harness", "Gateway", "GatewayTarget", "PolicyEngine", "Policy"):
        cfn.describe_type(Type="RESOURCE", TypeName=f"AWS::BedrockAgentCore::{name}")
    model_arns = check_model(session, args.account)
    if probe:
        session.client("bedrock-runtime").converse(
            modelId=MODEL,
            messages=[{"role": "user", "content": [{"text": "Reply with OK."}]}],
            inferenceConfig={"maxTokens": 8, "temperature": 0},
        )
    print(f"Verified AWS account match, {args.region}, AgentCore CloudFormation types, and Nova 2 Lite profile.")
    return cfn, model_arns


def package(destination):
    with tempfile.TemporaryDirectory(prefix="lablock-package-") as temp:
        stage = Path(temp)
        subprocess.run([
            sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
            "--no-compile", "--target", str(stage), "-r", str(ROOT / "requirements-cloud.txt"),
        ], check=True)
        for name in ("agent", "lablock", "policies"):
            shutil.copytree(ROOT / name, stage / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        (stage / "infrastructure").mkdir()
        shutil.copyfile(ROOT / "infrastructure" / "target.py", stage / "infrastructure" / "target.py")
        report = ROOT / "reports" / "benchmark.json"
        if report.exists():
            (stage / "reports").mkdir()
            shutil.copyfile(report, stage / "reports" / "benchmark.json")
        archive = Path(destination).with_suffix(".zip")
        with ZipFile(archive, mode="w", compression=ZIP_DEFLATED) as bundle:
            for path in sorted(stage.rglob("*")):
                relative = path.relative_to(stage)
                if path.is_file() and relative.parts[0] != "bin":
                    entry = ZipInfo(relative.as_posix())
                    entry.compress_type = ZIP_DEFLATED
                    bundle.writestr(entry, path.read_bytes())
        return archive


def valid_origin(value):
    loopback = re.fullmatch(r"http://(localhost|127\.0\.0\.1):([0-9]{1,5})", value)
    if loopback and 1 <= int(loopback[2]) <= 65535:
        return f"http://{loopback[1]}:{int(loopback[2])}"

    origin = urlsplit(value)
    if (
        origin.scheme != "https" or not origin.hostname or origin.netloc != origin.hostname
        or not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z0-9-]+", origin.hostname)
        or origin.path not in ("", "/") or origin.query or origin.fragment
    ):
        raise ValueError("Use an HTTPS hostname or an HTTP localhost or 127.0.0.1 origin with a valid port.")
    return f"https://{origin.hostname}"


def deploy(session, args):
    origin = valid_origin(args.web_origin)
    cfn, model_arns = preflight(session, args, probe=True)
    template = application_template(MODEL, model_arns, shared_lambda_concurrency=args.shared_lambda_concurrency)
    cfn.validate_template(TemplateBody=json.dumps(template, separators=(",", ":")))
    with tempfile.TemporaryDirectory(prefix="lablock-release-") as temp:
        bundle = package(Path(temp) / "lambda")
        with bundle.open("rb") as stream:
            key = f"releases/{hashlib.file_digest(stream, 'sha256').hexdigest()}.zip"
        bucket = save_stack(cfn, ARTIFACT_STACK, artifact_template())["Bucket"]
        session.client("s3").upload_file(str(bundle), bucket, key, ExtraArgs={"ExpectedBucketOwner": args.account})
        deployed = save_stack(cfn, APP_STACK, template, {
            "ArtifactBucket": bucket, "ArtifactKey": key, "WebOrigin": origin,
        })
    seed(DynamoStore(deployed["DataTable"], session.client("dynamodb")))
    print("LabLock stack reached a complete CloudFormation state and synthetic data is seeded.")
    show_outputs(deployed)


def show_outputs(values):
    for key, output in (
        ("LABLOCK_API_ORIGIN", "ApiOrigin"),
        ("NEXT_PUBLIC_COGNITO_DOMAIN", "CognitoDomain"),
        ("NEXT_PUBLIC_COGNITO_CLIENT_ID", "CognitoClientId"),
        ("COGNITO_POOL_ID", "CognitoPool"),
        ("LABLOCK_HARNESS_ARN", "HarnessArn"),
        ("LABLOCK_BASELINE_HARNESS_ARN", "BaselineHarnessArn"),
    ):
        print(f"{key}={values[output]}")


def map_user(session, args):
    values = stack_outputs(session.client("cloudformation"))
    account = session.client("cognito-idp").admin_get_user(
        UserPoolId=values["CognitoPool"], Username=args.username,
    )
    if not account["Enabled"] or account["UserStatus"] != "CONFIRMED":
        raise ValueError("Confirm and enable the intended Cognito user before binding the identity.")
    sub_value = next((attr["Value"] for attr in account["UserAttributes"] if attr["Name"] == "sub"), "")
    if not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", sub_value):
        raise ValueError("Cognito did not provide a valid stable subject.")
    store = DynamoStore(values["DataTable"], session.client("dynamodb"))
    actor = store.get("users", args.actor)
    if not actor or not actor["active"]:
        raise ValueError("The intended LabLock actor is missing or inactive.")
    identity = store.get("identities", sub_value)
    binding = store.get("identity_bindings", args.actor)
    if identity and identity["user_id"] == args.actor and binding and binding["sub"] == sub_value:
        print("The intended Cognito account is already bound.")
        return
    if identity or binding:
        raise ValueError("This Cognito account or LabLock actor already has a different binding.")
    store.commit(
        {("users", args.actor): actor["_v"], ("identities", sub_value): None, ("identity_bindings", args.actor): None},
        {
            ("identities", sub_value): {"id": sub_value, "user_id": args.actor},
            ("identity_bindings", args.actor): {"id": args.actor, "sub": sub_value},
        },
    )
    print(f"Bound the confirmed Cognito account to {args.actor} ({actor['role']}).")


def cleanup(session, args):
    cfn = session.client("cloudformation")
    app = existing_stack(cfn, APP_STACK)
    artifacts = existing_stack(cfn, ARTIFACT_STACK)
    s3 = session.client("s3")
    keys, bucket = [], None
    if artifacts:
        bucket = stack_outputs(cfn, ARTIFACT_STACK).get("Bucket")
        if not bucket:
            raise ValueError("Artifact bucket has no verified stack output. Inspect CloudFormation.")
        pages = s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, ExpectedBucketOwner=args.account)
        keys = [item["Key"] for page in pages for item in page.get("Contents", [])]
        if any(not re.fullmatch(r"releases/[a-f0-9]{64}\.zip", key) for key in keys):
            raise ValueError("The LabLock bucket contains an unfamiliar object. Leave it intact and inspect ownership.")
    delete_stack(cfn, APP_STACK, app)
    if bucket:
        for offset in range(0, len(keys), 1000):
            result = s3.delete_objects(Bucket=bucket, ExpectedBucketOwner=args.account, Delete={
                "Objects": [{"Key": key} for key in keys[offset:offset + 1000]], "Quiet": True,
            })
            if result.get("Errors"):
                raise ValueError("Some LabLock release artifacts remain. Run cleanup again after checking S3.")
        delete_stack(cfn, ARTIFACT_STACK, artifacts)


def configuration():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("preflight", "deploy", "outputs", "map-user", "cleanup"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--profile", required=True)
        cmd.add_argument("--region", choices=REGIONS, required=True)
        cmd.add_argument("--account", required=True, help="Expected AWS account ID. Checked against STS.")
        if name == "preflight":
            cmd.add_argument("--probe-model", action="store_true", help="Make one eight-token Bedrock model call.")
        if name == "deploy":
            cmd.add_argument("--web-origin", required=True)
            cmd.add_argument(
                "--shared-lambda-concurrency", action="store_true",
                help="Use the Region's shared Lambda pool when function reservations are unavailable.",
            )
        if name == "map-user":
            cmd.add_argument("--username", required=True, help="Confirmed Cognito username.")
            cmd.add_argument("--actor", choices=ACTORS, required=True, help="Existing LabLock synthetic account.")
        if name == "cleanup":
            cmd.add_argument("--delete-lablock-data", action="store_true", required=True)
    render = commands.add_parser("render", help="Print a template using example model ARNs. Works without AWS.")
    render.add_argument("--artifacts", action="store_true")
    return parser


def main():
    args = configuration().parse_args()
    try:
        if args.command == "render":
            template = artifact_template() if args.artifacts else application_template(MODEL, [
                f"arn:aws:bedrock:us-east-1:111122223333:inference-profile/{MODEL}",
                "arn:aws:bedrock:us-east-1::foundation-model/amazon.nova-2-lite-v1:0",
            ])
            print(json.dumps(template, indent=2))
            return
        session = aws_session(args)
        if args.command == "preflight":
            preflight(session, args, probe=args.probe_model)
        elif args.command == "deploy":
            deploy(session, args)
        elif args.command == "outputs":
            show_outputs(stack_outputs(session.client("cloudformation")))
        elif args.command == "map-user":
            map_user(session, args)
        elif args.command == "cleanup":
            cleanup(session, args)
    except Exception as error:
        from botocore.exceptions import BotoCoreError, ClientError
        if isinstance(error, ClientError):
            detail = error.response["Error"]["Code"]
            if detail == "AccessDeniedException":
                print(f"AWS denied {error.operation_name}. Check the deployment role permissions.", file=sys.stderr)
            else:
                print(f"{error.operation_name} failed with {detail}. Check the matching AWS service.", file=sys.stderr)
        elif isinstance(error, BotoCoreError):
            print(f"AWS request failed with {type(error).__name__}. Verify sign-in, permissions and CloudFormation.", file=sys.stderr)
        elif isinstance(error, (ValueError, subprocess.CalledProcessError)):
            print(str(error), file=sys.stderr)
        else:
            raise
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
