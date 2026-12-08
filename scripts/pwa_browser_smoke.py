"""Real Google Chrome mobile-emulated local dashboard smoke, synthetic media only."""
import io,json,tempfile,threading
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright,expect
from studio.dashboard import DashboardServer

def main():
    with tempfile.TemporaryDirectory() as d:
        server=DashboardServer(Path(d)/"workspace",0)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel='chrome',headless=True)
                context=browser.new_context(**pw.devices["Pixel 7"])
                page=context.new_page()
                page.on("dialog",lambda dialog:dialog.accept())
                page.goto(server.origin)
                print("Browser:",browser.version)
                assert page.evaluate("""() => Boolean(document.createElement("video").canPlayType(\'video/mp4; codecs="avc1.42E01E, mp4a.40.2"\'))"""), "browser lacks MP4 codec support"
                expect(page.locator("#login")).to_be_visible(timeout=20000)
                page.locator("#code").fill(server.access_code)
                page.get_by_role("button",name="Unlock studio").click()
                expect(page.locator("#studio")).to_be_visible()
                page.get_by_role("button",name="Import",exact=True).click()
                script=json.loads((Path(__file__).parents[1]/"studio/example_screenplay.json").read_text())
                for shot in script["shots"]:shot["duration"]=.4;shot["dialogue"]=[]
                page.locator("#script").fill(json.dumps(script))
                page.get_by_role("button",name="Import new project").click()
                expect(page.get_by_role("button",name="Upload to empty slot")).to_be_visible()
                png=io.BytesIO();Image.new("RGB",(64,64),"blue").save(png,format="PNG")
                for n in ("1","2"):
                    page.get_by_label("Shot",exact=True).select_option(n)
                    page.get_by_label("Trusted local media (max 32 MiB)").set_input_files({"name":"fixture.png","mimeType":"image/png","buffer":png.getvalue()})
                    page.get_by_role("button",name="Upload to empty slot").click()
                    expect(page.locator("#notice")).to_have_text("Media attached.",timeout=30000)
                    expect(page.get_by_role("button",name="Upload to empty slot")).to_be_visible()
                page.get_by_label("Visual policy").select_option("mixed")
                page.get_by_label("Aspect").select_option("square")
                page.get_by_role("button",name="Register production plan").click()
                page.get_by_role("button",name="Approve preview rendering").click()
                # Poll via the visible refresh button, not direct internal application hooks.
                for _ in range(40):
                    if page.locator("video").count():break
                    page.wait_for_timeout(500)
                    page.get_by_role("button",name="Refresh",exact=True).click()
                    page.wait_for_timeout(300)
                expect(page.locator("video")).to_be_visible(timeout=10000)
                page.locator("video").evaluate("v => {v.preload='metadata';v.load()}")
                for _ in range(60):
                    if page.locator("video").evaluate("v => v.readyState")>=1:break
                    page.wait_for_timeout(250)
                else:
                    raise AssertionError("video metadata unavailable: "+str(page.locator("video").evaluate("v => v.error && v.error.message")))
                assert page.locator("video").evaluate("v => v.duration")>0
                page.locator("video").evaluate("v => {v.muted=true; return v.play()}")
                for _ in range(40):
                    if page.locator("video").evaluate("v => v.currentTime")>.1:break
                    page.wait_for_timeout(100)
                else:raise AssertionError("video playback did not advance")
                page.get_by_label("Reviewer name").fill("synthetic browser fixture")
                page.get_by_role("button",name="Approve final package").click()
                expect(page.get_by_label("Feedback reviewer")).to_be_visible()
                with page.expect_download() as dl:
                    page.get_by_role("link",name="Download movie.mp4").click()
                assert dl.value.suggested_filename=="movie.mp4"
                page.get_by_role("button",name="Sign out").click()
                expect(page.locator("#login")).to_be_visible()
                expect(page.locator("video")).to_have_count(0)
                print("PASS: real Chrome mobile-emulated login, import, uploads, rendering, video playback, release, download, logout")
                context.close();browser.close()
        finally:
            server.shutdown();server.server_close();thread.join()
            if server.worker.thread:server.worker.thread.join()
if __name__=="__main__":main()
