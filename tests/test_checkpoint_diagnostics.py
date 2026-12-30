import tempfile
import unittest
from pathlib import Path
from memflux.backend import Synthetic
from memflux.checkpoint_diagnostics import compare
class CheckpointDiagnostics(unittest.TestCase):
    def test_match(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            result=compare(Synthetic(root),root,"prefix","prefix extended")
            self.assertTrue(result["cold_prefix_replay_match"])
            self.assertTrue(result["restored_same_slot_vs_resident"])
            self.assertTrue(result["restored_cross_slot_vs_resident"])
            self.assertTrue(result["restored_extended_vs_resident"])
            self.assertEqual(list(root.iterdir()),[])
