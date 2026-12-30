---
last_mapped_commit: 93b39b156ff3c7f776901ed09d7b5dbede5510dd
last_mapped_at: 2026-12-21
---
# Testing Patterns

**Analysis Date:** 2026-12-21

## Test Framework

**Runner:**
- unittest (Python standard library)
- No pytest, vitest, or other test frameworks
- Config: Tests are discoverable via standard test file naming (`test_*.py`)

**Assertion Library:**
- unittest.TestCase assertion methods (`assertEqual`, `assertRaisesRegex`, `assertTrue`, `assertFalse`, `assertIn`, `assertNotIn`, `assertNotEqual`, `assertIsNone`, `assertIsNotNone`)

**Run Commands:**
```bash
python -m unittest discover              # Run all tests
python -m unittest tests.test_factory    # Run specific test module
python -m unittest tests.test_factory.ConfigTests  # Run specific test class
python -m unittest tests.test_factory.ConfigTests.test_rejects_claude_aliases_and_incomplete_routing  # Run specific test
```

## Test File Organization

**Location:**
- `/tests/test_factory.py` — one of many test modules under `tests/test_*.py`
- Tests and implementation are separated (not co-located)

**Naming:**
- Module: `test_factory.py`
- Classes: `ConfigTests`, `LocalFactoryTests`, `GateUnitTests`
- Methods: `test_*` following unittest convention

**Structure:**
```
tests/
└── test_factory.py
    ├── ConfigTests (3 test methods)
    ├── LocalFactoryTests (17 test methods)
    └── GateUnitTests (2 test methods)
```

## Test Structure

**Suite Organization:**
```python
# Pattern from tests/test_factory.py
class ConfigTests(unittest.TestCase):
    def test_rejects_claude_aliases_and_incomplete_routing(self):
        original = json.loads((ROOT / "factory" / "config.json").read_text())
        with tempfile.TemporaryDirectory() as path:
            factory = Path(path)
            for bad in ("fable", "opus", "sonnet", "haiku"):
                config = copy.deepcopy(original)
                config["models"]["intake"] = bad
                (factory / "config.json").write_text(json.dumps(config))
                with self.subTest(model=bad), self.assertRaisesRegex(ValueError, "Claude alias"):
                    load_config(factory)
```

**Patterns:**
- **Setup:** `setUp()` method in `LocalFactoryTests` creates isolated git repo in temp directory
  ```python
  def setUp(self):
      self.temp = tempfile.TemporaryDirectory(prefix="copilot-factory-test-")
      self.repo = Path(self.temp.name) / "repo"
      self.repo.mkdir()
      # ... initialize bare git repo, copy factory files, mock GitHub ...
  ```

- **Teardown:** `tearDown()` releases file locks and cleans temp directory
  ```python
  def tearDown(self):
      for lock in self.ns["_locks"].values():
          lock.close()
      self.temp.cleanup()
  ```

- **Assertion Pattern:** Direct assertions with helpful messages
  ```python
  self.assertEqual(job["agents"]["stages"]["builder"], "gpt-6.2-sol")
  self.assertIn("GATE: FAIL", result.stdout)
  self.assertRaisesRegex(self.ns["Refused"], "gate didn't pass")
  ```

- **Subtests:** Use `self.subTest()` for parameterized test variants
  ```python
  for bad in ("fable", "opus", "sonnet", "haiku"):
      with self.subTest(model=bad), self.assertRaisesRegex(ValueError, "Claude alias"):
          load_config(factory)
  ```

## Mocking

**Framework:** unittest.mock (Mock, patch from standard library)

**Patterns:**
```python
# Pattern 1: Mock GitHub API calls
self.ns["fetch_issue"] = Mock(return_value=self.issue)
self.ns["gh"] = Mock(return_value="")
self.ns["gh_json"] = Mock()

# Pattern 2: Return specific values
self.ns["operator"] = lambda: "operator"
self.ns["gh_json"].return_value = [{"number": 9, "url": "..."}]

# Pattern 3: Assert not called
self.ns["gh"].assert_not_called()

# Pattern 4: Check call arguments
self.assertFalse(any(call.args[:2] == ("pr", "merge") for call in self.ns["gh"].call_args_list))
```

**What to Mock:**
- GitHub API functions: `fetch_issue`, `gh`, `gh_json`
  - Prevents remote GitHub calls during tests
  - Allows injecting specific responses for scenario testing
- File system isolation: Use `tempfile.TemporaryDirectory()` instead of mocking filesystem

**What NOT to Mock:**
- Local git operations: Tests run actual `git` subprocess commands
- File I/O: Tests read/write actual JSON files in temp directories
- Path operations: Real pathlib.Path usage for navigating test isolation
- Job state transitions: Real state machine logic is tested end-to-end

## Fixtures and Factories

**Test Data:**
```python
# Pattern from tests/test_factory.py
self.issue = {
    "number": 7, "title": "Add useful feature", "body": "Build a feature.",
    "author": {"login": "author"}, "labels": [{"name": "factory"}],
    "state": "OPEN", "url": "https://github.com/example/project/issues/7",
    "comments": [],
}
self.ns["fetch_issue"] = Mock(return_value=self.issue)
```

