#!/usr/bin/env python3
"""Capture the login page and authenticated panel without submitting schedules."""

import argparse
from pathlib import Path
from typing import Optional, Sequence

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

try:
    from selenium import webdriver
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
except ImportError:
    webdriver = None


INSTALL_MESSAGE = "请安装 playwright：pip install playwright && playwright install chromium"
VIEWPORT = {"width": 1440, "height": 900}
TIMEOUT_MS = 30_000


def capture_playwright(url: str, token: Optional[str], out: Path) -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            context = browser.new_context(viewport=VIEWPORT, device_scale_factor=2)
            page = context.new_page()
            page.goto(url, wait_until="networkidle", timeout=TIMEOUT_MS)
            page.locator("input[type='password']").wait_for(state="visible")
            page.evaluate("document.fonts.ready")
            page.screenshot(path=str(out / "01-login.png"))

            if not token:
                return

            page.locator("input[type='password']").fill(token)
            page.get_by_role("button", name="进入面板").click()
            page.locator("#new").wait_for(state="visible")
            page.locator("#history").wait_for(state="visible")
            page.evaluate("document.fonts.ready")
            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=str(out / "02-dashboard.png"))

            for selector, filename in (
                ("#new", "03-schedule.png"),
                ("#history", "04-history.png"),
            ):
                section = page.locator(selector)
                section.evaluate("element => element.scrollIntoView({block: 'start'})")
                page.screenshot(path=str(out / filename))
        finally:
            browser.close()


def capture_selenium(url: str, token: Optional[str], out: Path) -> None:
    options = webdriver.ChromeOptions()
    options.add_argument("--headless=new")
    options.add_argument("--window-size=1440,900")
    driver = webdriver.Chrome(options=options)
    try:
        driver.execute_cdp_cmd(
            "Emulation.setDeviceMetricsOverride",
            {**VIEWPORT, "deviceScaleFactor": 2, "mobile": False},
        )
        wait = WebDriverWait(driver, TIMEOUT_MS / 1000)
        driver.get(url)
        password = wait.until(
            lambda current: current.find_element(By.CSS_SELECTOR, "input[type='password']")
        )
        driver.execute_script("return document.fonts.ready")
        driver.save_screenshot(str(out / "01-login.png"))

        if not token:
            return

        password.send_keys(token)
        driver.find_element(By.CSS_SELECTOR, "button[type='submit']").click()
        wait.until(lambda current: current.find_element(By.ID, "new").is_displayed())
        wait.until(lambda current: current.find_element(By.ID, "history").is_displayed())
        driver.execute_script("return document.fonts.ready")
        driver.execute_script("window.scrollTo(0, 0)")
        driver.save_screenshot(str(out / "02-dashboard.png"))

        for element_id, filename in (
            ("new", "03-schedule.png"),
            ("history", "04-history.png"),
        ):
            section = driver.find_element(By.ID, element_id)
            driver.execute_script(
                "arguments[0].scrollIntoView({block: 'start'});", section
            )
            driver.save_screenshot(str(out / filename))
    finally:
        driver.quit()


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True, help="panel base URL")
    parser.add_argument("--token", help="panel token; omit to capture only the login page")
    parser.add_argument(
        "--out", type=Path, default=Path("docs/screenshots"), help="output directory"
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    if sync_playwright is None and webdriver is None:
        print(INSTALL_MESSAGE)
        return 1

    args.out.mkdir(parents=True, exist_ok=True)
    if sync_playwright is not None:
        capture_playwright(args.url, args.token, args.out)
    else:
        capture_selenium(args.url, args.token, args.out)

    filenames = ["01-login.png"]
    if args.token:
        filenames.extend(["02-dashboard.png", "03-schedule.png", "04-history.png"])
    for filename in filenames:
        print(args.out / filename)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())