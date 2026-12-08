import json
import tempfile
import unittest
from pathlib import Path
from PIL import Image
from studio.production import ProductionStudio
from studio.backup import backup,verify,restore
from studio.agents import register,produce,release,package_path
from studio.movie import verify_movie

class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.workspace=self.root/"workspace"
        self.s=ProductionStudio(self.workspace)
        script=json.loads((Path(__file__).parents[1]/"studio/example_screenplay.json").read_text())
        for shot in script["shots"]:shot["duration"]=.4;shot["dialogue"]=[]
        self.p=self.s.import_screenplay(script)
        img=self.root/"fixture.png";Image.new("RGB",(32,32),"blue").save(img)
        self.aid=self.s.import_media(img,"image")
        for n in (1,2):self.s.bind(self.p,n,"visual",self.aid)
        self.addCleanup(self.s.db.close)
    def test_roundtrip_released_movie(self):
        r=register(self.s,self.p,"mixed","square");key=r["id"]
        preview=produce(self.s,key,key);release(self.s,key,preview["quality"]["sha256"],"fixture")
        self.s.db.close()
        b=backup(self.workspace,self.root/"backup")
        record=verify(self.root/"backup",b["sha256"])
        self.assertTrue(any(n.endswith("movie.mp4") for n in record["body"]["files"]))
        self.assertFalse(any("render_cache" in n for n in record["body"]["files"]))
        restored=restore(self.root/"backup",self.root/"restored",b["sha256"])
        self.assertEqual(restored["status"],"restored_new_workspace")
        other=ProductionStudio(self.root/"restored")
        try:
            self.assertEqual(other.screenplay(self.p)["title"],"The Locked Door")
            self.assertEqual(verify_movie(other,package_path(other,key))["status"],"approved_package_verified")
        finally:other.db.close()
    def test_changed_backup_blocks_restore(self):
        self.s.db.close();b=backup(self.workspace,self.root/"backup")
        next((self.root/"backup/media").iterdir()).write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError,"inventory mismatch"):restore(self.root/"backup",self.root/"restored",b["sha256"])
        self.assertFalse((self.root/"restored").exists())
    def test_missing_referenced_asset_blocks_backup(self):
        self.s.asset(self.aid)["path"].unlink();self.s.db.close()
        with self.assertRaisesRegex(ValueError,"referenced media"):backup(self.workspace,self.root/"backup")
        self.assertFalse((self.root/"backup").exists())
    def test_existing_and_nested_destinations_rejected(self):
        self.s.db.close()
        with self.assertRaises(ValueError):backup(self.workspace,self.workspace/"nested")
        (self.root/"existing").mkdir()
        with self.assertRaises(ValueError):backup(self.workspace,self.root/"existing")
        b=backup(self.workspace,self.root/"backup")
        with self.assertRaises(ValueError):restore(self.root/"backup",self.workspace,b["sha256"])
    def test_symlink_rejected(self):
        (self.workspace/"media/link").symlink_to(self.root/"fixture.png");self.s.db.close()
        with self.assertRaisesRegex(ValueError,"regular backup file"):backup(self.workspace,self.root/"backup")
    def test_approval_digest_required(self):
        self.s.db.close();b=backup(self.workspace,self.root/"backup")
        with self.assertRaisesRegex(ValueError,"approval mismatch"):verify(self.root/"backup","0"*64)
        self.assertEqual(verify(self.root/"backup",b["sha256"])["body"]["database"]["projects"],1)
    def test_extra_file_rejected(self):
        self.s.db.close();b=backup(self.workspace,self.root/"backup")
        (self.root/"backup"/"extra.txt").write_text("unexpected")
        with self.assertRaisesRegex(ValueError,"unexpected backup entry"):verify(self.root/"backup",b["sha256"])
if __name__=="__main__":unittest.main()
