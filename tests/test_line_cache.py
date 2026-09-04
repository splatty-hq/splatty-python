import os

from splatty.line_cache import MAX_FILE_BYTES, MAX_LINE_LENGTH, LineCache


def write_lines(path, count=20):
    path.write_text("".join(f"line {n}\n" for n in range(1, count + 1)))
    return str(path)


def test_context_around_middle_line(tmp_path):
    path = write_lines(tmp_path / "source.py")
    context = LineCache().context(path, 10, 3)
    assert context["context_line"] == "line 10"
    assert context["pre_context"] == ["line 7", "line 8", "line 9"]
    assert context["post_context"] == ["line 11", "line 12", "line 13"]


def test_context_at_file_start(tmp_path):
    path = write_lines(tmp_path / "source.py")
    context = LineCache().context(path, 1, 3)
    assert context["pre_context"] == []
    assert context["context_line"] == "line 1"


def test_context_at_file_end(tmp_path):
    path = write_lines(tmp_path / "source.py", count=5)
    context = LineCache().context(path, 5, 3)
    assert context["context_line"] == "line 5"
    assert context["post_context"] == []


def test_lineno_past_end_returns_none(tmp_path):
    path = write_lines(tmp_path / "source.py", count=5)
    assert LineCache().context(path, 6, 3) is None


def test_zero_context_lines_returns_none(tmp_path):
    path = write_lines(tmp_path / "source.py")
    assert LineCache().context(path, 1, 0) is None


def test_missing_file_returns_none():
    assert LineCache().context("/nonexistent/file.py", 1, 3) is None
    assert LineCache().context(None, 1, 3) is None
    assert LineCache().context("", 1, 3) is None


def test_oversized_file_is_skipped(tmp_path):
    path = tmp_path / "big.py"
    path.write_text("x\n" * (MAX_FILE_BYTES // 2 + 1))
    assert LineCache().context(str(path), 1, 3) is None


def test_long_lines_are_truncated(tmp_path):
    path = tmp_path / "long.py"
    path.write_text("y" * 5000 + "\n")
    context = LineCache().context(str(path), 1, 3)
    assert len(context["context_line"]) == MAX_LINE_LENGTH


def test_modified_file_is_reread(tmp_path):
    path = tmp_path / "source.py"
    path.write_text("first\n")
    cache = LineCache()
    assert cache.context(str(path), 1, 3)["context_line"] == "first"
    path.write_text("second!\n")
    os.utime(path, (path.stat().st_atime, path.stat().st_mtime + 10))
    assert cache.context(str(path), 1, 3)["context_line"] == "second!"
