"""Versioned record store used by the booking and audit transactions."""

import json
import os
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any
from uuid import uuid4


Key = tuple[str, str]
Record = dict[str, Any]


class Conflict(Exception):
    """A record changed after it was read, so no writes were applied."""


def _check_key(kind: str, identifier: str) -> None:
    for value, maximum in ((kind, 2048), (identifier, 1024)):
        if not isinstance(value, str) or not 0 < len(value.encode("utf-8")) <= maximum:
            raise ValueError("Invalid record key")


def _prepare(expected: dict[Key, int | None], writes: dict[Key, Record | None]):
    if not writes.keys() <= expected.keys():
        raise ValueError("All writes must specify an expected version")
    if len(expected) > 100:
        raise ValueError("A transaction can address at most 100 records")
    for key, version in expected.items():
        _check_key(*key)
        if version is not None and (type(version) is not int or version <= 0):
            raise ValueError("Invalid expected version")

    prepared = {}
    total_size = 0
    for key, record in writes.items():
        if record is None:
            prepared[key] = None
            continue
        if not isinstance(record, dict) or record.get("id") != key[1]:
            raise ValueError("Record id must match its key")
        payload = json.dumps(
            {k: v for k, v in record.items() if k not in {"id", "_v"}},
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )
        size = len(payload.encode("utf-8")) + sum(len(part.encode("utf-8")) for part in key) + 64
        total_size += size
        if size > 400 * 1024 or total_size > 4 * 1024 * 1024:
            raise ValueError("Transaction exceeds the storage size limit")
        # A fresh version keeps stale readers from matching a recreated record.
        prepared[key] = (secrets.randbelow(2**63 - 1) + 1, payload)
    return prepared


def _record(identifier: str, version: int, payload: str) -> Record:
    return {**json.loads(payload), "id": identifier, "_v": version}


class SQLiteStore:
    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("SQLiteStore requires a durable file path")
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS records (
                    pk TEXT NOT NULL, sk TEXT NOT NULL, v INTEGER NOT NULL,
                    payload TEXT NOT NULL, PRIMARY KEY (pk, sk)
                ) WITHOUT ROWID
            """)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=5)

    def get(self, kind: str, identifier: str) -> Record | None:
        _check_key(kind, identifier)
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT v, payload FROM records WHERE pk = ? AND sk = ?", (kind, identifier)
            ).fetchone()
        return _record(identifier, *row) if row else None

    def list(self, kind: str) -> list[Record]:
        _check_key(kind, "_")
        with closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT sk, v, payload FROM records WHERE pk = ? ORDER BY sk", (kind,)
            )
            return [_record(*row) for row in rows]

    def commit(self, expected: dict[Key, int | None], writes: dict[Key, Record | None]) -> None:
        prepared = _prepare(expected, writes)
        if not expected:
            return
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            for key, version in expected.items():
                row = connection.execute(
                    "SELECT v FROM records WHERE pk = ? AND sk = ?", key
                ).fetchone()
                if (row[0] if row else None) != version:
                    raise Conflict("A record version changed")
            for key, value in prepared.items():
                if value is None:
                    connection.execute("DELETE FROM records WHERE pk = ? AND sk = ?", key)
                else:
                    connection.execute(
                        """INSERT INTO records (pk, sk, v, payload) VALUES (?, ?, ?, ?)
                        ON CONFLICT (pk, sk) DO UPDATE SET v = excluded.v, payload = excluded.payload""",
                        (*key, *value),
                    )


class DynamoStore:
    def __init__(self, table_name: str, client=None):
        if client is None:
            import boto3
            from botocore.config import Config

            client = boto3.client("dynamodb", config=Config(connect_timeout=3, read_timeout=8))
        self.client = client
        self.table_name = table_name

    @staticmethod
    def _key(kind: str, identifier: str) -> dict:
        return {"pk": {"S": kind}, "sk": {"S": identifier}}

    @staticmethod
    def _decode(item: dict) -> Record:
        return _record(item["sk"]["S"], int(item["v"]["N"]), item["payload"]["S"])

    def get(self, kind: str, identifier: str) -> Record | None:
        _check_key(kind, identifier)
        result = self.client.get_item(
            TableName=self.table_name, Key=self._key(kind, identifier), ConsistentRead=True
        )
        return self._decode(result["Item"]) if "Item" in result else None

    def list(self, kind: str) -> list[Record]:
        _check_key(kind, "_")
        request = {
            "TableName": self.table_name,
            "KeyConditionExpression": "pk = :kind",
            "ExpressionAttributeValues": {":kind": {"S": kind}},
            "ConsistentRead": True,
        }
        records = []
        while True:
            result = self.client.query(**request)
            records.extend(self._decode(item) for item in result["Items"])
            last_key = result.get("LastEvaluatedKey")
            if not last_key:
                return records
            request["ExclusiveStartKey"] = last_key

    def commit(self, expected: dict[Key, int | None], writes: dict[Key, Record | None]) -> None:
        prepared = _prepare(expected, writes)
        operations = []
        for key, version in expected.items():
            params = {"TableName": self.table_name}
            if version is None:
                params["ConditionExpression"] = "attribute_not_exists(pk)"
            else:
                params.update(
                    ConditionExpression="#version = :version",
                    ExpressionAttributeNames={"#version": "v"},
                    ExpressionAttributeValues={":version": {"N": str(version)}},
                )

            item_key = self._key(*key)
            value = prepared.get(key)
            if value is not None:
                next_version, payload = value
                params["Item"] = {**item_key, "v": {"N": str(next_version)}, "payload": {"S": payload}}
                operations.append({"Put": params})
            else:
                params["Key"] = item_key
                action = "Delete" if key in prepared else "ConditionCheck"
                operations.append({action: params})
        if not operations:
            return

        from botocore.exceptions import ClientError

        try:
            self.client.transact_write_items(TransactItems=operations, ClientRequestToken=uuid4().hex)
        except ClientError as error:
            code = error.response["Error"]["Code"]
            reasons = {reason.get("Code") for reason in error.response.get("CancellationReasons", [])}
            if code == "TransactionCanceledException" and reasons & {
                "ConditionalCheckFailed", "TransactionConflict"
            }:
                raise Conflict("A record version changed or another transaction was in progress") from error
            raise


def get_store() -> SQLiteStore | DynamoStore:
    table_name = os.environ.get("LABLOCK_TABLE")
    if table_name:
        return DynamoStore(table_name)
    return SQLiteStore(os.environ.get("LABLOCK_DB", "lablock.sqlite3"))
