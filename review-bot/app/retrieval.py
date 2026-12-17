import ast
import logging
import re
import uuid
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

from app.config import get_settings
from app.review import redact_secrets

logger = logging.getLogger("review_bot.retrieval")

CHARS_PER_TOKEN = 4


@dataclass
class CodeChunk:
    """AST-extracted Python function, method, or class chunk."""

    file: str
    name: str
    kind: str  # "function" | "class" | "method"
    start_line: int
    end_line: int
    code: str
    calls: set[str] = field(default_factory=set)
    is_test: bool = False

    @property
    def chunk_id(self) -> str:
        return f"{self.file}:{self.name}:{self.start_line}"


@dataclass
class RetrievalResult:
    """Retrieved repository context within token budget."""

    context_text: str = ""
    chunks: list[CodeChunk] = field(default_factory=list)
    token_count: int = 0


def _is_test_file(path: str) -> bool:
    name = PurePosixPath(path).name
    parts = PurePosixPath(path).parts
    return name.startswith("test_") or name.endswith("_test.py") or "tests" in parts


def _extract_calls(node: ast.AST) -> set[str]:
    """Collect called function/attribute names inside an AST node without executing code."""
    calls: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            if isinstance(child.func, ast.Name):
                calls.add(child.func.id)
            elif isinstance(child.func, ast.Attribute):
                calls.add(child.func.attr)
    return calls


def chunk_python_file(file_path: str, source: str) -> list[CodeChunk]:
    """Parse a Python source file with ast into function and class chunks."""
    if not file_path.endswith(".py") or not source.strip():
        return []
    try:
        tree = ast.parse(source, filename=file_path)
    except SyntaxError as exc:
        logger.debug("Skipping AST chunking for %s due to SyntaxError: %s", file_path, exc)
        return []

    lines = source.splitlines()
    chunks: list[CodeChunk] = []
    file_is_test = _is_test_file(file_path)

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start = getattr(node, "lineno", 1)
            end = getattr(node, "end_lineno", start)
            snippet = "\n".join(lines[start - 1 : end])
            kind = "class" if isinstance(node, ast.ClassDef) else "function"
            chunks.append(
                CodeChunk(
                    file=file_path,
                    name=node.name,
                    kind=kind,
                    start_line=start,
                    end_line=end,
                    code=snippet,
                    calls=_extract_calls(node),
                    is_test=file_is_test or node.name.startswith("test_"),
                )
            )
            if isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        m_start = getattr(item, "lineno", 1)
                        m_end = getattr(item, "end_lineno", m_start)
                        m_snippet = "\n".join(lines[m_start - 1 : m_end])
                        chunks.append(
                            CodeChunk(
                                file=file_path,
                                name=f"{node.name}.{item.name}",
                                kind="method",
                                start_line=m_start,
                                end_line=m_end,
                                code=m_snippet,
                                calls=_extract_calls(item),
                                is_test=file_is_test or item.name.startswith("test_"),
                            )
                        )
    return chunks


def _embed_texts(texts: list[str]) -> list[list[float]] | None:
    """Embed texts using gemini-embedding-001 if GEMINI_API_KEY is configured."""
    settings = get_settings()
    if not settings.gemini_api_key or not texts:
        return None
    try:
        from google import genai

        client = genai.Client(api_key=settings.gemini_api_key)
        result = client.models.embed_content(
            model=settings.gemini_embedding_model,
            contents=texts,
        )
        embeddings = getattr(result, "embeddings", None)
        if not embeddings:
            return None
        return [list(e.values) for e in embeddings]
    except Exception as exc:
        logger.warning("Embedding call failed, falling back to keyword search: %s", exc)
        return None


