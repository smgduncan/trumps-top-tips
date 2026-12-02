"""Exercise the real Chrome reader offline, with all requests fulfilled locally."""
import asyncio
import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from playwright.async_api import BrowserContext
from watch import browser_source
from watch.test_browser import POST


async def scenario(mode):
    real_route = BrowserContext.route
    fulfilled = []

    async def offline_route(context, pattern, handler, **kwargs):
        async def intercept(route):
            class OfflineRoute:
                request = route.request

                async def abort(self):
                    await route.abort()

                async def continue_(self):
                    url = route.request.url
                    fulfilled.append(url)
                    if url == browser_source.PROFILE:
                        auth = ",{headers:{Authorization:'Bearer offline-fixture'}}" if mode == "auth" else ""
                        body = (
                            "<html><body><h1>Offline public-profile fixture</h1><script>"
                            f"fetch('{browser_source.LOOKUP}?acct=realDonaldTrump'{auth})"
                            f".then(r=>{{if(r.ok) return fetch('{browser_source.TIMELINE}')}})"
                            "</script></body></html>"
                        )
                        await route.fulfill(status=200, content_type="text/html", body=body)
                    elif browser_source.LOOKUP in url:
                        await route.fulfill(status=403 if mode == "blocked" else 200,
                                            content_type="application/json", body="{}")
                    elif browser_source.TIMELINE in url:
                        await route.fulfill(status=200, content_type="application/json",
                                            body=json.dumps([POST]))
                    else:
                        # No request, even favicon/telemetry, reaches the network.
                        await route.fulfill(status=204, body="")
            await handler(OfflineRoute())
        await real_route(context, pattern, intercept, **kwargs)

    with patch.object(BrowserContext, "route", offline_route):
        result = await browser_source.read_profile()
    assert result["initial_cookie_count"] == 0
    if mode == "success":
        assert not result["blocked"], result
        assert result["authorization_requests"] == 0
        assert browser_source.normalise(result["statuses"][0])["post_id"] == POST["id"]
    else:
        assert result["blocked"], result
        assert not result["statuses"]
        if mode == "auth":
            assert result["authorization_requests"] == 1
            assert not any(browser_source.LOOKUP in url for url in fulfilled)
    print(f"PASS real Chrome offline scenario: {mode}; cookies=0; blocked={result['blocked']}")


async def main():
    for mode in ("success", "blocked", "auth"):
        await scenario(mode)


if __name__ == "__main__":
    asyncio.run(main())
