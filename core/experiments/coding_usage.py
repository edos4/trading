"""Durable coding usage, estimated spend and optional manual credit snapshots."""
from __future__ import annotations

import hashlib
import math
import secrets
import time
import uuid

from ai.providers.experiment_coding import BILLING_URL, MODEL, CodingProvider, CodingReply
from core.experiments.coding_context import MAX_CONTEXT_BYTES, MAX_OUTPUT_TOKENS
from core.experiments.contracts import ExpectedParent
from core.experiments.store import Conflict, ExperimentStore, packed, unpacked


class CodingUsage:
    def __init__(self, store: ExperimentStore, provider: CodingProvider | None = None):
        self.store = store
        self.provider = provider or CodingProvider.configured()

    def _account(self) -> str | None:
        if not self.provider.configured_key:
            return None
        with self.store.connect() as con:
            row = con.execute("SELECT salt FROM experiment_coding_account_salt WHERE id=1").fetchone()
            if row is None:
                con.execute("INSERT OR IGNORE INTO experiment_coding_account_salt VALUES(1,?)", (secrets.token_hex(32),))
                row = con.execute("SELECT salt FROM experiment_coding_account_salt WHERE id=1").fetchone()
        return self.provider.account_fingerprint(row["salt"])

    def generate(self, source_id: str, input_id: str, *, event_id: str | None = None) -> CodingReply:
        """Record one outbound call. Recovery never reuses a dispatched event identity."""
        context = self.store.coding_input(source_id, input_id)
        expected = ExpectedParent.model_validate(context["expected"])
        if expected.source_id != source_id:
            raise ValueError("Frozen coding input belongs to a different folder")
        parent = self.store.revision(expected.source_id, expected.revision_id)
        manifest = context["manifest"]
        instructions, input_text = context["instructions"].encode(), context["input"].encode()
        if (parent.bundle_hash != context["bundle_hash"]
                or hashlib.sha256(instructions).hexdigest() != manifest["instructions_sha256"]
                or hashlib.sha256(input_text).hexdigest() != manifest["input_sha256"]):
            raise ValueError("Frozen coding input failed its parent or content integrity check")
        if len(instructions) + len(input_text) > MAX_CONTEXT_BYTES or not 0 < context["max_output_tokens"] <= MAX_OUTPUT_TOKENS:
            raise ValueError("Frozen coding input exceeds the provider request budget")

        identity = event_id or uuid.uuid4().hex
        account = self._account()
        if account is None:
            return self.provider.generate(context, parent.bundle, client_id=identity)
        planned = CodingReply("pending", "Request has not returned", rates=self.provider.rates).accounting()
        with self.store.connect() as con:
            inserted = con.execute("INSERT OR IGNORE INTO experiment_coding_usage VALUES(?,?,?,?,?,NULL,NULL,?)",
                                   (identity, source_id, input_id, account, time.time(), packed(planned)))
            if not inserted.rowcount:
                raise Conflict("This coding request attempt has already been dispatched")
        reply = self.provider.generate(context, parent.bundle, client_id=identity)
        accounting = reply.accounting()
        with self.store.connect() as con:
            con.execute("UPDATE experiment_coding_usage SET ended=?,estimated_usd=?,payload=? WHERE event_id=?",
                        (time.time(), accounting["estimated_usd"], packed(accounting), identity))
        return reply

    def set_snapshot(self, amount_usd: float) -> dict:
        if not math.isfinite(amount_usd) or not 0 <= amount_usd <= 1e8:
            raise ValueError("Enter a finite nonnegative USD balance")
        account = self._account()
        if account is None:
            raise ValueError("Configure an OpenAI key before recording a manual balance")
        recorded = time.time()
        with self.store.connect() as con:
            con.execute("""INSERT INTO experiment_coding_credit_snapshots VALUES(?,?,?)
                ON CONFLICT(account) DO UPDATE SET amount_usd=excluded.amount_usd, recorded=excluded.recorded""",
                        (account, amount_usd, recorded))
        return self.summary()

    def summary(self, source_id: str | None = None) -> dict:
        from config import settings

        def totals(con, clause: str = "", args: tuple = ()) -> dict:
            row = con.execute("SELECT sum(estimated_usd) spend, count(*) events, "
                              "count(*) - count(estimated_usd) unknown FROM experiment_coding_usage " + clause, args).fetchone()
            return {"estimated_usd": row["spend"] or 0.0, "requests": row["events"], "partial": bool(row["unknown"])}

        account = self._account()
        balance = {"state": "unavailable", "source": None, "recorded_at": None, "estimated_usd": None}
        folder = None
        last = None
        with self.store.connect() as con:
            app = totals(con)
            if source_id:
                folder = totals(con, "WHERE source_id=?", (source_id,))
                row = con.execute("SELECT event_id,started,ended,payload FROM experiment_coding_usage "
                                  "WHERE source_id=? ORDER BY started DESC LIMIT 1", (source_id,)).fetchone()
                if row:
                    last = {"started_at": row["started"], "ended_at": row["ended"], "event_id": row["event_id"],
                            **unpacked(row["payload"])}
            snapshot = con.execute("SELECT amount_usd,recorded FROM experiment_coding_credit_snapshots WHERE account=?",
                                   (account,)).fetchone()
            if snapshot:
                subsequent = totals(con, "WHERE account=? AND started>=?", (account, snapshot["recorded"]))
                estimate = max(0.0, snapshot["amount_usd"] - subsequent["estimated_usd"])
                threshold = settings.experiments_coding_low_credit_usd
                balance = {"state": "estimated", "source": "manual", "recorded_at": snapshot["recorded"],
                           "snapshot_usd": snapshot["amount_usd"], "estimated_usd": estimate,
                           "low": estimate <= threshold, "low_threshold_usd": threshold, "partial": subsequent["partial"]}
        return {"model": MODEL, "state": "configured" if account else "missing_key", "masked_key": self.provider.masked_key,
                "last": last, "folder": folder, "app": app, "balance": balance, "billing_url": BILLING_URL}
