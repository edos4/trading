"""Validated requests and revision contracts for historical experiments."""
from __future__ import annotations

import hashlib
from datetime import date
from typing import Annotated, Literal, Mapping

from pydantic import BaseModel, ConfigDict, Field, model_validator


SourceId = Annotated[str, Field(min_length=1, max_length=160, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")]
RevisionId = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
CheckpointName = Annotated[str, Field(min_length=1, max_length=120)]
StrategyFormat = Literal["notes-only", "python", "rules"]
EDITABLE_FILES = frozenset({"notes.md", "strategy.py", "rules.json"})
BundleFile = Annotated[bytes, Field(strict=True, max_length=128 * 1024)]


class RevisionBundle(BaseModel):
    """Exact UTF-8 bytes of the notes and at most one strategy definition."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    notes_md: BundleFile = Field(alias="notes.md")
    strategy_py: BundleFile | None = Field(None, alias="strategy.py")
    rules_json: BundleFile | None = Field(None, alias="rules.json")

    @classmethod
    def from_files(cls, files: Mapping[str, bytes]) -> RevisionBundle:
        if files.keys() - EDITABLE_FILES:
            raise ValueError("Only notes.md, strategy.py and rules.json may be edited")
        return cls.model_validate(files)

    @model_validator(mode="after")
    def validate_files(self) -> RevisionBundle:
        if self.strategy_py is not None and self.rules_json is not None:
            raise ValueError("A bundle may contain only one executable definition")
        for content in self.files.values():
            try:
                content.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ValueError("Bundle files must be UTF-8") from exc
        return self

    @property
    def files(self) -> dict[str, bytes]:
        return self.model_dump(by_alias=True, exclude_none=True)

    @property
    def format(self) -> StrategyFormat:
        if self.strategy_py is not None:
            return "python"
        if self.rules_json is not None:
            return "rules"
        return "notes-only"

    @property
    def bundle_hash(self) -> str:
        """Hash a version tag followed by sorted name/NUL/length/content records.

        Each name is ASCII and each length is an unsigned eight-byte big-endian
        byte count. Line endings, encoding marks and trailing bytes are preserved.
        """
        digest = hashlib.sha256(b"experiment-revision-bundle-v1\x00")
        for name, content in sorted(self.files.items()):
            digest.update(name.encode("ascii") + b"\x00")
            digest.update(len(content).to_bytes(8, "big"))
            digest.update(content)
        return digest.hexdigest()


class SourcePins(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    writeup_sha256: Sha256
    writeup_version_id: Annotated[int, Field(ge=2, le=2_147_483_647)] | None = None
    plan_sha256: Sha256
    execution_policy: Annotated[str, Field(min_length=1, max_length=160)] | None = None
    family_id: str | None = None
    adapter_version: str | None = None
    evidence_sha256: Sha256 | None = None
    findings_sha256: Sha256 | None = None


class ExperimentWorkspace(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_id: SourceId
    draft_id: RevisionId
    baseline_id: RevisionId


class ExperimentRevision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_id: SourceId
    revision_id: RevisionId
    parent_id: RevisionId | None
    bundle: RevisionBundle
    pins: SourcePins
    created_at: float
    model: str | None = None

    @property
    def bundle_hash(self) -> str:
        return self.bundle.bundle_hash


class ExpectedParent(BaseModel):
    """The source and immutable selected revision observed by an edit."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    source_id: SourceId
    revision_id: RevisionId


class RevisionReference(ExpectedParent):
    bundle_hash: Sha256


class RevisionMessageInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=128 * 1024)


class RevisionMessage(RevisionMessageInput):
    message_id: int
    revision_id: RevisionId


class BatchRequest(BaseModel):
    """One click schedules every source folder, including explicit blockers."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    start_date: date
    end_date: date
    holdout_start: date | None = None
    history_batch_id: RevisionId | None = None
    market: Literal["us", "ph"] = "us"
    # Empty symbols plus a count means the paper book's top liquid names.
    # An explicit symbol list replaces that ranking. Omitted count keeps the
    # full history catalog for older clients.
    n_symbols: int | None = Field(None, ge=5, le=20000)
    symbols: list[str] = Field(default_factory=list, max_length=20000)
    source_ids: list[str] = Field(default_factory=list, max_length=2000)
    revision: RevisionReference | None = None
    initial_capital: float = Field(100000, gt=0, le=1e12)
    position_notional: float = Field(10000, gt=0, le=1e10)
    txn_cost_pct: float | None = Field(None, ge=0, lt=0.1)
    slippage_pct: float = Field(0.0005, ge=0, lt=0.1)
    short_policy: Literal["exclude", "assume-borrow"] = "exclude"
    borrow_rate: float = Field(0.03, ge=0, le=5)  # Annual simple rate on entry notional.
    participation: float = Field(0.01, gt=0, le=1)  # Fraction of trailing daily liquidity.
    end_policy: Literal["keep-open", "force-close"] = "keep-open"
    idempotency_key: str = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_range(self) -> BatchRequest:
        if self.start_date > self.end_date:
            raise ValueError("Start date must be on or before end date")
        if self.holdout_start and not self.start_date < self.holdout_start <= self.end_date:
            raise ValueError("Holdout must begin after the start and within the selected range")
        if (self.end_date - self.start_date).days > 36525:
            raise ValueError("Choose a date range of at most 100 years")
        cleaned = []
        for raw in self.symbols:
            symbol = raw.strip().upper()
            if not symbol or len(symbol) > 40 or any(ord(c) < 32 for c in symbol):
                raise ValueError("Invalid symbol")
            if symbol not in cleaned:
                cleaned.append(symbol)
        self.symbols = cleaned
        if any(not s or len(s) > 160 for s in self.source_ids):
            raise ValueError("Invalid source selection")
        if self.revision is not None and self.source_ids != [self.revision.source_id]:
            raise ValueError("A revision backtest requires exactly one matching selected source")
        self.source_ids = list(dict.fromkeys(self.source_ids))
        if self.history_batch_id and (len(self.source_ids) != 1 or self.revision):
            raise ValueError("A source retest on frozen history requires one native folder")
        return self