**Location:**
- Fixtures defined in `setUp()` method of each test class
- Reused across all tests in that class via `self.issue`, `self.repo`, `self.factory`, `self.ns`

**Job Pipeline Fixtures** (in `LocalFactoryTests`):
- `create()` — creates a job and returns its ID
- `accepted()` — creates job, accepts it via intake.md, routes agents
- `built()` — creates accepted job, builds code, creates PR
- `gated()` — creates built job, runs gate checks
- `reviews()` — creates reviews for a job

## Coverage

**Requirements:** No coverage tool configured; no enforcement rules

**View Coverage:**
- Not configured; run `python -m coverage run -m unittest` if needed

## Test Types

**Unit Tests:**
- **Config validation:** `ConfigTests` class (3 tests)
  - Tests `load_config()` from `factory/bin/_config.py`
  - Verifies invalid configurations are rejected
  - Scope: Configuration schema and validation logic only
  - File: `tests/test_factory.py` lines 29-51

- **Gate logic:** `GateUnitTests` class (2 tests)
  - Tests protected path detection and usage tracking in gate
  - Mocks git operations, tests helper functions
  - Scope: Path matching and cost calculation logic
  - File: `tests/test_factory.py` lines 317-328

**Integration Tests:**
- **Full job lifecycle:** `LocalFactoryTests` class (17 tests)
  - Tests complete factory pipeline: intake → spec → build → gate → review → approve → merge
  - Scope: End-to-end job state machine, GitHub interactions, git worktree operations
  - Runs actual subprocess commands (`git`, `python factory/bin/route`, `python factory/bin/gate`)
  - Uses real `.gitignore`, temporary git repos, actual worktree state
  - Heavily mocked GitHub API (fetch_issue, gh_json)
  - File: `tests/test_factory.py` lines 56-315
  - Examples:
    - `test_complete_local_pipeline_escalates_for_human_merge()` — full happy path
    - `test_failed_gate_cannot_advance_to_review()` — gate failure blocks review
    - `test_stale_gate_refuses_review()` — commit changed after gate fails

**E2E Tests:**
- Not present (integration tests are most end-to-end)
- Live GitHub interaction is NOT tested; uses mocks instead
- Dispatching to Copilot CLI is tested via `--print` mode (prints argv without running)

## Common Patterns

**Async Testing:**
- Not applicable (no async code in factory)

**Error Testing:**
```python
# Pattern 1: assertRaisesRegex
with self.assertRaisesRegex(ValueError, "Claude alias"):
    load_config(factory)

# Pattern 2: assertRaisesRegex with custom exception
with self.assertRaisesRegex(self.ns["Refused"], "gate didn't pass"):
    self.ns["advance"](self.ns["sync"](job), "review")

# Pattern 3: Check exit codes on subprocess
result = subprocess.run([...], capture_output=True, text=True)
self.assertNotEqual(result.returncode, 0)
self.assertIn("expected error message", result.stderr)
```

**Subprocess Testing:**
```python
# Pattern: Run actual subprocess and check output
result = subprocess.run(
    [sys.executable, str(self.factory / "bin" / "gate"), self.id],
    cwd=self.repo, capture_output=True, text=True,
    env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
)
self.assertEqual(result.returncode, 0, result.stderr)
self.assertIn("GATE: PASS", result.stdout)
```

**File System Testing:**
```python
# Pattern 1: Write test files for subprocess to read
(self.folder / "intake.md").write_text(
    "DECISION: ACCEPT\nRISK: low\nSURFACES: none\nRESCOPED: no\n\n## Scope\nFeature.\n"
)

# Pattern 2: Verify output files exist
self.assertTrue((self.folder / "job.json").exists())
job = json.loads((self.folder / "job.json").read_text())

# Pattern 3: Check file contents
text = (self.folder / "issue.md").read_text()
self.assertIn("> Quoted issue body", text)
```

**Git Testing:**
```python
# Pattern: Run git commands in worktree and verify results
def git(self, *args, cwd=None):
    result = subprocess.run(["git", *args], cwd=cwd or self.repo,
                            capture_output=True, text=True)
    if result.returncode:
        raise AssertionError(result.stderr or result.stdout)
    return result.stdout.strip()

# Usage:
commit = self.git("rev-parse", "HEAD", cwd=job["worktree"])
self.git("add", "app.txt", cwd=job["worktree"])
self.git("commit", "-qm", "Add feature", cwd=job["worktree"])
```

**Output Capture Testing:**
```python
# Pattern: Redirect stdout to capture command output
import io
import contextlib

output = io.StringIO()
with contextlib.redirect_stdout(output):
    self.ns["cmd_create"]("7")
job_id = output.getvalue().strip()
```

**State Machine Testing:**
```python
# Pattern: Verify illegal state transitions are refused
job = self.create()  # job starts in "intake" stage
with self.assertRaisesRegex(self.ns["Refused"], "not a legal transition"):
    self.ns["advance"](job, "review")  # skip to review without build/gate

# Pattern: Verify legal transitions succeed
job = self.gated()  # job in "gate" stage after checks pass
job = self.ns["advance"](self.reviews(job), "approve")  # transition to approve
self.assertEqual(job["stage"], "approve")
```

---

*Testing analysis: 2026-12-21*
