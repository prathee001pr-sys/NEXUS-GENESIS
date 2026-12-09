import json,subprocess,tempfile,unittest,shutil
from pathlib import Path
from scripts.collect_sources import collect
@unittest.skipUnless(shutil.which('git'),'requires Git')
class CollectionTests(unittest.TestCase):
    def test_exact_local_checkout_and_dirty_rejection(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source=root/'source';source.mkdir()
            def git(*a):return subprocess.check_output(['git','-C',str(source),*a],text=True).strip()
            git('init','-q');git('config','user.email','test@example.invalid');git('config','user.name','Test');(source/'a.txt').write_text('first');git('add','a.txt');git('commit','-qm','first');pin=git('rev-parse','HEAD');(source/'a.txt').write_text('second');git('commit','-qam','second')
            item={'name':'fixture','url':source.as_uri(),'commit':pin};dest=root/'downloads';self.assertEqual(collect(item,dest)['sha'],pin);self.assertEqual((dest/'fixture/a.txt').read_text(),'first');self.assertEqual(collect(item,dest)['sha'],pin)
            (dest/'fixture/a.txt').write_text('dirty')
            with self.assertRaises(ValueError):collect(item,dest)
    def test_manifest_pins(self):
        manifest=json.loads((Path(__file__).parents[1]/'docs/upstreams.json').read_text());self.assertEqual(len(manifest),12);self.assertEqual(len({i['name'] for i in manifest}),12)
        for item in manifest:self.assertRegex(item['commit'],r'^[0-9a-f]{40}$');self.assertIn(item['commit'],item['archive_url'])
