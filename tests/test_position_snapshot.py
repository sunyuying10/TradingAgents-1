"""The holdings snapshot (position.json) written alongside a run must land in the
run DIRECTORY so history can restore the cost/shares actually analyzed.

Regression: save_reports returns the complete_report.md FILE path, and
_write_position wrote ``<file>/position.json`` → NotADirectoryError swallowed by
best-effort handling → snapshot silently lost → every history load showed
"no position" even when the run had holdings."""

import pytest

from web.backend.analyze import _read_position, _write_position


@pytest.mark.unit
class TestPositionSnapshot:
    def _make_run(self, tmp_path):
        run = tmp_path / "SKHY_20260715_063736"
        run.mkdir()
        (run / "complete_report.md").write_text("report", encoding="utf-8")
        return run

    def test_snapshot_written_when_given_the_complete_report_file(self, tmp_path):
        run = self._make_run(tmp_path)
        # save_reports returns the .md file path — the real call site.
        _write_position(run / "complete_report.md", 171.12, 1, None, price=172.32)
        assert (run / "position.json").exists()          # in the DIR, not under the file
        assert _read_position(run) == {
            "cost": 171.12, "shares": 1, "budget": None, "price": 172.32}

    def test_snapshot_written_when_given_the_directory(self, tmp_path):
        run = self._make_run(tmp_path)
        _write_position(run, 204.82, 3, 10000, price=209.93)
        assert _read_position(run) == {
            "cost": 204.82, "shares": 3, "budget": 10000, "price": 209.93}

    def test_price_is_frozen_so_history_does_not_drift(self, tmp_path):
        # The run-time price must be persisted (not re-fetched live on each load).
        run = self._make_run(tmp_path)
        _write_position(run, 204.82, 3, None, price=209.93)
        assert _read_position(run)["price"] == 209.93

    def test_no_report_path_is_a_noop(self, tmp_path):
        _write_position(None, 1, 1, 1)   # must not raise
        assert _read_position(tmp_path) == {}
