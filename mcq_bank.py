import ast
import difflib
import random
import re
from typing import Any, Dict, List, Tuple

MCQ_BANK: List[Dict[str, Any]] = [
    # Category A: Software Testing Fundamentals (4 MCQs)
    {
        "id": "q01",
        "category": "Category A: Software Testing Fundamentals",
        "question": "A Raptee.HV T30 dashboard displays Battery State of Charge (SOC) from 0% to 100%. Using Boundary Value Analysis (BVA), which set of integer inputs best covers the boundaries?",
        "options": [
            {"id": "a", "text": "-1, 0, 1, 99, 100, 101"},
            {"id": "b", "text": "10, 25, 50, 75, 90"},
            {"id": "c", "text": "0, 50, 100 only"},
            {"id": "d", "text": "-50, 0, 150"},
        ],
        "answer": "a",
        "explanation": "BVA tests valid boundaries (0, 100), just inside (1, 99), and just outside (-1, 101).",
    },
    {
        "id": "q02",
        "category": "Category A: Software Testing Fundamentals",
        "question": "After deploying a new firmware build to the QA portal, which test suite should be run FIRST to verify the build is stable enough for deeper testing?",
        "options": [
            {"id": "a", "text": "Smoke testing"},
            {"id": "b", "text": "Full regression testing"},
            {"id": "c", "text": "Load and soak testing"},
            {"id": "d", "text": "Localization testing"},
        ],
        "answer": "a",
        "explanation": "Smoke testing checks critical end-to-end paths first to ensure the build is testable.",
    },
    {
        "id": "q03",
        "category": "Category A: Software Testing Fundamentals",
        "question": "How would you classify a typo in the Raptee.HV company logo on the main booking page versus an unhandled crash when clicking 'Confirm Booking'?",
        "options": [
            {"id": "a", "text": "Logo typo: Low Severity, High Priority; Booking crash: High Severity, High Priority"},
            {"id": "b", "text": "Logo typo: High Severity, Low Priority; Booking crash: Low Severity, High Priority"},
            {"id": "c", "text": "Both are High Severity and Low Priority"},
            {"id": "d", "text": "Severity and Priority always have identical values"},
        ],
        "answer": "a",
        "explanation": "Brand typos have low functional impact (Low Severity) but high visibility (High Priority); booking crashes block core functionality (High Severity & High Priority).",
    },
    {
        "id": "q04",
        "category": "Category A: Software Testing Fundamentals",
        "question": "A test-ride form accepts rider ages between 18 and 75. Under Equivalence Partitioning, which sample set represents one test from each partition (invalid low, valid, invalid high)?",
        "options": [
            {"id": "a", "text": "15, 30, 80"},
            {"id": "b", "text": "18, 19, 75"},
            {"id": "c", "text": "20, 35, 50"},
            {"id": "d", "text": "17, 18, 75"},
        ],
        "answer": "a",
        "explanation": "15 represents <18 (invalid), 30 represents 18-75 (valid), and 80 represents >75 (invalid).",
    },

    # Category B: UI Testing Concepts (4 MCQs)
    {
        "id": "q05",
        "category": "Category B: UI Testing Concepts",
        "question": "Why is responsive and cross-browser UI testing important for a web booking portal?",
        "options": [
            {"id": "a", "text": "Different viewports and browser engines can cause layout clipping, hidden buttons, or CSS/JS incompatibilities"},
            {"id": "b", "text": "It replaces the need for backend API validation"},
            {"id": "c", "text": "It automatically encrypts SQLite database tables"},
            {"id": "d", "text": "It reduces server CPU usage during unit tests"},
        ],
        "answer": "a",
        "explanation": "Rendering engines and screen sizes differ across browsers/devices, causing layout or interaction regressions.",
    },
    {
        "id": "q06",
        "category": "Category B: UI Testing Concepts",
        "question": "In a progressive form, the City dropdown only appears in the DOM 500ms after a valid 10-digit phone number is entered. What should a UI test verify?",
        "options": [
            {"id": "a", "text": "That the section is initially hidden and becomes visible/enabled only after valid 10-digit input"},
            {"id": "b", "text": "That all hidden fields are always submitted even before typing a phone number"},
            {"id": "c", "text": "Only the CSS background color of the page header"},
            {"id": "d", "text": "That the browser reloads the entire page on every keystroke"},
        ],
        "answer": "a",
        "explanation": "Progressive disclosure tests verify initial hidden state, trigger condition, and dynamic visibility.",
    },
    {
        "id": "q07",
        "category": "Category B: UI Testing Concepts",
        "question": "What is a major risk of hardcoding static user emails or booking IDs across repeated automated UI test runs?",
        "options": [
            {"id": "a", "text": "Tests can fail due to stale state, duplicate-record conflicts, or polluted assertions"},
            {"id": "b", "text": "Playwright refuses to launch Chromium if strings are hardcoded"},
            {"id": "c", "text": "HTTPS certificates expire immediately"},
            {"id": "d", "text": "HTML IDs automatically change on every page load"},
        ],
        "answer": "a",
        "explanation": "Static test data causes collisions or false positives when previous test records remain in the database.",
    },
    {
        "id": "q08",
        "category": "Category B: UI Testing Concepts",
        "question": "A modal dialog opens and looks visually fine, yet DevTools Console logs an unhandled `TypeError`. Why should UI automation check console errors?",
        "options": [
            {"id": "a", "text": "Silent JavaScript errors can break analytics, state updates, or downstream actions even when the UI looks normal"},
            {"id": "b", "text": "Console errors automatically fix themselves after 5 seconds"},
            {"id": "c", "text": "Visual appearance proves there are zero runtime bugs in JavaScript"},
            {"id": "d", "text": "Browser console logs are only visible to database administrators"},
        ],
        "answer": "a",
        "explanation": "Attaching a console/pageerror listener catches silent runtime exceptions missed by visual-only checks.",
    },

    # Category C: UI Automation — Selenium & Playwright (4 MCQs)
    {
        "id": "q09",
        "category": "Category C: UI Automation — Selenium & Playwright",
        "question": "Why are explicit waits (`expect(locator).to_be_visible()` or `WebDriverWait`) preferred over `time.sleep(2)` in UI automation?",
        "options": [
            {"id": "a", "text": "Explicit waits poll until the condition is met, making tests both faster and less flaky under varying load"},
            {"id": "b", "text": "Explicit waits disable JavaScript execution on the page"},
            {"id": "c", "text": "`time.sleep()` is only supported in Java, not Python"},
            {"id": "d", "text": "Explicit waits skip checking whether an element exists"},
        ],
        "answer": "a",
        "explanation": "Explicit waits return immediately once ready and wait up to a timeout if the network/UI is slow.",
    },
    {
        "id": "q10",
        "category": "Category C: UI Automation — Selenium & Playwright",
        "question": "Which locator strategy is MOST resilient to minor layout or wrapper `<div>` changes?",
        "options": [
            {"id": "a", "text": "`#rider-phone` or `[data-testid='rider-phone']` / `get_by_role`"},
            {"id": "b", "text": "`/html/body/div[3]/div[2]/form/div[2]/input`"},
            {"id": "c", "text": "`.mt-4 > div:nth-child(2) > input`"},
            {"id": "d", "text": "Clicking fixed screen pixel coordinates `(420, 310)`"},
        ],
        "answer": "a",
        "explanation": "Semantic IDs, test IDs, and ARIA roles survive DOM wrapper refactoring unlike absolute XPaths or pixel coordinates.",
    },
    {
        "id": "q11",
        "category": "Category C: UI Automation — Selenium & Playwright",
        "question": "Your test throws `ElementNotInteractableException` (or Playwright times out waiting for actionability) on `#city-select`. What is the most likely root cause?",
        "options": [
            {"id": "a", "text": "The element is still hidden (`display: none` / `.hidden`), disabled, or covered by another element when clicked"},
            {"id": "b", "text": "The Python interpreter version is too old"},
            {"id": "c", "text": "SQLite does not support `<select>` dropdowns"},
            {"id": "d", "text": "The server returned HTTP 200 OK"},
        ],
        "answer": "a",
        "explanation": "Interacting with an element before its progressive container becomes visible/enabled causes interactability errors.",
    },
    {
        "id": "q12",
        "category": "Category C: UI Automation — Selenium & Playwright",
        "question": "What is the primary purpose of the Page Object Model (POM) design pattern in test automation?",
        "options": [
            {"id": "a", "text": "To encapsulate page locators and user actions in reusable classes, reducing duplication and maintenance effort"},
            {"id": "b", "text": "To replace `pytest` assertions with manual screenshot reviews"},
            {"id": "c", "text": "To bypass authentication headers on REST APIs"},
            {"id": "d", "text": "To store all SQL queries inside HTML templates"},
        ],
        "answer": "a",
        "explanation": "POM separates test logic from page locators/interactions so UI changes only require updating one place.",
    },

    # Category D: REST API Testing Concepts (4 MCQs)
    {
        "id": "q13",
        "category": "Category D: REST API Testing Concepts",
        "question": "A client calls `POST /api/v1/bookings` without the required `X-API-Key` header. Which HTTP status code is most appropriate?",
        "options": [
            {"id": "a", "text": "401 Unauthorized"},
            {"id": "b", "text": "201 Created"},
            {"id": "c", "text": "204 No Content"},
            {"id": "d", "text": "302 Found"},
        ],
        "answer": "a",
        "explanation": "401 indicates missing or invalid authentication credentials.",
    },
    {
        "id": "q14",
        "category": "Category D: REST API Testing Concepts",
        "question": "What is the key difference between `PUT` and `PATCH` in RESTful API design?",
        "options": [
            {"id": "a", "text": "`PUT` replaces the entire target resource, whereas `PATCH` applies a partial update to specific fields"},
            {"id": "b", "text": "`PUT` is read-only like `GET`, whereas `PATCH` deletes resources"},
            {"id": "c", "text": "`PATCH` cannot carry a JSON request body"},
            {"id": "d", "text": "`PUT` always returns 404 Not Found"},
        ],
        "answer": "a",
        "explanation": "PUT performs full replacement; PATCH updates only the supplied fields.",
    },
    {
        "id": "q15",
        "category": "Category D: REST API Testing Concepts",
        "question": "The telemetry API spec defines `soc` as an integer (0-100), but the server returns `{\"soc\": \"85\"}`. Why must API tests validate data types as well as values?",
        "options": [
            {"id": "a", "text": "A string `\"85\"` violates the JSON contract and can break numeric comparisons or typed mobile/frontend consumers"},
            {"id": "b", "text": "JSON does not support numeric types"},
            {"id": "c", "text": "HTTP 200 automatically converts strings to integers in Python"},
            {"id": "d", "text": "String values cannot be logged to stdout"},
        ],
        "answer": "a",
        "explanation": "Schema and type checks (`isinstance(data['soc'], int)`) catch serialization/contract regressions.",
    },
    {
        "id": "q16",
        "category": "Category D: REST API Testing Concepts",
        "question": "Where should API authentication tokens such as `X-API-Key` or `Authorization: Bearer <token>` normally be transmitted?",
        "options": [
            {"id": "a", "text": "In HTTP request headers over HTTPS"},
            {"id": "b", "text": "Hardcoded inside public HTML `<title>` tags"},
            {"id": "c", "text": "As plain URL query parameters logged in browser history"},
            {"id": "d", "text": "Inside the HTTP response status reason phrase"},
        ],
        "answer": "a",
        "explanation": "Headers over TLS keep credentials out of URLs, server access logs, and browser history.",
    },

    # Category E: API Automation with Python pytest & requests (4 MCQs)
    {
        "id": "q17",
        "category": "Category E: API Automation with Python pytest & requests",
        "question": "When using Python `requests`, what does `resp.json()` return for a standard JSON object response?",
        "options": [
            {"id": "a", "text": "A Python `dict` parsed from the response body"},
            {"id": "b", "text": "The raw unparsed HTTP headers string"},
            {"id": "c", "text": "An integer HTTP status code"},
            {"id": "d", "text": "A Playwright `Locator` object"},
        ],
        "answer": "a",
        "explanation": "`resp.json()` deserializes the JSON payload into native Python dicts/lists.",
    },
    {
        "id": "q18",
        "category": "Category E: API Automation with Python pytest & requests",
        "question": "Which `pytest` decorator lets you run one API test function across multiple VIN inputs and expected status codes cleanly?",
        "options": [
            {"id": "a", "text": "`@pytest.mark.parametrize`"},
            {"id": "b", "text": "`@pytest.mark.skip`"},
            {"id": "c", "text": "`@staticmethod`"},
            {"id": "d", "text": "`@pytest.hookimpl`"},
        ],
        "answer": "a",
        "explanation": "`@pytest.mark.parametrize` drives multiple input/expected pairs through a single test function.",
    },
    {
        "id": "q19",
        "category": "Category E: API Automation with Python pytest & requests",
        "question": "Why is asserting ONLY `assert resp.status_code == 200` insufficient for an API test?",
        "options": [
            {"id": "a", "text": "An endpoint can return HTTP 200 while returning wrong values, missing keys, or out-of-range fields like `soc: 145`"},
            {"id": "b", "text": "HTTP 200 always means the database write failed"},
            {"id": "c", "text": "`pytest` ignores status code assertions"},
            {"id": "d", "text": "`requests` throws an exception on HTTP 200"},
        ],
        "answer": "a",
        "explanation": "Robust API tests assert status code, response schema/types, and business invariants.",
    },
    {
        "id": "q20",
        "category": "Category E: API Automation with Python pytest & requests",
        "question": "When testing an endpoint like `/api/v1/ota/status` that can return a transient `503 Service Unavailable`, what is the best practice in Python automation?",
        "options": [
            {"id": "a", "text": "Specify a request `timeout` and retry in a bounded loop until `200` or max attempts are exhausted"},
            {"id": "b", "text": "Use an infinite `while True:` loop with no timeout"},
            {"id": "c", "text": "Treat `503` as identical to `200` in your assertion"},
            {"id": "d", "text": "Disable all assertions inside the test"},
        ],
        "answer": "a",
        "explanation": "Bounded retries with request timeouts handle transient 503s without hanging the test suite forever.",
    },
]


