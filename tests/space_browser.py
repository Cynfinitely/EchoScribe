"""Run against a started Space with Playwright and a synthetic fixture."""

import os
import re
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

URL = os.environ.get("SPACE_URL", "http://127.0.0.1:7860")
CLIP = Path(__file__).parent / "fixtures" / "sunny.mp4"


def check_upload_changes():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.environ.get("BROWSER_CHANNEL"))
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.goto(URL, wait_until="domcontentloaded")
        submit = page.get_by_role("button", name=re.compile("Transcribe$"))
        submit.click()
        expect(page.get_by_text("Please upload a video or audio file.")).to_be_visible()
        upload = page.locator("input[type=file]").first
        clear = page.get_by_role("button", name="Clear", exact=True).first
        transcript = page.locator("textarea").first
        for interrupt in [False, True]:
            upload.set_input_files(CLIP)
            expect(clear).to_be_visible()
            submit.click()
            if interrupt:
                # Replace the input before inference finishes.
                page.wait_for_timeout(120)
                clear.click()
                upload.set_input_files(
                    {
                        "name": "replacement.mp4",
                        "mimeType": "video/mp4",
                        "buffer": CLIP.read_bytes(),
                    }
                )
                page.wait_for_timeout(3500)
            else:
                expect(transcript).to_have_value(
                    re.compile("water", re.IGNORECASE), timeout=120000
                )
                expect(page.get_by_role("cell", name="sunny.txt").first).to_be_visible()
                clear.click()
            expect(transcript).to_have_value("")
            expect(page.get_by_role("cell", name="sunny.txt")).to_have_count(0)
            expect(
                page.get_by_text("Transcription complete!", exact=False)
            ).to_have_count(0)
        browser.close()


if __name__ == "__main__":
    check_upload_changes()
