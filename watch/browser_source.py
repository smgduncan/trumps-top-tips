"""Read the public profile through a fresh Chrome context, never a login."""
import asyncio
import datetime as dt
from urllib.parse import urlparse

from watch.desk import strip_html

PROFILE = "https://truthsocial.com/@realDonaldTrump"
ACCOUNT = "107780257626128497"
TIMELINE = f"/api/v1/accounts/{ACCOUNT}/statuses"
LOOKUP = "/api/v1/accounts/lookup"


def critical_path(url):
    parsed = urlparse(url)
    return parsed.hostname == "truthsocial.com" and parsed.path in (LOOKUP, TIMELINE)


def page_barrier(url, title, text, password_field=False):
    path = urlparse(url).path.lower()
    if password_field or any(part in path for part in ("/login", "/sign-in", "/auth/")):
        return "Login wall; no account will be used"
    words = (title + "\n" + text).lower()
    if any(marker in words for marker in ("verify you are human", "checking your browser",
                                          "just a moment", "access denied", "you have been blocked")):
        return "Browser challenge or access block"
    return None


def normalise(status):
    """Keep repost timing/author distinct from the original author's post."""
    if status.get("account", {}).get("id") != ACCOUNT:
        raise ValueError("Timeline contains an unexpected account")
    post_id = str(status.get("id", ""))
    if not post_id.isdigit():
        raise ValueError("Missing direct post ID")
    published = dt.datetime.fromisoformat(status["created_at"].replace("Z", "+00:00"))
    if published.tzinfo is None:
        raise ValueError("Publication time has no timezone")
    original = status.get("reblog") or status
    quote = original.get("quote") or {}
    return {
        "post_id": post_id, "published_at": published.isoformat(),
        "published": published.isoformat(), "text": strip_html(original.get("content", "")),
        "url": f"https://truthsocial.com/@realDonaldTrump/{post_id}",
        "kind": "repost" if status.get("reblog") else "post",
        "original_post_id": str(original.get("id", post_id)),
        "original_author": original.get("account", {}).get("username"),
        "quoted_text": strip_html(quote.get("content", "")),
        "media": [{"type": m.get("type"), "url": m.get("url"),
                   "description": m.get("description")} for m in original.get("media_attachments", [])],
    }


async def read_profile():
    # Optional dependency: the existing RSS collector and tests need no browser.
    from playwright.async_api import async_playwright

    result = {"source": PROFILE, "statuses": [], "blocked": False,
              "reason": None, "initial_cookie_count": None, "authorization_requests": 0,
              "responses": []}
    done = asyncio.Event()

    def block(reason):
        result.update({"blocked": True, "reason": reason})
        done.set()

    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=True, timeout=15000)
        try:
            # Not persistent, no storage_state, no user_data_dir, no extensions
            # or attachment to the user's Chrome. This starts logged out.
            context = await browser.new_context(service_workers="block")
            result["initial_cookie_count"] = len(await context.cookies())
            if result["initial_cookie_count"]:
                raise ValueError("Fresh browser unexpectedly contained cookies")

            async def guard(route):
                request = route.request
                if urlparse(request.url).hostname == "truthsocial.com" and "authorization" in request.headers:
                    result["authorization_requests"] += 1
                    block("Unexpected Authorization header; request aborted")
                    await route.abort()
                else:
                    await route.continue_()

            await context.route("**/*", guard)
            page = await context.new_page()

            async def observe(response):
                parsed = urlparse(response.url)
                if parsed.hostname != "truthsocial.com":
                    return
                if critical_path(response.url):
                    result["responses"].append({"path": parsed.path, "status": response.status})
                    if response.status in (401, 403, 429):
                        block(f"HTTP {response.status} at {parsed.path}; no retries")
                    elif parsed.path == TIMELINE and response.status == 200 and not result["blocked"]:
                        try:
                            statuses = await response.json()
                            if not isinstance(statuses, list) or not statuses:
                                block("Timeline returned no public posts; manual review required")
                            else:
                                # Validate the entire batch before accepting any of it.
                                for status in statuses:
                                    normalise(status)
                                result["statuses"] = statuses
                                done.set()
                        except Exception:
                            block("Timeline response could not be validated")

            page.on("response", observe)
            try:
                navigation = await page.goto(PROFILE, wait_until="domcontentloaded", timeout=15000)
            except Exception:
                if result["blocked"]:
                    return result
                raise
            if navigation and navigation.status in (401, 403, 429):
                block(f"HTTP {navigation.status} loading public profile")
            if not result["blocked"]:
                reason = page_barrier(
                    page.url, await page.title(),
                    await page.locator("body").inner_text(timeout=3000),
                    await page.locator('input[type="password"]').count() > 0)
                if reason:
                    block(reason)
            try:
                await asyncio.wait_for(done.wait(), timeout=20)
            except TimeoutError:
                text = await page.locator("body").inner_text(timeout=3000)
                reason = page_barrier(page.url, await page.title(), text,
                                      await page.locator('input[type="password"]').count() > 0)
                block(reason or "No readable public timeline; manual review required")
            return result
        finally:
            await asyncio.wait_for(browser.close(), timeout=5)


def fetch():
    return asyncio.run(read_profile())
