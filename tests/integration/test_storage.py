"""Check atomicity on SQLite and the independent AWS SDK contract offline."""

import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from lablock.store import Conflict, DynamoStore, SQLiteStore

try:
    from botocore.exceptions import ClientError
    from botocore.session import Session
    from botocore.stub import ANY, Stubber
except ImportError:
    Session = None


class SQLiteStorageTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.store = SQLiteStore(Path(directory) / "records.sqlite3")

    def test_failed_read_precondition_rolls_back_booking_and_audit(self):
        equipment = ("equipment", "printer")
        booking = ("bookings", "new")
        audit = ("audit", "receipt")
        self.store.commit({equipment: None}, {equipment: {"id": "printer", "status": "available"}})
        initial = self.store.get(*equipment)
        self.store.commit({equipment: initial["_v"]}, {equipment: {"id": "printer", "status": "maintenance"}})
        with self.assertRaises(Conflict):
            self.store.commit({equipment: initial["_v"], booking: None, audit: None}, {
                booking: {"id": "new"}, audit: {"id": "receipt"},
            })
        self.assertIsNone(self.store.get(*booking))
        self.assertIsNone(self.store.get(*audit))

    def test_concurrent_slot_writers_create_one_booking_and_one_audit(self):
        barrier = Barrier(2)
        slot = ("slots", "printer-1400")

        def reserve(actor):
            booking = ("bookings", actor)
            audit = ("audit", actor)
            barrier.wait(timeout=5)
            try:
                self.store.commit({slot: None, booking: None, audit: None}, {
                    slot: {"id": slot[1], "booking_id": actor},
                    booking: {"id": actor}, audit: {"id": actor},
                })
            except Conflict:
                return None
            return actor

        with ThreadPoolExecutor(max_workers=2) as workers:
            winners = [actor for actor in workers.map(reserve, ("one", "two")) if actor]
        self.assertEqual(len(winners), 1)
        self.assertEqual(self.store.get(*slot)["booking_id"], winners[0])
        self.assertEqual([row["id"] for row in self.store.list("bookings")], winners)
        self.assertEqual([row["id"] for row in self.store.list("audit")], winners)

    def test_unconditional_write_is_rejected(self):
        key = ("approvals", "new")
        with self.assertRaises(ValueError):
            self.store.commit({}, {key: {"id": "new"}})
        self.assertIsNone(self.store.get(*key))


@unittest.skipIf(Session is None, "Install requirements-cloud.txt for SDK contract checks")
class DynamoStorageTests(unittest.TestCase):
    def setUp(self):
        self.client = Session().create_client(
            "dynamodb", region_name="us-east-1", aws_access_key_id="unit-test", aws_secret_access_key="unit-test"
        )
        self.addCleanup(self.client.close)
        self.stub = self.enterContext(Stubber(self.client))
        self.addCleanup(self.stub.assert_no_pending_responses)
        self.store = DynamoStore("LabLockFixtures", client=self.client)

    def test_conditional_reservation_and_receipt_use_one_transaction(self):
        table = self.store.table_name
        def put(kind, key, data):
            return {"Put": {"TableName": table, "ConditionExpression": "attribute_not_exists(pk)", "Item": {
                "pk": {"S": kind}, "sk": {"S": key}, "v": {"N": "42"},
                "payload": {"S": json.dumps(data, separators=(",", ":"))},
            }}}
        self.stub.add_response("transact_write_items", {}, {"ClientRequestToken": ANY, "TransactItems": [
            {"ConditionCheck": {
                "TableName": table, "Key": {"pk": {"S": "certs"}, "sk": {"S": "student#training"}},
                "ConditionExpression": "#version = :version", "ExpressionAttributeNames": {"#version": "v"},
                "ExpressionAttributeValues": {":version": {"N": "31"}},
            }},
            put("slots", "slot-1", {"booking_id": "booking-1"}),
            put("audit", "receipt-1", {"ok": True}),
        ]})
        with patch("lablock.store.secrets.randbelow", return_value=41):
            self.store.commit(
                {("certs", "student#training"): 31, ("slots", "slot-1"): None, ("audit", "receipt-1"): None},
                {("slots", "slot-1"): {"id": "slot-1", "booking_id": "booking-1"},
                 ("audit", "receipt-1"): {"id": "receipt-1", "ok": True}},
            )

    def test_distinguishes_conflict_from_service_failure(self):
        key = ("slots", "slot-1")
        self.stub.add_client_error("transact_write_items", "TransactionCanceledException", modeled_fields={
            "CancellationReasons": [{"Code": "ConditionalCheckFailed"}],
        })
        self.stub.add_client_error("transact_write_items", "InternalServerError", http_status_code=500)
        with self.assertRaises(Conflict):
            self.store.commit({key: None}, {key: {"id": key[1]}})
        with self.assertRaises(ClientError):
            self.store.commit({key: None}, {key: {"id": key[1]}})

    def test_query_reads_all_pages_consistently(self):
        request = {"TableName": self.store.table_name, "KeyConditionExpression": "pk = :kind",
                   "ExpressionAttributeValues": {":kind": {"S": "equipment"}}, "ConsistentRead": True}
        cursor = {"pk": {"S": "equipment"}, "sk": {"S": "first"}}
        self.stub.add_response("query", {
            "Items": [{**cursor, "v": {"N": "32"}, "payload": {"S": "{}"}}], "LastEvaluatedKey": cursor,
        }, request)
        self.stub.add_response("query", {
            "Items": [{**cursor, "sk": {"S": "second"}, "v": {"N": "33"}, "payload": {"S": "{}"}}],
        }, {**request, "ExclusiveStartKey": cursor})
        self.assertEqual(self.store.list("equipment"), [{"id": "first", "_v": 32}, {"id": "second", "_v": 33}])
