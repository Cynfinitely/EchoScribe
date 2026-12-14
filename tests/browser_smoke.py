"""Run against a started EchoScribe service with Playwright Chromium installed."""

import json
import os
import subprocess
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

CLIP = Path(__file__).parent / "fixtures" / "sunny.mp4"
URL = os.environ.get("ECHOSCRIBE_URL", "http://127.0.0.1:8000")


def test_transcription() -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=os.environ.get("BROWSER_CHANNEL"))
        page = browser.new_page()
        page.goto(URL)
        file_input = page.locator("#fileInput")
        submit = page.locator("#transcribeBtn")
        file_input.set_input_files(CLIP)
        file_input.set_input_files({"name": "wrong.txt", "mimeType": "video/mp4", "buffer": b"bad"})
        expect(submit).to_be_disabled()
        expect(page.locator("#inlineError")).to_be_visible()
        expect(page.locator("#uploadHint")).not_to_contain_text(CLIP.name)

        invalid = page.request.post(URL + "/transcribe", multipart={
            "file": {"name": CLIP.name, "mimeType": "video/mp4", "buffer": CLIP.read_bytes()},
            "language": "unknown-language",
        })
        assert invalid.status == 400 and "language" in invalid.json()["detail"].lower()

        file_input.set_input_files(CLIP)
        page.locator("#modelSelect").select_option("tiny")
        language = page.locator("#languageSelect")
        language.select_option("fi")
        assert page.evaluate("buildFormData().get('language')") == "fi"
        assert language.locator('option[value="yue"]').count() == 0
        language.select_option("")
        # A pending response may represent either a slow upload or a queued job.
        held = []
        page.route("**/transcribe", lambda route: held.append(route))
        submit.click()
        page.wait_for_timeout(800)
        expect(page.locator("#processingStatus")).to_have_text("Processing your file…")
        page.locator("#cancelBtn").click()
        expect(page.locator("#uploadSection")).to_be_visible()
        assert held
        held[0].abort()
        page.unroute("**/transcribe")
        submit.click()
        expect(page.locator("#resultsSection")).to_be_visible(timeout=300_000)
        transcript = page.locator("#transcriptionContent").inner_text()
        assert all(word in transcript.lower() for word in ("sunny", "bottle", "water")), transcript
        expect(page.locator("#detectedLanguage")).to_have_text("EN")
        expect(page.locator("#videoDuration")).to_have_text("12s")

        for fmt in ("Txt", "Srt", "Json"):
            with page.expect_download() as event:
                page.locator(f"#download{fmt}Btn").click()
            download = event.value
            assert download.suggested_filename == f"sunny.{fmt.lower()}"
            content = download.path().read_text(encoding="utf-8")
            if fmt == "Json":
                data = json.loads(content)
                assert data["text"] == transcript and data["duration"] == 12
                assert data["segments"][-1]["end"] < data["duration"]
            elif fmt == "Srt":
                assert "-->" in content and "water" in content.lower()
            else:
                assert content == transcript
        assert page.evaluate("formatTimestamp(0.3)") == "00:00.300"
        assert page.evaluate("formatTimestamp(59.9996)") == "01:00.000"
        with tempfile.TemporaryDirectory() as work:
            audio = Path(work) / "sunny.mp3"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(CLIP), str(audio)], check=True)
            page.locator("#newTranscriptionBtn").click()
            file_input.set_input_files(audio)
            submit.click()
            expect(page.locator("#resultsSection")).to_be_visible(timeout=300_000)
            expect(page.locator("#transcriptionContent")).to_contain_text("water")
        browser.close()


if __name__ == "__main__":
    test_transcription()
    print("Browser transcription and all three downloads passed.")
