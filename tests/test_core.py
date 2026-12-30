import hashlib
from pathlib import Path
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from memflux.backend import Synthetic, Llama
from memflux.core import Controller

class Core(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.backend=Synthetic(self.root)
        self.c=Controller(self.backend,self.root,slots=1,policy="always")
    def test_restore_and_isolation(self):
        self.c.request("a","abc")
        self.c.request("b","def")
        r=self.c.request("a","abc!")
        self.assertEqual(r["action"],"restore")
        self.assertEqual(r["output"],hashlib.sha256(b"abc!").hexdigest())
        self.assertEqual(r["logical_restore_bytes"],3)
        self.c.purge()
        self.assertEqual(list(self.root.iterdir()),[])
    def test_corrupt_snapshot(self):
        self.c.request("a","abc")
        self.c.request("b","def")
        (self.root/self.c.sessions["a"].snapshot.filename).write_bytes(b"xyz")
        r=self.c.request("a","abc!")
        self.assertEqual(r["action"],"replay")
        self.assertEqual(r["output"],hashlib.sha256(b"abc!").hexdigest())
    def test_prefix_change(self):
        self.c.request("a","abc")
        self.c.request("b","def")
        r=self.c.request("a","new")
        self.assertEqual(r["action"],"replay")
        self.assertEqual(r["output"],hashlib.sha256(b"new").hexdigest())
    def test_quota(self):
        self.c.quota=0
        self.c.request("a","abc")
        r=self.c.request("b","def")
        self.assertEqual(r["logical_write_bytes"],0)
        self.assertEqual(r["eviction_reason"],"estimated-quota")
    def test_write_budget(self):
        self.c.budget=3
        self.c.request("a","abc")
        self.c.request("b","def")
        r=self.c.request("c","ghi")
        self.assertEqual(r["logical_write_bytes"],0)
    def test_concurrency(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            data=list(pool.map(lambda i:self.c.request(str(i),f"prompt-{i}"),range(24)))
        for i,r in enumerate(data):
            self.assertEqual(r["output"],hashlib.sha256(f"prompt-{i}".encode()).hexdigest())
    def test_failed_restore_replay(self):
        self.c.request("a","abc")
        self.c.request("b","def")
        def fail(*args): raise IOError()
        self.backend.restore=fail
        self.assertEqual(self.c.request("a","abc")["action"],"replay-fallback")
    def test_failure_poison(self):
        def fail(*args): raise IOError()
        self.backend.complete=fail
        with self.assertRaises(IOError): self.c.request("a","abc")
        with self.assertRaises(RuntimeError): self.c.request("b","def")
    def test_nonlocal_server_rejected(self):
        with self.assertRaises(ValueError): Llama("https://example.com")
    def test_adaptive_pressure(self):
        self.c.policy="adaptive"
        self.c.request("a","a"*1000)
        self.assertFalse(self.c._decision(self.c.sessions["a"],1)[0])
    def test_nonempty_directory_rejected(self):
        (self.root/"existing").write_text("keep")
        with self.assertRaises(ValueError): Controller(self.backend,self.root)
if __name__=="__main__": unittest.main()