def get_candidate_mcqs(session_id: str) -> List[Dict[str, Any]]:
    """Return all 20 MCQs with deterministic per-session shuffled options and NO answers."""
    out = []
    for q in MCQ_BANK:
        opts = [{"id": o["id"], "text": o["text"]} for o in q["options"]]
        rng = random.Random(f"{session_id or 'default'}:{q['id']}")
        rng.shuffle(opts)
        out.append(
            {
                "id": q["id"],
                "category": q["category"],
                "question": q["question"],
                "options": opts,
            }
        )
    return out


def grade_mcqs(mcq_answers: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """Auto-grade 20 MCQs server-side. Returns (score_out_of_20, per_question_breakdown)."""
    answers = mcq_answers if isinstance(mcq_answers, dict) else {}
    score = 0
    breakdown: Dict[str, Any] = {}
    for q in MCQ_BANK:
        qid = q["id"]
        chosen = str(answers.get(qid, "") or "").strip()
        correct = q["answer"]
        is_correct = chosen == correct
        if is_correct:
            score += 1
        breakdown[qid] = {
            "chosen": chosen,
            "correct": correct,
            "is_correct": is_correct,
        }
    return score, breakdown


# --- AST Sandbox Validation & Evaluator Code Signals ---
FORBIDDEN_IMPORTS = {
    "os",
    "subprocess",
    "shutil",
    "socket",
    "ctypes",
    "importlib",
    "pathlib",
    "multiprocessing",
    "pty",
    "fcntl",
    "winreg",
}
FORBIDDEN_CALLS = {"eval", "exec", "__import__", "compile", "open", "system", "popen"}


def check_ast_sandbox_safety(code: str) -> Tuple[bool, str]:
    """Validate candidate code via AST before execution to block unsafe filesystem/process calls."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        # Allow pytest to report syntax errors naturally, or return cleanly
        return True, ""

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                if root_mod in FORBIDDEN_IMPORTS:
                    return False, f"Restricted module import blocked by sandbox: '{root_mod}'"
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                root_mod = node.module.split(".")[0]
                if root_mod in FORBIDDEN_IMPORTS:
                    return False, f"Restricted module import blocked by sandbox: '{root_mod}'"
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                return False, f"Restricted builtin call blocked by sandbox: '{node.func.id}()'"
            if isinstance(node.func, ast.Attribute) and node.func.attr in {"system", "popen", "rmtree", "unlink", "remove"}:
                return False, f"Restricted method call blocked by sandbox: '.{node.func.attr}()'"
    return True, ""


def analyze_code_ast(code: str) -> Dict[str, Any]:
    """Run AST & pattern inspection on candidate code for the evaluator dashboard."""
    assertions_count = 0
    sleep_calls = 0
    syntax_valid = True
    implemented_functions: List[str] = []

    try:
        tree = ast.parse(code)
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                assertions_count += 1
            elif isinstance(node, ast.Call):
                if (
                    isinstance(node.func, ast.Attribute)
                    and node.func.attr == "sleep"
                ) or (isinstance(node.func, ast.Name) and node.func.id == "sleep"):
                    sleep_calls += 1
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                non_pass = [
                    stmt
                    for stmt in node.body
                    if not isinstance(stmt, ast.Pass)
                    and not (
                        isinstance(stmt, ast.Expr)
                        and isinstance(stmt.value, ast.Constant)
                        and isinstance(stmt.value.value, str)
                    )
                ]
                if non_pass:
                    implemented_functions.append(node.name)
    except SyntaxError:
        syntax_valid = False

    has_explicit_wait = bool(
        re.search(r"(expect\s*\(|wait_for_selector\s*\(|wait_for\s*\(|WebDriverWait\s*\()", code)
    )
    has_missing_city_check = (
        "test_ui_missing_city_validation" in implemented_functions
        and ("UNDEFINED_CITY" in code or "#city-select" in code or "#booking-banner" in code)
    )

    return {
        "syntax_valid": syntax_valid,
        "assertions_count": assertions_count,
        "explicit_waits": has_explicit_wait,
        "time_sleep_count": sleep_calls,
        "time_sleep_warning": sleep_calls > 0,
        "implemented_functions": implemented_functions,
        "covers_telemetry": "/api/v1/telemetry" in code and "test_api_vehicle_telemetry" in implemented_functions,
        "covers_valid_booking": "#rider-name" in code and "#rider-phone" in code and "#progressive-section" in code,
        "covers_missing_city": has_missing_city_check,
    }


def _normalize_code_for_similarity(code: str) -> str:
    lines = []
    for line in code.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        lines.append(s)
    return "\n".join(lines)


def compute_similarity_flags(
    target_id: str,
    target_code: str,
    all_rows: List[Dict[str, Any]],
    threshold: float = 0.85,
) -> List[Dict[str, Any]]:
    """Flag peer submissions whose normalized code exceeds 85% similarity."""
    norm_target = _normalize_code_for_similarity(target_code)
    if len(norm_target) < 120:
        return []

    matches = []
    for row in all_rows:
        other_id = row["submission_id"]
        if other_id == target_id:
            continue
        norm_other = _normalize_code_for_similarity(row.get("code", ""))
        if len(norm_other) < 120:
            continue
        ratio = difflib.SequenceMatcher(None, norm_target, norm_other).ratio()
        if ratio > threshold:
            matches.append(
                {
                    "peer_submission_id": other_id,
                    "peer_name": row.get("candidate_name", ""),
                    "similarity_pct": round(ratio * 100, 1),
                }
            )
    return matches
