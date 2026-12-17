import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath

HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$")

GENERATED_SUFFIXES = (
    ".lock",
    ".min.js",
    ".min.css",
    ".map",
    ".pyc",
    "_pb2.py",
    "_pb2_grpc.py",
)

GENERATED_NAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "uv.lock",
    "Pipfile.lock",
}


@dataclass
class DiffHunk:
    """A single unified diff hunk within a file."""

    old_start: int
    old_count: int
    new_start: int
    new_count: int
    header: str
    lines: list[str] = field(default_factory=list)
    added_lines: set[int] = field(default_factory=set)
    valid_lines: set[int] = field(default_factory=set)


@dataclass
class DiffFile:
    """Parsed diff information for a single file."""

    path: str
    old_path: str | None = None
    is_new: bool = False
    is_deleted: bool = False
    is_binary: bool = False
    hunks: list[DiffHunk] = field(default_factory=list)
    added_lines: set[int] = field(default_factory=set)
    valid_lines: set[int] = field(default_factory=set)
    changed_line_count: int = 0
    raw_patch: str = ""


@dataclass
class ParsedDiff:
    """Structured representation of a unified PR diff."""

    files: list[DiffFile] = field(default_factory=list)
    truncated: bool = False
    skipped_files: list[str] = field(default_factory=list)
    total_changed_lines: int = 0

    def get_file(self, path: str) -> DiffFile | None:
        """Return the DiffFile matching path, or None."""
        norm = path.lstrip("./")
        for f in self.files:
            if f.path == norm:
                return f
        return None

    def is_valid_line(self, path: str, line: int) -> bool:
        """Return True if line is a valid right-hand line inside a diff hunk for path."""
        diff_file = self.get_file(path)
        if diff_file is None:
            return False
        return line in diff_file.valid_lines

    def valid_lines_map(self) -> dict[str, set[int]]:
        """Return mapping of file path -> set of valid right-hand line numbers."""
        return {f.path: set(f.valid_lines) for f in self.files}

    def to_diff_text(self) -> str:
        """Reconstruct unified diff text containing only kept (non-truncated/non-skipped) files."""
        parts: list[str] = []
        for f in self.files:
            old_p = f.old_path or f.path
            header = f"diff --git a/{old_p} b/{f.path}"
            if f.raw_patch:
                parts.append(f"{header}\n{f.raw_patch}")
            else:
                parts.append(header)
        return "\n".join(parts)


def is_generated_file(path: str) -> bool:
    """Return True for lockfiles, minified assets, or generated code files."""
    name = PurePosixPath(path).name
    if name in GENERATED_NAMES:
        return True
    return any(path.endswith(suffix) for suffix in GENERATED_SUFFIXES)


def _strip_git_prefix(raw_path: str) -> str:
    raw_path = raw_path.strip()
    if raw_path.startswith("a/") or raw_path.startswith("b/"):
        return raw_path[2:]
    return raw_path


def parse_unified_diff(
    diff_text: str,
    *,
    max_files: int = 50,
    max_lines: int = 3000,
) -> ParsedDiff:
    """Parse a unified git diff into files, hunks, and valid right-hand line numbers."""
    result = ParsedDiff()
    if not diff_text or not diff_text.strip():
        return result

    current_file: DiffFile | None = None
    current_hunk: DiffHunk | None = None
    right_line: int | None = None
    patch_lines: list[str] = []

    def _finalize_file() -> None:
        nonlocal current_file, current_hunk, patch_lines
        if current_file is None:
            return
        current_file.raw_patch = "\n".join(patch_lines)
        if current_file.is_deleted or current_file.is_binary:
            result.skipped_files.append(current_file.path)
        elif is_generated_file(current_file.path) or len(result.files) >= max_files or result.total_changed_lines + current_file.changed_line_count > max_lines and len(result.files) > 0:
            result.skipped_files.append(current_file.path)
            result.truncated = True
        else:
            result.files.append(current_file)
            result.total_changed_lines += current_file.changed_line_count
        current_file = None
        current_hunk = None
        patch_lines = []

    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            _finalize_file()
            parts = line.split()
            b_path = _strip_git_prefix(parts[3]) if len(parts) >= 4 else ""
            a_path = _strip_git_prefix(parts[2]) if len(parts) >= 3 else b_path
            current_file = DiffFile(path=b_path, old_path=a_path)
            continue

        if current_file is None:
            # Support single-file patches without `diff --git` header
            if line.startswith("--- "):
                current_file = DiffFile(path="")
            else:
                continue

        if line.startswith("--- "):
            src = line[4:].strip()
            if src == "/dev/null":
                current_file.is_new = True
            else:
                current_file.old_path = _strip_git_prefix(src)
            continue

        if line.startswith("+++ "):
            dst = line[4:].strip()
            if dst == "/dev/null":
                current_file.is_deleted = True
            else:
                current_file.path = _strip_git_prefix(dst)
            continue

        if line.startswith("Binary files ") or line.startswith("GIT binary patch"):
            current_file.is_binary = True
            continue

        hunk_match = HUNK_HEADER_RE.match(line)
        if hunk_match:
            old_start = int(hunk_match.group(1))
            old_count = int(hunk_match.group(2)) if hunk_match.group(2) is not None else 1
            new_start = int(hunk_match.group(3))
            new_count = int(hunk_match.group(4)) if hunk_match.group(4) is not None else 1
            current_hunk = DiffHunk(
                old_start=old_start,
                old_count=old_count,
                new_start=new_start,
                new_count=new_count,
                header=line,
            )
            current_file.hunks.append(current_hunk)
            right_line = new_start
            patch_lines.append(line)
            continue

        if current_hunk is not None and right_line is not None:
            patch_lines.append(line)
            current_hunk.lines.append(line)
            if line.startswith("+") and not line.startswith("+++"):
                current_hunk.added_lines.add(right_line)
                current_hunk.valid_lines.add(right_line)
                current_file.added_lines.add(right_line)
                current_file.valid_lines.add(right_line)
                current_file.changed_line_count += 1
                right_line += 1
            elif line.startswith("-") and not line.startswith("---"):
                current_file.changed_line_count += 1
            elif line.startswith("\\ No newline at end of file"):
                continue
            else:
                current_hunk.valid_lines.add(right_line)
                current_file.valid_lines.add(right_line)
                right_line += 1

    _finalize_file()
    return result
