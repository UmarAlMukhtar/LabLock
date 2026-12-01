"""Exercise authenticated API routing using synthetic identities and isolated storage."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lablock import api
from lablock.auth import DEMO_USERS, LocalSessions
from lablock.store import SQLiteStore


class CloudIdentityTests(unittest.TestCase):
    def event(self, subject=None):
        context = {"http": {"method": "POST", "path": "/api/tools/get_my_bookings"}}
        if subject is not None:
            context["authorizer"] = {"jwt": {"claims": {"sub": subject}}}
        return {"requestContext": context, "headers": {"Content-Type": "application/json"}, "body": "{}"}

    def test_without_verified_authorizer_context_cannot_reach_store(self):
        event = self.event()
        event["headers"]["Authorization"] = "Bearer synthetic-token"
        with patch("lablock.api.DynamoStore") as constructor:
            result = api.lambda_handler(event, None)
        constructor.assert_not_called()
        self.assertEqual(result["statusCode"], 401)

    def test_verified_subject_maps_to_internal_identity(self):
        with patch.dict("os.environ", {"LABLOCK_TABLE": "fixture-table"}), patch("lablock.api.DynamoStore") as constructor, \
                patch("lablock.api._tool", return_value={"ok": True}) as tool:
            store = constructor.return_value
            store.get.side_effect = [{"user_id": "student-ada"}, {
                "id": "student-ada", "role": "student", "name": "Ada", "active": True,
            }]
            result = api.lambda_handler(self.event("cognito-subject"), None)
        constructor.assert_called_once_with("fixture-table")
        self.assertEqual([call.args for call in store.get.call_args_list], [("identities", "cognito-subject"), ("users", "student-ada")])
        tool.assert_called_once_with(store, "aws", "student-ada", "get_my_bookings", {})
        self.assertEqual(result["statusCode"], 200)
        self.assertEqual(json.loads(result["body"]), {"ok": True})

    def test_identity_store_failure_stops_dispatch(self):
        with patch.dict("os.environ", {"LABLOCK_TABLE": "fixture-table"}), patch("lablock.api.DynamoStore") as constructor, \
                patch("lablock.api.dispatch") as dispatch:
            constructor.return_value.get.side_effect = OSError
            result = api.lambda_handler(self.event("cognito-subject"), None)
        dispatch.assert_not_called()
        self.assertEqual(result["statusCode"], 503)

    def test_unmapped_subject_stops_dispatch(self):
        with patch.dict("os.environ", {"LABLOCK_TABLE": "fixture-table"}), patch("lablock.api.DynamoStore") as constructor, \
                patch("lablock.api.dispatch") as dispatch:
            constructor.return_value.get.return_value = None
            result = api.lambda_handler(self.event("cognito-subject"), None)
        dispatch.assert_not_called()
        self.assertEqual(result["statusCode"], 403)


class LocalSessionTests(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = directory / "credentials.json"
        self.credentials = {user: f"private-fixture-password-for-{user}" for user in DEMO_USERS}
        self.path.touch(mode=0o600)
        self.path.write_text(json.dumps(self.credentials), encoding="utf-8")
        self.sessions = LocalSessions(self.path)
        self.store = SQLiteStore(directory / "workspace.sqlite3")
        key = ("users", "student-ada")
        self.store.commit({key: None}, {key: {"id": key[1], "role": "student", "name": "Ada", "active": True}})

    def dispatch(self, method, path, body=None, cookie=None):
        return api.dispatch(method, path, body or {}, self.store, sessions=self.sessions, headers={"cookie": cookie})

    def login(self):
        return self.dispatch("POST", "/api/login", {"username": "student-ada", "password": self.credentials["student-ada"]})

    def test_login_logout_rotates_and_invalidates_session(self):
        status, body, headers = self.login()
        self.assertEqual(status, 200)
        self.assertEqual(body["user"]["id"], "student-ada")
        cookie = headers["Set-Cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        self.assertIn("Path=/api", cookie)
        token = cookie.split(";", 1)[0]
        reauthenticate = self.dispatch("POST", "/api/login", {
            "username": "student-ada", "password": self.credentials["student-ada"],
        }, token)
        rotated = reauthenticate[2]["Set-Cookie"].split(";", 1)[0]
        self.assertNotEqual(token, rotated)
        self.assertIsNone(self.dispatch("GET", "/api/session", cookie=token)[1]["user"])
        self.assertEqual(self.dispatch("GET", "/api/session", cookie=rotated)[1]["user"]["id"], "student-ada")
        self.assertIn("Max-Age=0", self.dispatch("POST", "/api/logout", cookie=rotated)[2]["Set-Cookie"])
        self.assertEqual(self.dispatch("POST", "/api/tools/get_my_bookings", cookie=rotated)[0], 401)

    def test_incorrect_password_produces_no_cookie(self):
        status, _, headers = self.dispatch("POST", "/api/login", {"username": "student-ada", "password": "incorrect"})
        self.assertEqual(status, 401)
        self.assertNotIn("Set-Cookie", headers)

    def test_credentials_must_be_owner_only(self):
        self.path.chmod(0o644)
        with self.assertRaises(PermissionError):
            LocalSessions(self.path)

    def test_local_session_cannot_reach_aws_chat_or_admin_lab(self):
        cookie = self.login()[2]["Set-Cookie"].split(";", 1)[0]
        with patch("agent.runtime.chat") as chat:
            self.assertEqual(self.dispatch("POST", "/api/chat", {"text": "Browse equipment"}, cookie)[0], 503)
        chat.assert_not_called()
        self.assertEqual(self.dispatch("POST", "/api/lab", {"scenario": "list"}, cookie)[0], 403)

    def test_local_session_respects_user_deactivation(self):
        cookie = self.login()[2]["Set-Cookie"].split(";", 1)[0]
        key = ("users", "student-ada")
        user = self.store.get(*key)
        self.store.commit({key: user["_v"]}, {key: {**user, "active": False}})
        self.assertEqual(self.dispatch("POST", "/api/tools/get_my_bookings", cookie=cookie)[0], 401)
