from unittest.mock import patch

from app.retrieval import chunk_python_file, retrieve_context


def test_chunk_python_file_extracts_functions_classes_and_methods() -> None:
    source = (
        "class Greeter:\n"
        "    def greet(self, name: str) -> str:\n"
        "        return helper(name)\n\n"
        "def helper(x: str) -> str:\n"
        "    return x.upper()\n"
    )
    chunks = chunk_python_file("app/greeter.py", source)
    names = [c.name for c in chunks]
    assert "Greeter" in names
    assert "Greeter.greet" in names
    assert "helper" in names
    greet_chunk = next(c for c in chunks if c.name == "Greeter.greet")
    assert "helper" in greet_chunk.calls


def test_retrieve_context_finds_callers_definitions_tests_and_respects_budget() -> None:
    repo_files = {
        "app/billing.py": (
            "def apply_discount(total: float) -> float:\n"
            "    return round(total * 0.9, 2)\n"
        ),
        "app/checkout.py": (
            "from app.billing import apply_discount\n\n"
            "def checkout(amount: float) -> float:\n"
            "    return apply_discount(amount)\n"
        ),
        "tests/test_billing.py": (
            "from app.billing import apply_discount\n\n"
            "def test_discount():\n"
            "    assert apply_discount(100) == 90.0\n"
        ),
    }
    changed_files = {"app/billing.py": repo_files["app/billing.py"]}
    changed_lines = {"app/billing.py": {1, 2}}

    with patch("app.retrieval._embed_texts", return_value=None):
        res = retrieve_context(
            repo_files=repo_files,
            changed_files=changed_files,
            changed_lines=changed_lines,
            diff_text="def apply_discount",
            token_budget=4000,
        )

    retrieved_files = {c.file for c in res.chunks}
    assert "app/checkout.py" in retrieved_files
    assert "tests/test_billing.py" in retrieved_files
    assert res.token_count <= 4000

    # Tiny budget should cap/omit chunks cleanly
    with patch("app.retrieval._embed_texts", return_value=None):
        tiny = retrieve_context(
            repo_files=repo_files,
            changed_files=changed_files,
            changed_lines=changed_lines,
            diff_text="def apply_discount",
            token_budget=1,
        )
    assert tiny.chunks == []
    assert tiny.token_count == 0


def test_retrieve_context_isolates_chroma_collections_across_runs() -> None:
    repo_a = {"app/a.py": "def fn_a():\n    return 1\n", "app/b.py": "def fn_b():\n    return fn_a()\n"}
    repo_b = {"app/a.py": "def fn_a():\n    return 2\n"}

    def fake_embed(texts: list[str]) -> list[list[float]]:
        return [[1.0, 0.0, 0.0] for _ in texts]

    with patch("app.retrieval._embed_texts", side_effect=fake_embed):
        res_a = retrieve_context(
            repo_files=repo_a,
            changed_files={"app/a.py": repo_a["app/a.py"]},
            changed_lines={"app/a.py": {1, 2}},
            diff_text="def fn_a",
            token_budget=4000,
        )
        res_b = retrieve_context(
            repo_files=repo_b,
            changed_files={"app/a.py": repo_b["app/a.py"]},
            changed_lines={"app/a.py": {1, 2}},
            diff_text="def fn_a",
            token_budget=4000,
        )

    assert any(c.name == "fn_b" for c in res_a.chunks)
    assert all(c.name != "fn_b" for c in res_b.chunks)
