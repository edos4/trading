"""U0: a campaign arm can run on its own ledger; the default path is unchanged."""

from __future__ import annotations

from pathlib import Path

from core.paper_trader import LEDGER_DIR_ENV, PaperAccount, account_path


def test_default_ledger_path_matches_the_profile(monkeypatch):
    monkeypatch.delenv(LEDGER_DIR_ENV, raising=False)
    assert account_path("us") == Path("data/cache/paper_account.json")
    assert account_path("ph") == Path("data/cache/paper_account_ph.json")


def test_blank_override_is_ignored(monkeypatch):
    monkeypatch.setenv(LEDGER_DIR_ENV, "   ")
    assert account_path("us") == Path("data/cache/paper_account.json")


def test_override_moves_every_book_into_one_directory(monkeypatch, tmp_path):
    monkeypatch.setenv(LEDGER_DIR_ENV, str(tmp_path))
    assert account_path("us") == tmp_path / "paper_account.json"
    assert account_path("ph") == tmp_path / "paper_account_ph.json"
    # The two books stay distinct files inside the arm's directory.
    assert account_path("us") != account_path("ph")


def test_save_and_load_follow_the_override(monkeypatch, tmp_path):
    monkeypatch.setenv(LEDGER_DIR_ENV, str(tmp_path))
    acct = PaperAccount(market="us", initial_capital=50_000.0)
    acct.cash = 42_000.0
    acct.save()

    arm_ledger = tmp_path / "paper_account.json"
    assert arm_ledger.exists()

    restored = PaperAccount.load(market="us")
    assert restored.cash == 42_000.0
    assert restored.initial_capital == 50_000.0


def test_save_prefers_an_explicit_path_over_the_override(monkeypatch, tmp_path):
    monkeypatch.setenv(LEDGER_DIR_ENV, str(tmp_path / "arm"))
    explicit = tmp_path / "in-memory" / "book.json"
    PaperAccount(market="us").save(explicit)
    assert explicit.exists()
    assert not (tmp_path / "arm" / "paper_account.json").exists()
