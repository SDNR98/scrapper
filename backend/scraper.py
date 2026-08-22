import re
import json
import random
import asyncio
import requests
from typing import Callable, Optional, Dict, Any, List
from playwright.async_api import async_playwright, Page, Response
from backend.auth_manager import AuthManager
from backend.formatter import CourseFormatter


class CourseraScraper:
    """Automates Coursera course navigation and extracts transcripts, readings, and course syllabus with direct API priority."""

    def __init__(self, course_url: str, log_callback: Optional[Callable[[str], None]] = None):
        self.course_url = course_url.strip()
        self.log_callback = log_callback
        self.course_slug = self._extract_slug(self.course_url)
        self.course_id = None

    def _extract_slug(self, url: str) -> str:
        """Extracts the course slug from a Coursera URL."""
        match = re.search(r"coursera\.org/learn/([^/?#]+)", url)
        if match:
            return match.group(1)
        clean_url = url.split("?")[0].rstrip("/")
        return clean_url.split("/")[-1]

    async def _log(self, message: str):
        if self.log_callback:
            if asyncio.iscoroutinefunction(self.log_callback):
                await self.log_callback(message)
            else:
                self.log_callback(message)
        try:
            print(f"[SCRAPER] {message}")
        except UnicodeEncodeError:
            safe_msg = message.encode("ascii", errors="replace").decode("ascii")
            print(f"[SCRAPER] {safe_msg}")

    def _get_auth_cookies(self) -> Dict[str, str]:
        """Loads auth cookies from storage_state.json if available."""
        cookies = {}
        storage_path = AuthManager.get_storage_state_path()
        if storage_path:
            try:
                with open(storage_path, "r", encoding="utf-8") as f:
                    state = json.load(f)
                    for c in state.get("cookies", []):
                        cookies[c["name"]] = c["value"]
            except Exception:
                pass
        return cookies

    def _fetch_course_structure_via_api(self) -> Optional[Dict[str, Any]]:
        """Queries Coursera's official API for syllabus and course ID."""
        cookies = self._get_auth_cookies()
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

        # Fetch Course ID
        try:
            info_url = f"https://www.coursera.org/api/onDemandCourses.v1?q=slug&slug={self.course_slug}"
            r_info = requests.get(info_url, headers=headers, cookies=cookies, timeout=8)
            if r_info.status_code == 200:
                elements = r_info.json().get("elements", [])
                if elements and "id" in elements[0]:
                    self.course_id = elements[0]["id"]
        except Exception as e:
            print(f"[SCRAPER] Course ID fetch error: {e}")

        # Fetch Syllabus & Modules
        url = f"https://www.coursera.org/api/onDemandCourseMaterials.v2/?q=slug&slug={self.course_slug}&includes=modules,lessons,items"
        
        for attempt in range(3):
            try:
                r = requests.get(url, headers=headers, cookies=cookies, timeout=12)
                if r.status_code == 429 or "too-many-requests" in r.text:
                    print(f"[SCRAPER] API Rate-limited (429). Retrying in {(attempt + 1) * 4}s...")
                    import time
                    time.sleep((attempt + 1) * 4)
                    continue

                if r.status_code != 200:
                    return None

                data = r.json()
                linked = data.get("linked", {})
                modules = linked.get("onDemandCourseMaterialModules.v1", [])
                lessons = linked.get("onDemandCourseMaterialLessons.v1", [])
                items = linked.get("onDemandCourseMaterialItems.v2", []) or linked.get("onDemandCourseMaterialItems.v1", [])

                if not modules:
                    return None

                modules_list = []
                for mod_idx, mod in enumerate(modules, start=1):
                    mod_name = mod.get("name", f"Module {mod_idx}")
                    mod_lesson_ids = set(mod.get("lessonIds", []))
                    
                    # Filter items for this module
                    mod_items_raw = [it for it in items if it.get("lessonId") in mod_lesson_ids]
                    
                    parsed_items = []
                    for it in mod_items_raw:
                        item_name = it.get("name", "Untitled")
                        content_summary = it.get("contentSummary", {})
                        type_name = content_summary.get("typeName", "item")
                        item_id = it.get("id", "")
                        item_slug = it.get("slug", "")

                        if type_name == "lecture":
                            item_type = "video"
                            item_url = f"https://www.coursera.org/learn/{self.course_slug}/lecture/{item_id}/{item_slug}"
                        elif type_name in ["supplement", "resource"]:
                            item_type = "reading"
                            item_url = f"https://www.coursera.org/learn/{self.course_slug}/supplement/{item_id}/{item_slug}"
                        elif "quiz" in type_name or "exam" in type_name:
                            item_type = "quiz"
                            item_url = f"https://www.coursera.org/learn/{self.course_slug}/exam/{item_id}/{item_slug}"
                        else:
                            item_type = "item"
                            item_url = f"https://www.coursera.org/learn/{self.course_slug}/item/{item_id}"

                        parsed_items.append({
                            "title": item_name,
                            "type": item_type,
                            "url": item_url,
                            "id": item_id
                        })

                    modules_list.append({
                        "title": mod_name,
                        "week": mod_idx,
                        "items": parsed_items
                    })

                # Title
                course_title = self.course_slug.replace("-", " ").title()
                if self.course_id:
                    try:
                        elements = r_info.json().get("elements", [])
                        if elements and "name" in elements[0]:
                            course_title = elements[0]["name"]
                    except Exception:
                        pass

                return {
                    "slug": self.course_slug,
                    "title": course_title,
                    "modules": modules_list
                }

            except Exception as e:
                print(f"[SCRAPER] API syllabus fetch error: {e}")

        return None

    def _fetch_video_transcript_via_api(self, item_id: str) -> Optional[str]:
        """Directly fetches video subtitle transcript from Coursera API if item is a video lecture."""
        if not self.course_id or not item_id:
            return None

        cookies = self._get_auth_cookies()
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        v_url = f"https://www.coursera.org/api/onDemandLectureVideos.v1/{self.course_id}~{item_id}?includes=video"

        try:
            r = requests.get(v_url, headers=headers, cookies=cookies, timeout=8)
            if r.status_code == 200:
                data = r.json()
                linked = data.get("linked", {})
                videos = linked.get("onDemandVideos.v1", [])
                if videos:
                    v0 = videos[0]
                    sub_txt = v0.get("subtitlesTxt", {})
                    sub_vtt = v0.get("subtitlesVtt", {})
                    sub_reg = v0.get("subtitles", {})

                    sub_url = sub_txt.get("en") or sub_vtt.get("en") or sub_reg.get("en")
                    if not sub_url and sub_txt:
                        sub_url = list(sub_txt.values())[0]
                    if not sub_url and sub_vtt:
                        sub_url = list(sub_vtt.values())[0]
                    if not sub_url and sub_reg:
                        sub_url = list(sub_reg.values())[0]

                    if sub_url:
                        full_sub_url = f"https://www.coursera.org{sub_url}" if sub_url.startswith("/") else sub_url
                        r_sub = requests.get(full_sub_url, headers=headers, cookies=cookies, timeout=10)
                        if r_sub.status_code == 200 and r_sub.text:
                            raw_text = r_sub.text.strip()
                            if "WEBVTT" in raw_text or "-->" in raw_text:
                                return CourseFormatter.clean_vtt_transcript(raw_text)
                            return raw_text
        except Exception as e:
            print(f"[SCRAPER] Direct video API error for {item_id}: {e}")

        return None

    async def run(self) -> Dict[str, Any]:
        """Main entrypoint to scrape complete course content."""
        storage_path = AuthManager.get_storage_state_path()
        if not storage_path:
            await self._log("Warning: No active session cookie found. Scraping in guest mode...")

        # 1. Query Coursera API for 100% complete syllabus
        await self._log("Querying Coursera API for course modules & items...")
        api_structure = self._fetch_course_structure_via_api()

        if api_structure and api_structure.get("modules"):
            await self._log(f"API Success! Discovered {len(api_structure['modules'])} modules and total {sum(len(m['items']) for m in api_structure['modules'])} items.")
            course_data = api_structure
        else:
            await self._log("API fetch yielded 0 items. Falling back to Playwright web navigation...")
            course_data = await self._fallback_playwright_discovery(storage_path)

        # 2. Scrape content for each item
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context_kwargs = {}
            if storage_path:
                context_kwargs["storage_state"] = storage_path

            context = await browser.new_context(**context_kwargs)
            page = await context.new_page()

            try:
                for mod_idx, mod in enumerate(course_data.get("modules", []), start=1):
                    await self._log(f"\n--- Scraping Content for Module {mod_idx}: '{mod['title']}' ({len(mod['items'])} items) ---")
                    
                    for item_idx, item in enumerate(mod.get("items", []), start=1):
                        item_title = item["title"]
                        item_type = item["type"]
                        item_url = item["url"]
                        item_id = item.get("id")

                        await self._log(f"[{mod_idx}.{item_idx}] Scraping {item_type.upper()}: {item_title}")

                        # Priority Step 0: Try Direct Video Subtitle API if video lecture
                        direct_transcript = self._fetch_video_transcript_via_api(item_id)
                        if direct_transcript and len(direct_transcript.strip()) > 30:
                            await self._log(f"   [OK] Extracted {len(direct_transcript)} chars of video transcript directly via API!")
                            item["content"] = direct_transcript
                            continue

                        # Add a small random delay (1.0 to 1.8s) between items for reading items
                        await asyncio.sleep(random.uniform(1.0, 1.8))

                        content = await self._scrape_item_content_with_retry(page, item_url, item_type)
                        item["content"] = content

                await self._log("\nScraping completed successfully!")
                return course_data

            finally:
                await browser.close()

    async def _fallback_playwright_discovery(self, storage_path: Optional[str]) -> Dict[str, Any]:
        """Fallback Playwright discovery if API is unavailable."""
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(storage_state=storage_path) if storage_path else await browser.new_context()
            page = await context.new_page()

            home_url = f"https://www.coursera.org/learn/{self.course_slug}"
            await page.goto(home_url, wait_until="domcontentloaded")
            await page.wait_for_timeout(3000)

            title = self.course_slug.replace("-", " ").title()
            modules_data = []

            for mod_idx in range(1, 5):
                mod_url = f"https://www.coursera.org/learn/{self.course_slug}/home/module/{mod_idx}"
                await page.goto(mod_url, wait_until="domcontentloaded")
                await page.wait_for_timeout(3000)

                items = await self._discover_items_in_module(page)
                modules_data.append({
                    "title": f"Module {mod_idx}",
                    "week": mod_idx,
                    "items": items
                })

            await browser.close()
            return {"slug": self.course_slug, "title": title, "modules": modules_data}

    async def _discover_items_in_module(self, page: Page) -> List[Dict[str, str]]:
        """Extracts item links from module page."""
        items = []
        item_elements = await page.query_selector_all("a[href*='/lecture/'], a[href*='/supplement/'], a[href*='/item/'], a[href*='/quiz/']")
        for elem in item_elements:
            href = await elem.get_attribute("href")
            text = await elem.inner_text()
            if not href:
                continue
            full_url = href if href.startswith("http") else f"https://www.coursera.org{href}"
            items.append({"title": text.strip(), "type": "item", "url": full_url})
        return items

    async def _scrape_item_content_with_retry(self, page: Page, item_url: str, item_type: str) -> str:
        """Scrapes content with automatic detection of 429 too-many-requests and backoff retries."""
        for attempt in range(3):
            captured_subtitles = []
            rate_limited = False

            async def handle_response(response: Response):
                nonlocal rate_limited
                url = response.url
                if response.status == 429 or "too-many-requests" in url:
                    rate_limited = True

                if any(k in url for k in ["subtitleAssetProxy", "subtitle", ".vtt", "fileExtension=txt", "fileExtension=vtt", "onDemandVideos", "onDemandLectureVideos"]):
                    try:
                        text = await response.text()
                        if "too-many-requests" in text:
                            rate_limited = True
                        elif text and len(text.strip()) > 10:
                            if text.startswith("{") and ("subtitlesTxt" in text or "subtitlesVtt" in text or "onDemandVideos" in text):
                                try:
                                    v_data = json.loads(text)
                                    linked = v_data.get("linked", {})
                                    videos = linked.get("onDemandVideos.v1", []) or linked.get("onDemandVideos", [])
                                    if videos:
                                        sub_txt = videos[0].get("subtitlesTxt", {})
                                        sub_vtt = videos[0].get("subtitlesVtt", {})
                                        en_url = sub_txt.get("en") or (list(sub_txt.values())[0] if sub_txt else None)
                                        if not en_url:
                                            en_url = sub_vtt.get("en") or (list(sub_vtt.values())[0] if sub_vtt else None)
                                        
                                        if en_url:
                                            full_sub_url = f"https://www.coursera.org{en_url}" if en_url.startswith("/") else en_url
                                            r_sub = requests.get(full_sub_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
                                            if r_sub.status_code == 200 and r_sub.text:
                                                captured_subtitles.append((full_sub_url, r_sub.text))
                                except Exception:
                                    pass
                            else:
                                captured_subtitles.append((url, text))
                    except Exception:
                        pass

            handler = page.on("response", handle_response)

            try:
                await page.goto(item_url, wait_until="domcontentloaded")
                
                try:
                    await page.wait_for_selector(
                        "[data-testid='cml-viewer'], .rc-Cml, .rc-ReadingItem, article, [data-testid='transcript-text'], .rc-TranscriptLine, button:has-text('Transcript')",
                        timeout=6000
                    )
                except Exception:
                    pass

                await asyncio.sleep(1.5)

                body_text = await page.inner_text("body")
                if "too-many-requests" in body_text or "made too many requests" in body_text:
                    rate_limited = True

                if rate_limited:
                    await self._log(f"[WARN] Coursera Rate Limit hit (too-many-requests). Pausing for {(attempt + 1) * 8} seconds before retrying...")
                    await asyncio.sleep((attempt + 1) * 8)
                    continue

                if "Log in or create account" in body_text and "Sign up with your organization" in body_text:
                    return "(Coursera login required to access item content. Please use 'Auth Settings' in top header to log in.)"

                for sub_url, sub_text in captured_subtitles:
                    if "fileExtension=txt" in sub_url or not ("WEBVTT" in sub_text or "-->" in sub_text):
                        if len(sub_text.strip()) > 20 and "loading..." not in sub_text.lower():
                            return sub_text.strip()
                    elif "WEBVTT" in sub_text or "-->" in sub_text:
                        cleaned = CourseFormatter.clean_vtt_transcript(sub_text)
                        if cleaned and "loading..." not in cleaned.lower():
                            return cleaned

                try:
                    btn = page.locator("button:has-text('Transcript'), [data-testid='transcript-tab'], .rc-Transcript")
                    if await btn.count() > 0:
                        await btn.first.click()
                        await asyncio.sleep(1)
                except Exception:
                    pass

                for sub_url, sub_text in captured_subtitles:
                    if "fileExtension=txt" in sub_url or not ("WEBVTT" in sub_text or "-->" in sub_text):
                        if len(sub_text.strip()) > 20 and "loading..." not in sub_text.lower():
                            return sub_text.strip()
                    elif "WEBVTT" in sub_text or "-->" in sub_text:
                        cleaned = CourseFormatter.clean_vtt_transcript(sub_text)
                        if cleaned and "loading..." not in cleaned.lower():
                            return cleaned

                transcript_selectors = [
                    "[data-testid='transcript-text']",
                    ".rc-TranscriptLine",
                    ".rc-Transcript",
                    ".c-subtitles-v2",
                    "[class*='transcript']",
                    ".rc-Paragraph"
                ]

                for sel in transcript_selectors:
                    if await page.locator(sel).count() > 0:
                        text_lines = await page.locator(sel).all_inner_texts()
                        full_text = "\n".join(text_lines).strip()
                        if full_text and "too-many-requests" not in full_text and "loading..." not in full_text.lower():
                            return full_text

                reading_selectors = [
                    "[data-testid='cml-viewer']",
                    ".rc-Cml",
                    ".cml-viewer",
                    ".rc-ReadingItem",
                    "article",
                    "main"
                ]
                for sel in reading_selectors:
                    if await page.locator(sel).count() > 0:
                        html = await page.locator(sel).first.inner_html()
                        cleaned_read = CourseFormatter.html_to_markdown(html)
                        if cleaned_read.strip() and "too-many-requests" not in cleaned_read and cleaned_read.strip().lower() != "## loading...":
                            return cleaned_read

                if body_text and len(body_text.strip()) > 50 and "too-many-requests" not in body_text:
                    cleaned_body = CourseFormatter.html_to_markdown(body_text)
                    if len(cleaned_body.strip()) > 30 and "loading..." not in cleaned_body.lower():
                        return cleaned_body

                return "(No content extracted)"

            except Exception as e:
                if "too-many-requests" in str(e):
                    await self._log(f"[WARN] Rate limit exception: {e}. Retrying...")
                    await asyncio.sleep((attempt + 1) * 8)
                    continue
                return f"(Error scraping content: {str(e)})"
            finally:
                page.remove_listener("response", handle_response)

        return "(Temporarily blocked by Coursera rate limits. Please wait a few minutes and try again.)"
