# Raptee.HV QA Intern Assessment — Evaluator Answer Key & Rubric

**Total Score: 50 Marks**
- **Section 1 (20 Technical MCQs):** 20 Marks (Auto-graded on submission)
- **Section 2 (Hands-On Automation Task):** 20 Marks (AST signals + manual review)
- **Section 3 (Practical QA Scenario & Bug Report):** 10 Marks (Manual review)

---

## Section 1 — Technical MCQs Answer Key (20 Questions, 1 Mark Each)

### Category A: Software Testing Fundamentals
1. **Q1 (BVA for 0–100% SOC):** `-1, 0, 1, 99, 100, 101` *(Option A)* — Tests exact boundaries, just inside, and just outside valid limits.
2. **Q2 (First suite on new build):** `Smoke testing` *(Option A)* — Validates core critical paths before deeper regression.
3. **Q3 (Severity vs Priority):** `Logo typo: Low Severity, High Priority; Booking crash: High Severity, High Priority` *(Option A)*.
4. **Q4 (Equivalence Partitioning for age 18–75):** `15, 30, 80` *(Option A)* — One representative from `<18`, `18–75`, and `>75`.

### Category B: UI Testing Concepts
5. **Q5 (Cross-browser/responsive testing):** `Different viewports and browser engines can cause layout clipping, hidden buttons, or CSS/JS incompatibilities` *(Option A)*.
6. **Q6 (Progressive form 500ms reveal):** `That the section is initially hidden and becomes visible/enabled only after valid 10-digit input` *(Option A)*.
7. **Q7 (Hardcoded static test data risk):** `Tests can fail due to stale state, duplicate-record conflicts, or polluted assertions` *(Option A)*.
8. **Q8 (Browser console errors):** `Silent JavaScript errors can break analytics, state updates, or downstream actions even when the UI looks normal` *(Option A)*.

### Category C: UI Automation — Selenium & Playwright
9. **Q9 (Explicit waits vs `time.sleep`):** `Explicit waits poll until the condition is met, making tests both faster and less flaky under varying load` *(Option A)*.
10. **Q10 (Resilient locators):** `#rider-phone` or `[data-testid='rider-phone']` / `get_by_role` *(Option A)*.
11. **Q11 (`ElementNotInteractableException` root cause):** `The element is still hidden (display: none / .hidden), disabled, or covered by another element when clicked` *(Option A)*.
12. **Q12 (Page Object Model purpose):** `To encapsulate page locators and user actions in reusable classes, reducing duplication and maintenance effort` *(Option A)*.

### Category D: REST API Testing Concepts
13. **Q13 (Missing `X-API-Key`):** `401 Unauthorized` *(Option A)*.
14. **Q14 (`PUT` vs `PATCH`):** `PUT replaces the entire target resource, whereas PATCH applies a partial update to specific fields` *(Option A)*.
15. **Q15 (JSON data-type validation `"85"` vs `85`):** `A string "85" violates the JSON contract and can break numeric comparisons or typed mobile/frontend consumers` *(Option A)*.
16. **Q16 (Auth token transmission):** `In HTTP request headers over HTTPS` *(Option A)*.

### Category E: API Automation with Python `pytest` & `requests`
17. **Q17 (`resp.json()`):** `A Python dict parsed from the response body` *(Option A)*.
18. **Q18 (Data-driven decorator):** `@pytest.mark.parametrize` *(Option A)*.
19. **Q19 (Beyond `status_code == 200`):** `An endpoint can return HTTP 200 while returning wrong values, missing keys, or out-of-range fields like soc: 145` *(Option A)*.
20. **Q20 (Transient `503` handling):** `Specify a request timeout and retry in a bounded loop until 200 or max attempts are exhausted` *(Option A)*.

---

## Section 2 — Hands-On Automation Coding Rubric (20 Marks)

- **Seeded Target Behavior:**
  - Entering 10 digits in `#rider-phone` reveals `#progressive-section` after **500ms**.
  - Valid submission displays `#booking-banner` with `"Booking Confirmed for <Name> in <City>!"` and `#booking-ref` (`RPT-BK-XXXX`), persisted to `/api/v1/bookings/<booking_id>`.
  - **Intentional Defect:** Submitting with `#city-select` left unselected (`""`) is **not** blocked and confirms with `"Booking Confirmed for <Name> in UNDEFINED_CITY!"`.
- **Suggested Scoring:**
  - `test_api_vehicle_telemetry` (5 Marks): Calls `/api/v1/telemetry/RPT30IND2026001`, asserts `200`, `vin`, `0 <= soc <= 100`, `mode`.
  - `test_ui_valid_test_ride_booking` (9 Marks): Navigates to Section 2 (`#nav-sec-2`), uses explicit wait (`expect(...)` / `WebDriverWait`, **0 `time.sleep` calls**), selects city & mode, verifies `#booking-banner` and optionally `GET /api/v1/bookings/<id>`.
  - `test_ui_missing_city_validation` (6 Marks): Tests empty `#city-select`, detects missing validation / `UNDEFINED_CITY` defect.
- See `reference_solution_tests.py` for the full executable solution.

---

## Section 3 — Practical QA Scenario Rubric (10 Marks)

### Question 1: "Max 3 Emergency Contacts" Test Cases (6 Marks — 2 Marks each)
1. **Positive:** User starts with 0 contacts -> adds 1st, 2nd, and 3rd valid 10-digit emergency contacts -> all 3 save successfully and appear in the contact list.
2. **Boundary:** With 2 contacts saved, adding the 3rd contact succeeds (at exact upper boundary `3`); attempting to add a 4th contact (`3 + 1`) is blocked with a clear limit message / disabled Add button.
3. **Negative:** Attempting to add a duplicate phone number, empty name, or invalid/non-10-digit phone number is rejected with a validation error without incrementing count.

### Question 2: Structured Defect Report for Section 2 (4 Marks)
- **Title:** Booking succeeds with `UNDEFINED_CITY` when Preferred City is left unselected
- **Severity:** High (or Medium-High — UI Validation Bypass)
- **Steps to Reproduce:**
  1. Open Section 2 ("Book a T30 Test Ride").
  2. Enter a valid Full Name and 10-digit Mobile Number; wait for `#progressive-section` to appear.
  3. Leave `#city-select` at `-- Select City --` (`""`) and click `Confirm Test Ride Booking` (`#submit-btn`).
- **Expected Result:** Form submission should be blocked with a client/server validation prompt asking the user to select a city.
- **Actual Result:** Submission succeeds (`201 Created`) and `#booking-banner` displays `"Booking Confirmed for <Name> in UNDEFINED_CITY!"`.
