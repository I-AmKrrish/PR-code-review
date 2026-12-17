from app.diff import is_generated_file, parse_unified_diff

SAMPLE_DIFF = """diff --git a/app/calc.py b/app/calc.py
--- a/app/calc.py
+++ b/app/calc.py
@@ -1,4 +1,5 @@
 def add(a, b):
-    return a - b
+    return a + b
+    # fixed addition
 
 def mul(a, b):
"""


def test_parse_unified_diff_lines_and_hunks() -> None:
    parsed = parse_unified_diff(SAMPLE_DIFF)
    assert len(parsed.files) == 1
    f = parsed.files[0]
    assert f.path == "app/calc.py"
    assert f.added_lines == {2, 3}
    # Context lines (1, 4, 5) + added lines (2, 3) are valid right-hand lines
    assert parsed.is_valid_line("app/calc.py", 2)
    assert parsed.is_valid_line("app/calc.py", 3)
    assert parsed.is_valid_line("app/calc.py", 1)
    assert not parsed.is_valid_line("app/calc.py", 99)
    assert not parsed.is_valid_line("app/other.py", 2)


def test_parse_unified_diff_skips_generated_and_binary() -> None:
    diff = """diff --git a/poetry.lock b/poetry.lock
--- a/poetry.lock
+++ b/poetry.lock
@@ -1 +1,2 @@
 a
+b
diff --git a/logo.png b/logo.png
Binary files a/logo.png and b/logo.png differ
diff --git a/app/ok.py b/app/ok.py
--- a/app/ok.py
+++ b/app/ok.py
@@ -1 +1,2 @@
 x = 1
+y = 2
"""
    parsed = parse_unified_diff(diff)
    assert [f.path for f in parsed.files] == ["app/ok.py"]
    assert "poetry.lock" in parsed.skipped_files
    assert "logo.png" in parsed.skipped_files
    assert parsed.truncated is True
    assert is_generated_file("bundle.min.js")


def test_parse_unified_diff_enforces_max_files_and_max_lines() -> None:
    diff = "\n".join(
        f"""diff --git a/f{i}.py b/f{i}.py
--- a/f{i}.py
+++ b/f{i}.py
@@ -1 +1,2 @@
 a = {i}
+b = {i}"""
        for i in range(4)
    )
    parsed = parse_unified_diff(diff, max_files=2, max_lines=100)
    assert len(parsed.files) == 2
    assert parsed.truncated is True
    assert len(parsed.skipped_files) == 2
