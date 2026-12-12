import os
import requests
import urllib3
from playwright.sync_api import sync_playwright, expect

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

BASE_URL = os.environ.get("PORTAL_BASE_URL", "http://127.0.0.1:5000")

session = requests.Session()
session.verify = False


def test_api_vehicle_telemetry():
    resp = session.get(f"{BASE_URL}/api/v1/telemetry/RPT30IND2026001", timeout=5)
    assert resp.status_code == 200
    data = resp.json()
    assert data["vin"] == "RPT30IND2026001"
    assert isinstance(data["soc"], int) and 0 <= data["soc"] <= 100
    assert data["mode"] == "Sprint"


def test_ui_valid_test_ride_booking():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(ignore_https_errors=True)
        page = context.new_page()
        page.goto(BASE_URL)
        page.click("#nav-sec-2")
        page.fill("#rider-name", "Aarav QA")
        page.fill("#rider-phone", "9876543210")
        expect(page.locator("#progressive-section")).to_be_visible(timeout=5000)
        page.select_option("#city-select", "Chennai")
        page.select_option("#ride-mode", "Sprint")
        page.click("#submit-btn")
        expect(page.locator("#booking-banner")).to_be_visible(timeout=5000)
        banner_text = page.locator("#booking-banner-msg").inner_text()
        assert "Booking Confirmed for Aarav QA in Chennai!" in banner_text
        booking_id = page.locator("#booking-ref").inner_text().strip()
        assert booking_id.startswith("RPT-BK-")
        api_resp = session.get(f"{BASE_URL}/api/v1/bookings/{booking_id}", timeout=5)
        assert api_resp.status_code == 200
        assert api_resp.json()["city"] == "Chennai"
        browser.close()


def test_ui_missing_city_validation():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(ignore_https_errors=True)
        page = context.new_page()
        page.goto(BASE_URL)
        page.click("#nav-sec-2")
        page.fill("#rider-name", "Bug Hunter")
        page.fill("#rider-phone", "9988776655")
        expect(page.locator("#progressive-section")).to_be_visible(timeout=5000)
        # Leave #city-select empty ("") and submit
        page.click("#submit-btn")
        expect(page.locator("#booking-banner")).to_be_visible(timeout=5000)
        # Confirms the intentional seeded defect: missing city is accepted as UNDEFINED_CITY
        assert "UNDEFINED_CITY" in page.locator("#booking-banner-msg").inner_text()
        browser.close()
