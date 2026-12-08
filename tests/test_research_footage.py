import hashlib
import io
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from studio.production import ProductionStudio
from studio.documentary import sha
from studio.native_media import run
from studio.footage import candidate,discover,fetch,retrieve,attach_reviewed,sha1_hex
from studio.research import register_source,review_claim,export_claims

class Response(io.BytesIO):
    def __init__(self,data):
        super().__init__(data);self.headers={"Content-Length":str(len(data))}

class DocumentaryResearchTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.s=ProductionStudio(self.root/"workspace");self.addCleanup(self.s.db.close)
        script=json.loads((Path(__file__).parents[1]/"studio/example_screenplay.json").read_text())
        self.project=self.s.import_screenplay(script,mode="documentary")
        self.date=date.today().isoformat()
    def page(self,content=b"fixture"):
        return {"title":"File:Example footage.mp4","index":1,"imageinfo":[{"url":"https://upload.wikimedia.org/wikipedia/commons/a/ab/Example_footage.mp4","mime":"video/mp4","size":len(content),"sha1":hashlib.sha1(content).hexdigest(),"extmetadata":{"LicenseUrl":{"value":"https://creativecommons.org/licenses/by/4.0/"},"Artist":{"value":"<b>Example artist</b>"},"Credit":{"value":"Example credit"},"ImageDescription":{"value":"Fixture footage"}}}]}
    def source(self):
        source={"url":"https://example.org/source","title":"Fixture source","accessed":self.date,"excerpt":"The fictional test event took place in a park."}
        return register_source(self.s,self.project,source)["id"]
    def claim(self,source):
        return {"statement":"The fictional event was in a park.","reviewer":"fixture","review_date":self.date,"verdict":"supported","note":"Reviewed test excerpt","evidence":[{"source":source,"quote":"took place in a park","relation":"supports"}]}
    def review(self,claim):
        return review_claim(self.s,self.project,1,claim,sha({"project":self.project,"number":1,"claim":claim}))
    def test_discovery_filters_and_api_request(self):
        page=self.page(); bad=self.page();bad["imageinfo"][0]["mime"]="image/jpeg"
        with patch("studio.footage.api",return_value={"query":{"pages":[page,bad]}}) as api:
            r=discover("mountains",2)
        self.assertEqual(len(r["candidates"]),1);self.assertEqual(r["rejected"],1)
        self.assertEqual(r["candidates"][0]["candidate"]["artist"],"Example artist")
        self.assertEqual(api.call_args.args[0]["gsrnamespace"],6)
        self.assertIn("filetype:video",api.call_args.args[0]["gsrsearch"])
    def test_reject_unreviewed_licenses_and_hosts(self):
        for field,value in [("url","https://upload.wikimedia.org.evil.example/a"),("url","https://upload.wikimedia.org/wikipedia/commons/%2e%2e/secret"),("size",10**9)]:
            p=self.page();p["imageinfo"][0][field]=value
            with self.assertRaises(ValueError):candidate(p)
        p=self.page();p["imageinfo"][0]["extmetadata"]["LicenseUrl"]["value"]="https://creativecommons.org/licenses/by-sa/4.0/"
        with self.assertRaises(ValueError):candidate(p)
    def test_restrictions_and_base36_sha(self):
        p=self.page();p["imageinfo"][0]["extmetadata"]["Restrictions"]={"value":"additional restriction"}
        with self.assertRaises(ValueError):candidate(p)
        self.assertEqual(sha1_hex("z"),"0"*38+"23")
    def test_download_digest_and_size(self):
        c=candidate(self.page(b"good"))
        with patch("studio.footage.open_url",return_value=Response(b"bad!")):
            with self.assertRaisesRegex(ValueError,"bytes do not match"):fetch(c,self.root/"bad.mp4")
        with patch("studio.footage.open_url",return_value=Response(b"good")):
            fetch(c,self.root/"good.mp4")
        self.assertEqual((self.root/"good.mp4").read_bytes(),b"good")
    def test_real_media_ingestion_then_approval(self):
        f=self.root/"fixture.mp4"
        run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","testsrc2=s=128x128:r=25","-t","1","-c:v","libx264","-threads","2",f])
        data=f.read_bytes();c=candidate(self.page(data))
        with patch("studio.footage.open_url") as opening:
            with self.assertRaisesRegex(ValueError,"digest mismatch"):retrieve(self.s,self.project,1,c,"0"*64)
            opening.assert_not_called()
        with patch("studio.footage.api",return_value={"query":{"pages":[self.page(data)]}}), patch("studio.footage.open_url",return_value=Response(data)):
            r=retrieve(self.s,self.project,1,c,sha(c))
        self.assertEqual(r["state"],"pending");self.assertNotIn("visual",self.s.shot_assets(self.project,1))
        with self.assertRaisesRegex(ValueError,"digest mismatch"):attach_reviewed(self.s,r["id"],"0"*64,"fixture","credit","note")
        a=attach_reviewed(self.s,r["id"],r["sha256"],"fixture","Example artist / CC BY 4.0","Synthetic test media")
        self.assertEqual(self.s.shot_assets(self.project,1)["visual"]["sha256"],r["sha256"])
        self.assertEqual(a["review"]["license_url"],c["license_url"])
        with self.assertRaises(ValueError):attach_reviewed(self.s,r["id"],r["sha256"],"fixture","credit","note")
    def test_changed_source_metadata_blocks_download(self):
        c=candidate(self.page());changed=self.page();changed["imageinfo"][0]["extmetadata"]["Artist"]["value"]="Changed artist"
        with patch("studio.footage.api",return_value={"query":{"pages":[changed]}}), patch("studio.footage.open_url") as opening:
            with self.assertRaisesRegex(ValueError,"metadata changed"):retrieve(self.s,self.project,1,c,sha(c))
            opening.assert_not_called()
    def test_source_claim_export(self):
        source=self.source();r=self.review(self.claim(source))
        result=export_claims(self.s,self.project,[r["id"]])
        self.assertEqual(result["1"][0]["sources"][0]["url"],"https://example.org/source")
        self.assertEqual(result["1"][0]["statement"],"The fictional event was in a park.")
    def test_invented_quote_rejected(self):
        c=self.claim(self.source());c["evidence"][0]["quote"]="invented quote"
        with self.assertRaisesRegex(ValueError,"quote not present"):self.review(c)
    def test_contradiction_blocks_supported(self):
        c=self.claim(self.source());c["evidence"][0]["relation"]="contradicts"
        with self.assertRaisesRegex(ValueError,"contradiction"):self.review(c)
        c["verdict"]="contradicted";r=self.review(c)
        with self.assertRaisesRegex(ValueError,"unresolved claim"):export_claims(self.s,self.project,[r["id"]])
    def test_cross_project_source_rejected(self):
        source=self.source();self.project=self.s.import_screenplay(self.s.screenplay(self.project),mode="documentary")
        with self.assertRaisesRegex(ValueError,"unknown project source"):self.review(self.claim(source))
    def test_tampered_source_rejected(self):
        source=self.source();r=self.review(self.claim(source))
        with self.s.db:self.s.db.execute("UPDATE research_sources SET record='{}' WHERE id=?",(source,))
        with self.assertRaisesRegex(ValueError,"integrity mismatch"):export_claims(self.s,self.project,[r["id"]])

if __name__=="__main__":unittest.main()
