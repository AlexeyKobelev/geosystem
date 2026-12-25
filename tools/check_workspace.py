"""Проверка рабочего экрана на реальных сервисах с временной базой."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.sync_api import sync_playwright

import run


def check_page(page, url):
    page.set_default_timeout(20000)
    page.route("https://tile.openstreetmap.org/**", lambda route: route.abort())
    preview = ["editor", "annual", "magnitude", "depth", "movement"]
    result = [
        "editor",
        "hazard",
        "overview",
        "designBrief",
        "historyDash",
        "forecastDash",
        "impactDash",
        "soilDash",
        "plateDash",
    ]

    def order():
        return page.locator("#tiles .tile").evaluate_all(
            "nodes => nodes.map(n => n.dataset.section)"
        )

    def check_view(key):
        page.wait_for_selector(f'main[data-view="{key}"]')
        selected = page.locator('#tiles .tile[aria-current="page"]')
        assert selected.count() == 1
        assert selected.get_attribute("data-section") == key
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    def choose(key):
        before = order()
        page.click(f'#tiles [data-section="{key}"]')
        check_view(key)
        assert before == order(), (before, order())

    # Меняем порядок получения двух настоящих ответов без подмены содержимого.
    plates_first = page.viewport_size["width"] > 780
    deferred = "**/v1/analytics" if plates_first else "**/v1/tectonics"
    first = "movement" if plates_first else "magnitude"
    held = []
    page.route(deferred, lambda route: held.append(route), times=1)
    page.goto(url + "/#point=35.68,139.69")
    page.wait_for_selector(f'#tiles [data-section="{first}"]')
    check_view("editor")
    choose(first)
    held.pop().continue_()
    page.wait_for_function("document.querySelectorAll('#tiles .tile').length === 5")
    assert order() == preview, order()
    check_view(first)
    choose("editor")

    def calculate(expected):
        with page.expect_response("**/v1/assessments", timeout=60000) as response:
            page.click("#go")
        assert response.value.status == 201, response.value.text()[:300]
        check_view(expected)
        assert page.is_visible("#report")
        return response.value.json()["id"]

    check_view("editor")
    assert page.evaluate(
        "document.querySelector('#go').getBoundingClientRect().bottom <= document.querySelector('#stage').getBoundingClientRect().bottom"
    )
    choose("depth")
    choose("annual")
    choose("editor")
    page.fill("#radius", "150")
    page.wait_for_function("document.querySelectorAll('#tiles .tile').length === 5")
    assert order() == preview
    assert "150" in page.inner_text('#tiles [data-section="editor"]')
    page.fill("#radius", "200")
    page.wait_for_function("document.querySelectorAll('#tiles .tile').length === 5")
    assert order() == preview
    saved_id = calculate("hazard")
    assert order() == result, order()
    page.wait_for_selector("#pickCell option:nth-child(2)", state="attached")
    page.select_option("#pickCell", index=1)
    cell = page.input_value("#pickCell")
    page.focus("#transparency")
    page.keyboard.press("ArrowRight")
    opacity = page.input_value("#transparency")
    choose("historyDash")
    page.click('#switches [data-chart="depth"]')
    with page.expect_download(timeout=60000) as download:
        page.click("#report")
    assert Path(download.value.path()).read_bytes().startswith(b"%PDF-")
    choose("impactDash")
    choose("hazard")
    assert page.input_value("#pickCell") == cell
    assert page.input_value("#transparency") == opacity
    choose("historyDash")
    assert (
        page.get_attribute('#switches [data-chart="depth"]', "aria-pressed") == "true"
    )
    for key in ["plateDash", "soilDash", "designBrief", "overview", "forecastDash"]:
        choose(key)
    page.keyboard.press("Escape")
    check_view("hazard")
    page.click("#editProject")
    page.fill("[name=name]", "Токио")
    assert page.is_hidden("#report")
    page.click("#recent")
    page.locator(".history-choice button").first.click()
    check_view("hazard")
    assert saved_id in page.get_attribute("#report", "href")
    assert order() == result
    page.click("#editProject")
    if page.is_visible("#moreParams"):
        page.click("#moreParams")
    page.fill("[name=year]", "2030")
    assert calculate("overview") != saved_id
    assert page.is_visible("#noMap")
    available = order()
    assert "hazard" not in available and "forecastDash" not in available
    assert available == [key for key in result if key in available]
    choose("historyDash")
    choose("overview")
    page.click("#editProject")
    page.click("#reset")
    assert page.is_hidden("#report")
    check_view("editor")


def main():
    errors = []
    processes = []
    with (
        TemporaryDirectory() as temp,
        patch.dict(
            os.environ,
            GEOSYSTEM_DB=str(Path(temp) / "workspace.db"),
            MODEL_PORT="18681",
            API_PORT="18680",
            COLLECTOR_PORT="18682",
            SYNC_MINUTES="0",
        ),
    ):
        try:
            run.start(processes)
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
                for width, height, theme in [(1366, 768, "light"), (375, 667, "dark")]:
                    page = browser.new_page(
                        viewport=dict(width=width, height=height),
                        color_scheme=theme,
                        locale="ru-RU",
                    )
                    page.on("pageerror", lambda exc: errors.append(str(exc)))
                    check_page(page, "http://127.0.0.1:18680")
                    page.close()
                    print(f"Проверен экран {width} × {height}", flush=True)
                browser.close()
        finally:
            run.stop(processes)
    assert not errors, errors


if __name__ == "__main__":
    main()
