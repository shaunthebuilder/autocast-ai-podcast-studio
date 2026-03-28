from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import sync_playwright


@pytest.fixture()
def server(tmp_path: Path):
    port = 8123
    env = os.environ.copy()
    env.update(
        {
            "ENABLE_FIXTURE_MODE": "true",
            "APP_PORT": str(port),
            "OUTPUT_DIR": str(tmp_path / "outputs"),
            "DATA_DIR": str(tmp_path / "data"),
            "DATABASE_PATH": str(tmp_path / "data" / "autocast.db"),
        }
    )
    process = subprocess.Popen(
        [sys.executable, "-m", "app.main", "serve"],
        cwd=Path.cwd(),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base_url = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            response = httpx.get(f"{base_url}/health", timeout=1.0)
        except Exception:  # noqa: BLE001
            time.sleep(0.5)
            continue
        if response.status_code == 200:
            break
        time.sleep(0.5)
    else:
        process.terminate()
        raise RuntimeError("Server did not start in time.")

    yield base_url

    process.terminate()
    process.wait(timeout=10)


def test_fixture_job_flow(server: str):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.goto(server)
        page.wait_for_function(
            "() => document.querySelectorAll('#readiness-grid .readiness-card').length >= 1",
            timeout=10000,
        )
        assert page.locator("#readiness-grid .readiness-card").count() >= 1
        assert page.locator("text=Configure New Episode").is_visible()
        page.wait_for_function(
            "() => document.querySelectorAll('#voice-host-a-select option').length >= 2",
            timeout=10000,
        )
        page.select_option("#persona-source-type", "youtube")
        page.fill('input[name="display_name"]', "Studio Persona One")
        page.fill('input[name="youtube_url"]', "https://www.youtube.com/watch?v=studio-persona-one")
        page.click('#persona-create-form button[type="submit"]')
        page.wait_for_function(
            "() => document.querySelectorAll('#voice-host-a-select option').length >= 3",
            timeout=30000,
        )
        page.select_option("#persona-source-type", "youtube")
        page.fill('input[name="display_name"]', "Studio Persona Two")
        page.fill('input[name="youtube_url"]', "https://www.youtube.com/watch?v=studio-persona-two")
        page.click('#persona-create-form button[type="submit"]')
        page.wait_for_function(
            "() => document.querySelectorAll('#voice-host-a-select option').length >= 4",
            timeout=30000,
        )
        first_card = page.locator(".persona-card", has_text="Studio Persona One")
        second_card = page.locator(".persona-card", has_text="Studio Persona Two")
        first_card.locator('[data-action="preview"][data-mode="quality"]').click()
        page.wait_for_selector("#persona-preview-dock:not([hidden])", timeout=30000)
        second_card.locator('[data-action="preview"][data-mode="fast"]').click()
        first_persona_id = first_card.get_attribute("data-persona-id")
        second_persona_id = second_card.get_attribute("data-persona-id")
        assert first_persona_id
        assert second_persona_id
        page.select_option("#voice-host-a-select", first_persona_id)
        page.select_option("#voice-host-b-select", second_persona_id)
        page.click("#voice-host-a-preview")
        page.wait_for_selector("#voice-host-a-player:not([hidden])", timeout=30000)
        page.fill('input[name="topic"]', "How container shipping changed global trade")
        page.click('button[type="submit"]')
        page.wait_for_url("**/jobs/*")
        job_id = page.url.rstrip("/").split("/")[-1]
        page.wait_for_function(
            "() => document.querySelector('#job-status')?.textContent?.includes('succeeded')",
            timeout=90000,
        )
        assert page.locator("#research-panel").is_visible()
        assert page.locator("#pipeline-steps .pipeline-step").count() == 15
        assert page.locator("#pipeline-steps .pipeline-step-progress").count() == 15
        assert (
            page.locator("#pipeline-steps .pipeline-step-icon--complete").count()
            + page.locator("#pipeline-steps .pipeline-step-icon--warning").count()
            == 15
        )
        assert page.locator("#script-preview .script-turn").count() >= 1
        assert page.locator("#script-editor").input_value() != ""
        assert page.locator("#audio-player").is_visible()
        assert (
            page.locator("#selected-voices").text_content()
            == "Studio Persona One vs Studio Persona Two"
        )
        assert page.locator("#artifact-links a").count() >= 1
        assert page.locator("#sources-panel li").count() >= 1
        assert page.locator("text=Deploy to Spotify").count() == 0
        audio_src = page.locator("#audio-player").get_attribute("src")
        page.wait_for_timeout(2500)
        assert page.locator("#audio-player").get_attribute("src") == audio_src
        page.fill(
            "#script-editor",
            (
                "host_a: The box is basically the operating system for global trade.\n\n"
                "host_b: And once ports standardized around it, the whole network "
                "behaved like infrastructure with opinions."
            ),
        )
        page.click("#save-script")
        page.wait_for_timeout(1000)
        page.click("#rerender-script")
        page.wait_for_function(
            "() => document.querySelector('#job-status')?.textContent?.includes('running')",
            timeout=10000,
        )
        page.wait_for_function(
            "() => document.querySelector('#job-status')?.textContent?.includes('succeeded')",
            timeout=90000,
        )
        page.click('a[href="/"]')
        page.wait_for_url(server + "/")
        target_card = page.locator(f'.job-card[data-job-id="{job_id}"]')
        assert target_card.count() == 1
        target_card.locator(".js-delete-job:not([disabled])").wait_for(timeout=30000)
        target_card.locator(".js-play-job").click()
        expect_player = page.locator("#dashboard-player")
        assert expect_player.is_visible()
        page.once("dialog", lambda dialog: dialog.accept())
        target_card.locator(".js-delete-job").click()
        page.wait_for_timeout(1000)
        assert page.locator(f'.job-card[data-job-id="{job_id}"]').count() == 0
        browser.close()
