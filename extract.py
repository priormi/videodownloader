import argparse
import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

DOWNLOADS = Path(__file__).resolve().parent / "downloads"
POST_HOSTS = {"ifunny.co", "www.ifunny.co", "br.ifunny.co"}
MEDIA_HOSTS = {"img.getfn.io", "img.ifunny.co"}
POST_PATH = re.compile(r"/(?:video|gif)/(?:[^/]+-)?([A-Za-z0-9]{9})/?")
EMBEDEZ_ENDPOINT = "https://embedez.com/api/v1/providers/combined"

VIDEO_DETAILS = """v => ({
    source: v.currentSrc,
    duration: v.duration,
    width: v.videoWidth,
    height: v.videoHeight,
    position: v.currentTime,
    encrypted: Boolean(v.mediaKeys || window.sawEncryptedMedia)
})"""


class ExtractionError(Exception):
    pass


class PublicDownload(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


def post_id(url):
    try:
        parsed = urlsplit(url)
        valid = (
            parsed.scheme == "https"
            and parsed.hostname in POST_HOSTS
            and parsed.port in (None, 443)
            and parsed.username is None
            and parsed.password is None
        )
    except ValueError:
        valid = False
    match = POST_PATH.fullmatch(parsed.path) if valid else None
    if match is None:
        raise ExtractionError("Enter an HTTPS link to an iFunny video or GIF post.")
    return match[1]


def save_mp4(url, filename):
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.netloc not in MEDIA_HOSTS
        or not parsed.path.lower().endswith(".mp4")
    ):
        raise ExtractionError("The player did not expose an MP4 on a supported iFunny media host.")

    temporary = None
    try:
        # This request has no iFunny cookies, credentials or referrer.
        with build_opener(PublicDownload()).open(url, timeout=25) as response:
            if response.status != 200 or response.headers.get_content_type() != "video/mp4":
                raise ExtractionError("The media host did not return a complete public MP4.")
            prefix = response.read(12)
            if len(prefix) != 12 or prefix[4:8] != b"ftyp":
                raise ExtractionError("The downloaded data did not contain an MP4 header.")

            DOWNLOADS.mkdir(exist_ok=True)
            with NamedTemporaryFile(dir=DOWNLOADS, suffix=".part", delete=False) as output:
                temporary = Path(output.name)
                output.write(prefix)
                while chunk := response.read(1024 * 1024):
                    output.write(chunk)

            expected_size = response.headers.get("Content-Length")
            size = temporary.stat().st_size
            if expected_size is not None and str(size) != expected_size:
                raise ExtractionError("The MP4 download was incomplete.")
            temporary.replace(DOWNLOADS / filename)
            return size
    except HTTPError as exc:
        raise ExtractionError(f"The public MP4 request returned HTTP {exc.code}.") from exc
    except (URLError, OSError) as exc:
        raise ExtractionError("Could not download and save the public MP4.") from exc
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def inspect_playback(url, expected_id):
    browser_path = os.environ.get("VIDEO_CHROMIUM_EXECUTABLE")
    headless = os.environ.get("VIDEO_HEADLESS") == "1"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=headless, executable_path=browser_path)
        try:
            page = browser.new_page()
            page.add_init_script("""
                document.addEventListener('encrypted', () => {
                    window.sawEncryptedMedia = true;
                }, true);
            """)
            media_responses = {}

            def record_mp4(response):
                media_type = response.headers.get("content-type", "").split(";")[0].strip()
                if response.status in (200, 206) and media_type == "video/mp4":
                    media_responses[response.url] = response.status

            page.on("response", record_mp4)
            response = page.goto(url, wait_until="domcontentloaded", timeout=25_000)
            if response is None or not response.ok:
                status = response.status if response else "unknown"
                raise ExtractionError(f"iFunny did not open the post (HTTP {status}).")
            if post_id(page.url) != expected_id:
                raise ExtractionError("iFunny redirected to a different post.")

            metadata = page.locator('meta[property^="og:video"]').evaluate_all("""
                nodes => Object.fromEntries(nodes.map(node => [node.getAttribute('property'), node.content]))
            """)
            videos = page.locator("video")
            videos.first.wait_for(state="visible", timeout=8_000)
            target = metadata.get("og:video:secure_url") or metadata.get("og:video:url")
            video = videos.first
            for candidate in videos.all():
                sources = candidate.evaluate("""
                    v => [v.currentSrc, v.src, ...Array.from(v.querySelectorAll('source'), s => s.src)]
                """)
                if target and target in sources:
                    video = candidate
                    break

            video.scroll_into_view_if_needed(timeout=5_000)
            video.evaluate("v => { v.muted = true; v.play().catch(() => {}); }")
            page.wait_for_function("""
                v => window.sawEncryptedMedia || Boolean(v.mediaKeys)
                    || (v.currentTime > 0 && v.videoWidth > 0 && Number.isFinite(v.duration))
            """, arg=video.element_handle(timeout=5_000), timeout=10_000)
            details = video.evaluate(VIDEO_DETAILS)
            source = details["source"]
            if details["encrypted"]:
                raise ExtractionError("The player requested encrypted media.")
            if source not in media_responses:
                raise ExtractionError("Chromium did not receive a direct MP4 during playback.")
            return {
                **details,
                "title": page.title().removesuffix(" - iFunny"),
                "metadata": metadata,
                "playback_status": media_responses[source],
            }
        finally:
            browser.close()


def resolve_with_embedez(url, api_key):
    request = Request(
        f"{EMBEDEZ_ENDPOINT}?{urlencode({'q': url})}",
        headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
    )
    try:
        with build_opener(PublicDownload()).open(request, timeout=20) as response:
            result = json.loads(response.read(1024 * 1024))
    except HTTPError as exc:
        raise ExtractionError(f"EmbedEZ lookup failed (HTTP {exc.code}).") from exc
    except (OSError, ValueError) as exc:
        raise ExtractionError("EmbedEZ did not return a usable response.") from exc

    try:
        content = result["data"]["content"]
        for media in content["media"]:
            if media.get("type") == "video" and isinstance(media["source"]["url"], str):
                return {
                    "source": media["source"]["url"],
                    "title": content.get("title") or "iFunny video",
                    "duration": media.get("duration"),
                }
    except (AttributeError, KeyError, TypeError) as exc:
        raise ExtractionError("EmbedEZ did not return a video URL. Check API access for this key.") from exc
    raise ExtractionError("EmbedEZ did not return a video for this post.")


def resolve_with_chromium(url, identifier):
    try:
        return inspect_playback(url, identifier)
    except PlaywrightError as exc:
        if "BrowserType.launch" in str(exc):
            raise ExtractionError("Could not start Chromium. Check the Playwright browser installation.") from exc
        raise ExtractionError("Could not play a video on this iFunny post in Chromium.") from exc


def extract(url):
    url = url.strip()
    identifier = post_id(url)
    api_key = os.environ.get("EMBEDEZ_API_KEY", "").strip()
    details = resolve_with_embedez(url, api_key) if api_key else resolve_with_chromium(url, identifier)
    filename = f"{identifier}.mp4"
    return {**details, "file": filename, "bytes": save_mp4(details["source"], filename)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Download a public iFunny MP4 through visible Chromium.")
    parser.add_argument("url")
    arguments = parser.parse_args()
    try:
        print(json.dumps(extract(arguments.url), indent=2))
    except ExtractionError as exc:
        parser.exit(1, f"{exc}\n")