class CodeIndex:
    """Hybrid Chroma vector + keyword index over AST-parsed Python chunks."""

    def __init__(self, repo_files: dict[str, str], *, use_embeddings: bool = True) -> None:
        self.chunks: list[CodeChunk] = []
        for path, source in repo_files.items():
            self.chunks.extend(chunk_python_file(path, source))
        self._chunk_by_id: dict[str, CodeChunk] = {c.chunk_id: c for c in self.chunks}
        self._chroma_client: Any = None
        self._collection_name: str = f"review_bot_chunks_{uuid.uuid4().hex}"
        self._collection: Any = None
        if use_embeddings:
            self._init_chroma()

    def _init_chroma(self) -> None:
        if not self.chunks:
            return
        embeddings = _embed_texts([redact_secrets(c.code) for c in self.chunks])
        if embeddings is None:
            return
        try:
            import chromadb

            client = chromadb.Client()
            collection = client.get_or_create_collection(name=self._collection_name)
            collection.add(
                ids=[c.chunk_id for c in self.chunks],
                documents=[redact_secrets(c.code) for c in self.chunks],
                embeddings=embeddings,
                metadatas=[{"file": c.file, "name": c.name, "kind": c.kind} for c in self.chunks],
            )
            self._chroma_client = client
            self._collection = collection
        except Exception as exc:
            logger.warning("Chroma indexing unavailable, using keyword search only: %s", exc)
            self._chroma_client = None
            self._collection = None

    def close(self) -> None:
        """Delete the ephemeral per-run Chroma collection to prevent cross-PR leakage."""
        if self._chroma_client is not None and self._collection is not None:
            try:
                self._chroma_client.delete_collection(name=self._collection_name)
            except Exception as exc:
                logger.debug("Failed to delete temporary Chroma collection %s: %s", self._collection_name, exc)
            finally:
                self._collection = None
                self._chroma_client = None

    def keyword_search(self, changed_files: dict[str, str], changed_lines: dict[str, set[int]]) -> list[CodeChunk]:
        """Find callers, referenced definitions, and related tests for changed functions/classes."""
        changed_chunks: list[CodeChunk] = []
        for chunk in self.chunks:
            lines = changed_lines.get(chunk.file)
            if lines and any(chunk.start_line <= ln <= chunk.end_line for ln in lines):
                changed_chunks.append(chunk)

        if not changed_chunks:
            # Fallback: use all chunks in changed files
            changed_chunks = [c for c in self.chunks if c.file in changed_files]

        changed_ids = {c.chunk_id for c in changed_chunks}
        changed_symbols: set[str] = set()
        called_symbols: set[str] = set()
        for c in changed_chunks:
            short_name = c.name.split(".")[-1]
            changed_symbols.add(short_name)
            called_symbols.update(c.calls)

        changed_stems = {PurePosixPath(p).stem for p in changed_files}

        scored: list[tuple[int, CodeChunk]] = []
        for chunk in self.chunks:
            if chunk.chunk_id in changed_ids:
                continue
            score = 0
            short_name = chunk.name.split(".")[-1]

            # Caller of a changed function
            if changed_symbols & chunk.calls:
                score += 4
            # Definition referenced by a changed function
            if short_name in called_symbols:
                score += 3
            # Related test
            if chunk.is_test:
                if any(sym in chunk.code for sym in changed_symbols):
                    score += 5
                elif any(stem in chunk.file for stem in changed_stems):
                    score += 2
            # Textual symbol mention
            for sym in changed_symbols:
                if len(sym) > 2 and re.search(rf"\b{re.escape(sym)}\b", chunk.code):
                    score += 1

            if score > 0:
                scored.append((score, chunk))

        scored.sort(key=lambda item: (-item[0], item[1].file, item[1].start_line))
        return [chunk for _, chunk in scored]

    def vector_search(self, query_text: str, top_k: int = 6) -> list[CodeChunk]:
        """Query Chroma embeddings for semantically related chunks."""
        if self._collection is None or not query_text.strip():
            return []
        query_embs = _embed_texts([redact_secrets(query_text)])
        if not query_embs:
            return []
        try:
            res = self._collection.query(query_embeddings=query_embs, n_results=min(top_k, len(self.chunks)))
            ids = (res.get("ids") or [[]])[0]
            return [self._chunk_by_id[cid] for cid in ids if cid in self._chunk_by_id]
        except Exception as exc:
            logger.warning("Chroma query failed: %s", exc)
            return []


def retrieve_context(
    *,
    repo_files: dict[str, str],
    changed_files: dict[str, str],
    changed_lines: dict[str, set[int]],
    diff_text: str,
    token_budget: int | None = None,
    use_embeddings: bool = True,
) -> RetrievalResult:
    """Retrieve callers, definitions, and tests within the configured token budget."""
    budget = token_budget if token_budget is not None else get_settings().retrieval_token_budget
    max_chars = max(0, budget * CHARS_PER_TOKEN)

    index = CodeIndex(repo_files, use_embeddings=use_embeddings)
    try:
        kw_chunks = index.keyword_search(changed_files, changed_lines)
        vec_chunks = index.vector_search(diff_text[:4000], top_k=6) if use_embeddings else []
    finally:
        index.close()

    seen: set[str] = set()
    ordered: list[CodeChunk] = []
    for chunk in [*kw_chunks, *vec_chunks]:
        if chunk.chunk_id not in seen:
            seen.add(chunk.chunk_id)
            ordered.append(chunk)

    selected: list[CodeChunk] = []
    sections: list[str] = []
    used_chars = 0

    for chunk in ordered:
        safe_code = redact_secrets(chunk.code)
        section = f"# {chunk.file}:{chunk.start_line}-{chunk.end_line} ({chunk.kind} {chunk.name})\n{safe_code}\n"
        if used_chars + len(section) > max_chars:
            continue
        sections.append(section)
        selected.append(chunk)
        used_chars += len(section)

    context_text = "\n".join(sections)
    token_count = used_chars // CHARS_PER_TOKEN
    logger.info(
        "Retrieved %d context chunks (~%d tokens, budget=%d) for %d changed files",
        len(selected),
        token_count,
        budget,
        len(changed_files),
    )
    return RetrievalResult(context_text=context_text, chunks=selected, token_count=token_count)
