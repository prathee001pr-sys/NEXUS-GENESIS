"""Real Google Chrome mobile-emulated local dashboard smoke, synthetic media only."""
import io,json,tempfile,threading
from unittest.mock import Mock,patch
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
                page.get_by_role("button",name="Inspect cinematic readiness").click()
                expect(page.get_by_text("Unresolved local inputs",exact=True)).to_be_visible()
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
                page.get_by_label("Queue reviewer").fill("synthetic browser fixture")
                page.get_by_role("button",name="Review queue plan").click()
                page.get_by_role("button",name="Add reviewed preview to queue").click()
                page.get_by_role("button",name="Start queued preview").click()
                expect(page.locator("#notice")).to_contain_text("Queued preview started")
                page.get_by_role("button",name="Open queued project").click()
                expect(page.locator("#projects")).to_be_visible()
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
                provider=Mock()
                draft={"version":1,"title":"Browser draft fixture","language":"English","characters":[{"id":"maya","name":"Maya","appearance":"Adult gardener","voice":"Calm"}],"shots":[{"number":1,"duration":5,"characters":["maya"],"location":"Garden","visual":"Maya waters flowers","camera":"Wide shot","lighting":"Daylight","emotion":"Peaceful","dialogue":[]}]}
                initial=draft["shots"][0]
                draft["shots"]=[{**initial,"number":n,"visual":f"Garden action {n}"} for n in range(1,4)]
                draft["characters"].append({"id":"ravi","name":"Ravi","appearance":"Adult in a green coat","voice":"Gentle"})
                draft["shots"][1]["characters"]=["ravi"]
                draft["shots"][2]["characters"]=["maya","ravi"]
                def local_request(path,payload=None):
                    if path=="/api/tags":return {"models":[{"name":"fixture:1","digest":"a"*64}]}
                    if path=="/api/version":return {"version":"fixture"}
                    if path=="/api/chat":return {"model":"fixture:1","done":True,"done_reason":"stop","eval_count":90,"message":{"role":"assistant","content":json.dumps(draft)}}
                    raise AssertionError(path)
                provider.request.side_effect=local_request
                with patch("studio.dashboard_ops.Ollama",return_value=provider):
                    page.get_by_role("button",name="AI Drafts",exact=True).click()
                    page.locator("#draftModel").fill("fixture:1")
                    page.locator("#draftIdea").fill("Synthetic garden idea")
                    page.locator("#draftShots").select_option("3")
                    page.locator("#draftCharacters").select_option("2")
                    page.get_by_role("button",name="Review generation plan").click()
                    page.get_by_role("button",name="Approve draft generation").click()
                    for _ in range(40):
                        if "pending" in page.locator("#draftList").inner_text():break
                        page.wait_for_timeout(300)
                        page.get_by_role("button",name="Refresh drafts").click()
                    else:raise AssertionError("draft not pending")
                    page.get_by_role("button",name="Inspect draft").click()
                    expect(page.locator("#draftDetail")).to_contain_text("Browser draft fixture")
                    page.get_by_label("Draft reviewer").fill("synthetic browser fixture")
                    page.get_by_role("button",name="Review project import").click()
                    page.get_by_role("button",name="Approve import").click()
                    expect(page.locator("#details")).to_contain_text("Browser draft fixture")
                    expect(page.locator("#details")).to_contain_text("3 shots")
                    expect(page.locator("#details")).to_contain_text("2 characters")
                    expect(page.locator("#notice")).to_have_text("Reviewed AI screenplay imported.")
                with patch("studio.dashboard_story.Ollama",return_value=provider):
                    page.get_by_role("button",name="Stories",exact=True).click()
                    page.get_by_label("Story title",exact=True).fill("Browser chapter story")
                    page.get_by_label("Story premise").fill("Two gardeners cooperate")
                    page.get_by_label("Fixed cast size").select_option("2")
                    for i,c in enumerate(draft["characters"],1):
                        for k,label in (("id","ID (lowercase)"),("name","name"),("appearance","appearance"),("voice","voice")):
                            page.get_by_label(f"Character {i} {label}",exact=True).fill(c[k])
                    page.get_by_role("button",name="Review story bible").click()
                    page.get_by_role("button",name="Create story",exact=True).click()
                    page.get_by_label("Chapter model").fill("fixture:1")
                    page.get_by_label("Next chapter beat").fill("Garden actions")
                    page.get_by_label("Chapter shots").select_option("3")
                    page.get_by_role("button",name="Review chapter generation").click()
                    page.get_by_role("button",name="Generate chapter",exact=True).click()
                    for _ in range(40):
                        if page.get_by_label("Chapter reviewer").count():break
                        page.wait_for_timeout(300)
                        page.get_by_role("button",name="Refresh chapters").click()
                    else:raise AssertionError("chapter not pending")
                    page.get_by_label("Chapter reviewer").fill("synthetic browser fixture")
                    page.get_by_label("Reviewed continuity note").fill("Garden actions completed")
                    page.get_by_role("button",name="Review chapter acceptance").click()
                    page.get_by_role("button",name="Accept chapter",exact=True).click()
                    page.get_by_label("Compilation reviewer").fill("synthetic browser fixture")
                    page.get_by_role("button",name="Review complete screenplay").click()
                    with page.expect_response(lambda r: r.url.endswith("/api/story-import") and r.request.method=="POST") as imported:
                        page.get_by_role("button",name="Import compiled project").click()
                    assert imported.value.ok, "story import: "+imported.value.text()
                    expect(page.locator("#notice")).to_have_text("Reviewed story screenplay imported.",timeout=15000)
                    expect(page.locator("#details")).to_contain_text("Browser chapter story")
                    expect(page.locator("#details")).to_contain_text("3 shots")
                page.get_by_role("button",name="AI Drafts",exact=True).click()
                page.locator("#draftIdea").fill("private fixture")
                page.get_by_role("button",name="Sign out").click()
                expect(page.locator("#login")).to_be_visible()
                expect(page.locator("video")).to_have_count(0)
                expect(page.locator("#draftIdea")).to_have_value("")
                expect(page.locator("#draftList")).to_be_empty()
                expect(page.locator("#storyDetail")).to_be_empty()
                expect(page.locator("#queueList")).to_be_empty()
                print("PASS: real Chrome mobile-emulated production, reviewed draft and story UI with mocked model, logout clears private state")
                context.close();browser.close()
        finally:
            server.shutdown();server.server_close();thread.join()
            if server.worker.thread:server.worker.thread.join()
if __name__=="__main__":main()
