"""Refreshing the disposable-domain list: which of the file and the table each mode updates."""

from __future__ import annotations

import sys

import pytest

from scripts import refresh_disposable_domains as refresh


@pytest.mark.parametrize("arguments, writes_file, replaces_table", [
    ([], True, True),
    (["--file-only"], True, False),
    (["--table-only"], False, True),  # on the server, whose image is read-only
])
def test_each_mode_updates_what_it_says(monkeypatch, tmp_path, arguments, writes_file, replaces_table):
    replaced = []
    monkeypatch.setattr(refresh, "fetch_domains", lambda: ["mailinator.example", "trashmail.example"])
    monkeypatch.setattr(refresh, "DOMAINS_FILE", tmp_path / "domains.txt")
    monkeypatch.setattr(refresh, "replace_table", lambda _url, domains: replaced.append(domains))
    monkeypatch.setattr(sys, "argv", ["refresh_disposable_domains", *arguments])
    assert refresh.main() == 0
    assert (tmp_path / "domains.txt").exists() is writes_file
    assert replaced == ([["mailinator.example", "trashmail.example"]] if replaces_table else [])
