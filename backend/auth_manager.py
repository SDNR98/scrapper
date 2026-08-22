import os
import json
import asyncio
from pathlib import Path
from playwright.async_api import async_playwright

DATA_DIR = Path(__file__).parent.parent / "user_data"
STORAGE_PATH = DATA_DIR / "storage_state.json"
COOKIE_PATH = DATA_DIR / "cookies.json"

DATA_DIR.mkdir(parents=True, exist_ok=True)


class AuthManager:
    """Manages Coursera session authentication via CAUTH cookie or interactive browser login."""

    @staticmethod
    def is_authenticated() -> bool:
        """Check if saved storage state or cookie exists."""
        if STORAGE_PATH.exists() and STORAGE_PATH.stat().st_size > 0:
            try:
                with open(STORAGE_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    cookies = data.get("cookies", [])
                    return any(c.get("name") == "CAUTH" for c in cookies)
            except Exception:
                pass
        return False

    @staticmethod
    def save_cauth_cookie(cauth_value: str) -> str:
        """Save a raw CAUTH cookie value into Playwright storage_state format."""
        cauth_value = cauth_value.strip()
        # Strip cookie name if user pasted "CAUTH=xyz"
        if cauth_value.startswith("CAUTH="):
            cauth_value = cauth_value[6:]

        state = {
            "cookies": [
                {
                    "name": "CAUTH",
                    "value": cauth_value,
                    "domain": ".coursera.org",
                    "path": "/",
                    "expires": -1,
                    "httpOnly": True,
                    "secure": True,
                    "sameSite": "Lax",
                }
            ],
            "origins": []
        }

        with open(STORAGE_PATH, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)

        return str(STORAGE_PATH)

    @staticmethod
    async def launch_interactive_login(log_callback=None) -> bool:
        """Opens headful browser for user to manually sign in to Coursera, then saves session."""
        async with async_playwright() as p:
            if log_callback:
                await log_callback("Launching browser for interactive Coursera login...")

            browser = await p.chromium.launch(headless=False)
            context = await browser.new_context()
            page = await context.new_page()

            await page.goto("https://www.coursera.org/login", wait_until="domcontentloaded")
            if log_callback:
                await log_callback("Browser opened to https://www.coursera.org/login. Please log in to your account in the opened window...")

            # Poll until CAUTH cookie is present or user closes page
            success = False
            for _ in range(300):  # max 5 minutes
                if page.is_closed():
                    break
                
                cookies = await context.cookies()
                cauth = next((c for c in cookies if c["name"] == "CAUTH"), None)
                if cauth:
                    if log_callback:
                        await log_callback("Login successful! Saving session state...")
                    await context.storage_state(path=str(STORAGE_PATH))
                    success = True
                    break

                await asyncio.sleep(1)

            await browser.close()
            return success

    @staticmethod
    def get_storage_state_path() -> str | None:
        """Get path to storage state if it exists."""
        if STORAGE_PATH.exists():
            return str(STORAGE_PATH)
        return None
