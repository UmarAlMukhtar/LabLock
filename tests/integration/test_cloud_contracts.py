"""Validate AWS request shapes and fail-closed handoffs without network access."""

import hashlib
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import UUID

from agent import gateway, runtime
from lablock.contracts import TOOLS

try:
    from botocore.exceptions import ClientError
    from botocore.session import Session
    from botocore.validate import validate_parameters
except ImportError:
    Session = None

HARNESS = "arn:aws:bedrock-agentcore:us-east-1:111122223333:harness/LabLock-abcdef1234"
GATEWAY = "arn:aws:bedrock-agentcore:us-east-1:111122223333:gateway/lablock-abcdef1234"
ROLE = "arn:aws:iam::111122223333:role/service-role/LabLockApi"


class EventStream(list):
    def close(self):
        self.closed = True


class GatewayContractTests(unittest.TestCase):
    def test_target_requires_private_gateway_context(self):
        from infrastructure.target import lambda_handler

        with patch("infrastructure.target.get_store") as get_store:
            with self.assertRaises(PermissionError):
                lambda_handler({"actor_id": "student-ada"}, SimpleNamespace())
            get_store.assert_not_called()

    def test_actor_is_bound_to_gateway_arguments(self):
        receipt = {"ok": True, "data": [], "code": "OK", "message": "Listed.", "trace": [], "audit_id": "one"}
        with patch("agent.gateway._call", return_value=(
            {"structuredContent": {"receipt": json.dumps(receipt)}}, None,
        )) as call:
            self.assertEqual(gateway.execute("student-ada", "list_equipment", {}), receipt)
        self.assertEqual(call.call_args.args, ("tools/call", {
            "name": "lablock___list_equipment", "arguments": {"actor_id": "student-ada"},
        }))

    def test_unavailable_gateway_returns_a_denial_receipt(self):
        with patch("agent.gateway._call", side_effect=OSError), patch("lablock.store.get_store", side_effect=OSError):
            result = gateway.execute("student-ada", "list_equipment", {})
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "R14")
        self.assertIsNone(result["data"])

    def test_cedar_binds_one_role_resource_and_exact_inventory(self):
        policy = gateway.cedar_policy(GATEWAY, ROLE)
        self.assertIn('AgentCore::IamEntity::"arn:aws:sts::111122223333:assumed-role/LabLockApi"', policy)
        self.assertIn(f'AgentCore::Gateway::"{GATEWAY}"', policy)
        self.assertCountEqual(
            [line.split('"')[1] for line in policy.splitlines() if "AgentCore::Action::" in line],
            ["lablock___" + name for name in TOOLS],
        )


@unittest.skipIf(Session is None, "Install requirements-cloud.txt for SDK contract checks")
class ManagedHarnessContractTests(unittest.TestCase):
    def setUp(self):
        session = Session()
        data = session.get_service_model("bedrock-agentcore")
        control = session.get_service_model("bedrock-agentcore-control")
        self.invoke_shape = data.operation_model("InvokeHarness").input_shape
        self.create_shape = control.operation_model("CreateHarness").input_shape
        self.target_shape = control.operation_model("CreateGatewayTarget").input_shape

    def test_harness_declares_only_expected_inline_tools(self):
        tools = runtime.inline_tools()
        self.assertCountEqual([tool["name"] for tool in tools], TOOLS)
        self.assertTrue(all(tool["type"] == "inline_function" for tool in tools))
        self.assertTrue(all("actor_id" not in tool["config"]["inlineFunction"]["inputSchema"]["properties"] for tool in tools))
        validate_parameters({"harnessName": "LabLock", "executionRoleArn": ROLE,
                             "tools": tools, "allowedTools": [f"@{name}" for name in TOOLS]}, self.create_shape)

    def test_gateway_target_declaration_requires_bound_actor_for_each_tool(self):
        tools = gateway.tool_schema()
        self.assertCountEqual([tool["name"] for tool in tools], TOOLS)
        self.assertTrue(all("actor_id" in tool["inputSchema"]["required"] for tool in tools))
        validate_parameters({
            "gatewayIdentifier": "lablock-abcdef1234",
            "name": "lablock",
            "targetConfiguration": {"mcp": {"lambda": {
                "lambdaArn": "arn:aws:lambda:us-east-1:111122223333:function:LabLockTarget",
                "toolSchema": {"inlinePayload": tools},
            }}},
            "credentialProviderConfigurations": [{"credentialProviderType": "GATEWAY_IAM_ROLE"}],
        }, self.target_shape)

    def test_inline_write_returns_verified_receipt_and_pins_session(self):
        args = {"equipment_id": "printer-a1", "start": "2027-01-02T14:00:00+00:00", "end": "2027-01-02T15:00:00+00:00"}
        tool = EventStream([
            {"contentBlockStart": {"contentBlockIndex": 0, "start": {"toolUse": {"name": "create_booking", "toolUseId": "one"}}}},
            {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"toolUse": {"input": json.dumps(args)}}}},
            {"messageStop": {"stopReason": "tool_use"}},
            {"metadata": {"usage": {"inputTokens": 10}}},
        ])
        completion = EventStream([
            {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"text": "An inferred booking reference"}}},
            {"messageStop": {"stopReason": "end_turn"}},
            {"metadata": {"usage": {"inputTokens": 8}}},
        ])
        client = Mock()
        client.invoke_harness.side_effect = [{"stream": tool}, {"stream": completion}]
        execute = Mock(return_value={"ok": True, "code": "OK", "message": "Booking verified.", "data": {"id": "actual"}})
        prompt = "Reserve the printer from 14:00 to 15:00 UTC."
        with patch("boto3.client", return_value=client), patch("agent.runtime.monotonic", return_value=100.0):
            result = runtime.chat(prompt, "student-ada", execute, harness_arn=HARNESS)
        execute.assert_called_once_with("create_booking", args)
        first, second = [call.kwargs for call in client.invoke_harness.call_args_list]
        for request in (first, second):
            validate_parameters(request, self.invoke_shape)
            self.assertEqual(request["harnessArn"], HARNESS)
            self.assertEqual(request["runtimeUserId"], hashlib.sha256(b"student-ada").hexdigest())
            self.assertFalse(request.keys() & {"model", "tools", "systemPrompt", "skills", "allowedTools"})
        self.assertEqual(UUID(first["runtimeSessionId"]).version, 4)
        self.assertEqual(second["runtimeSessionId"], first["runtimeSessionId"])
        self.assertEqual(first["messages"][0]["content"][-1], {"text": prompt})
        reply = second["messages"][0]["content"][0]["toolResult"]
        self.assertEqual(reply["toolUseId"], "one")
        self.assertEqual(json.loads(reply["content"][0]["text"])["data"], {"id": "actual"})
        self.assertEqual(result["text"], "Booking verified.")
        self.assertEqual(result["usage"]["inputTokens"], 18)
        self.assertTrue(tool.closed and completion.closed)

    def test_service_failure_never_invokes_local_tools(self):
        client = Mock()
        client.invoke_harness.side_effect = ClientError({"Error": {"Code": "ServiceUnavailableException"}}, "InvokeHarness")
        execute = Mock()
        with patch("boto3.client", return_value=client), patch.dict(os.environ, {"LABLOCK_HARNESS_ARN": HARNESS}):
            with self.assertRaises(runtime.HarnessUnavailable):
                runtime.chat("Browse the equipment.", "student-ada", execute)
        execute.assert_not_called()
        client.close.assert_called_once()
