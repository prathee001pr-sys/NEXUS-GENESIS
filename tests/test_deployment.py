import http.client,json,os,select,signal,subprocess,sys,tempfile,unittest
from pathlib import Path
from studio.deployment import dashboard_lock

class DeploymentTests(unittest.TestCase):
    def test_exclusive_lock_and_restart(self):
        with tempfile.TemporaryDirectory() as d:
            with dashboard_lock(d):
                with self.assertRaisesRegex(ValueError,"another dashboard"): 
                    with dashboard_lock(d):pass
            with dashboard_lock(d):pass
    def test_symlink_lock_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);target=root/"private";target.write_text("unchanged")
            (root/".genesis-dashboard.lock").symlink_to(target)
            with self.assertRaises(OSError):
                with dashboard_lock(root):pass
            self.assertEqual(target.read_text(),"unchanged")
    def test_hardlinked_lock_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);target=root/"private";target.write_text("unchanged")
            os.link(target,root/".genesis-dashboard.lock")
            with self.assertRaisesRegex(ValueError,"invalid dashboard lock"):
                with dashboard_lock(root):pass
            self.assertEqual(target.read_text(),"unchanged")
    def test_actual_cli_server_and_competing_process(self):
        with tempfile.TemporaryDirectory() as d:
            args=[sys.executable,"-m","studio.dashboard","--root",d,"--port","0"]
            p=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            try:
                self.assertTrue(select.select([p.stdout],[],[],15)[0],"dashboard startup timeout")
                origin=p.stdout.readline().decode().strip().split("GENESIS local dashboard: ")[1]
                port=int(origin.rsplit(":",1)[1])
                other=subprocess.run(args,capture_output=True,timeout=10)
                self.assertNotEqual(other.returncode,0)
                self.assertIn(b"another dashboard process",other.stderr)
                conn=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
                try:
                    conn.request("GET","/api/overview")
                    r=conn.getresponse();self.assertEqual(r.status,401)
                    self.assertEqual(json.loads(r.read())["error"],"owner login required")
                finally:conn.close()
            finally:
                if p.poll() is None:p.send_signal(signal.SIGINT)
                try:p.communicate(timeout=10)
                except subprocess.TimeoutExpired:p.kill();p.communicate()
            self.assertEqual(p.returncode,0)
            with dashboard_lock(d):pass
if __name__=="__main__":unittest.main()
