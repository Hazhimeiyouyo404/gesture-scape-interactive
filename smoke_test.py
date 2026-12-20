"""Exercise the exported site in the installed Edge browser."""
from pathlib import Path
from playwright.sync_api import sync_playwright

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
URL = "http://127.0.0.1:8765/"

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=EDGE, headless=True, args=[
        "--autoplay-policy=no-user-gesture-required", "--use-fake-device-for-media-stream",
        "--use-fake-ui-for-media-stream"])
    page = browser.new_page(viewport={"width": 1280, "height": 720})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(URL, wait_until="load")
    page.wait_for_function("document.querySelector('#status').textContent === '准备就绪'", timeout=30000)
    page.get_by_role("button", name="先用鼠标体验").click()
    page.wait_for_timeout(1500)
    stage = page.locator("#stage")
    stage.screenshot(path=str(Path(__file__).with_name("preview.png")))
    box = stage.bounding_box()
    leaf_start = page.evaluate("() => window.__gestureDebug.snapshot().leaf")
    target = page.evaluate("() => window.__gestureDebug.leafScreen()")
    page.mouse.move(box["x"] + target[0], box["y"] + target[1])
    page.mouse.down()
    page.mouse.move(box["x"] + target[0] + 110, box["y"] + target[1] - 25, steps=12)
    page.wait_for_timeout(400)
    leaf_moved = page.evaluate("() => window.__gestureDebug.snapshot().leaf")
    print("leaf movement:", leaf_start, leaf_moved)
    if abs(leaf_moved[0] - leaf_start[0]) < .05:
        raise SystemExit("Leaf did not respond to mouse drag")
    page.mouse.up()
    status = page.locator("#status").inner_text()
    print("status:", status)
    print("canvas:", stage.evaluate("el => [el.width, el.height]"))
    print("page errors:", errors)
    print("audio tracks paused:", page.evaluate("() => window.__gestureDebug.snapshot().tracks"))
    camera_page = browser.new_page(viewport={"width": 1280, "height": 720})
    camera_errors = []
    camera_page.on("pageerror", lambda error: camera_errors.append(str(error)))
    camera_page.goto(URL, wait_until="load")
    camera_page.wait_for_function("document.querySelector('#status').textContent === '准备就绪'", timeout=30000)
    camera_page.get_by_role("button", name="开启摄像头并进入").click()
    try:
        camera_page.wait_for_function("document.querySelector('#intro').hidden || document.querySelector('#status').textContent.includes('失败')", timeout=60000)
    except Exception:
        pass
    camera_status = camera_page.locator("#status").inner_text()
    print("camera status:", camera_status)
    print("camera page errors:", camera_errors)
    camera_page.close()
    browser.close()
    if errors or camera_errors or "错误" in status or "失败" in status or "失败" in camera_status:
        raise SystemExit(1)
