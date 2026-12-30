import json
import tempfile
import unittest
from pathlib import Path
from memflux.live_probe import aggregate, output_consistency
from memflux.scale_report import validate


class ScaleReport(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.rows=[]
        for scenario in ("idle","build"):
            for policy, latency in (("replay",10),("always",5)):
                self.rows.append(dict(scenario=scenario, repeat=0, policy=policy,request_index=0,
                    session="A",prompt_sha256="p",output_sha256="o",resumed=True,ttft_ms=latency,
                    completion_ms=latency+1,logical_write_bytes=0,action="resident",memory={}))
        manifest=dict(policies=["replay","always"],repeats=1,trace_requests=1,model_source="fixture",
            model_sha256="m",server_sha256="s",platform="fixture",trace="mixed")
        (self.root/"manifest.json").write_text(json.dumps(manifest))
        summary=dict(policies=aggregate(self.rows),requests=len(self.rows),output_consistency=output_consistency(self.rows),
                     verification=[dict(repeat=0,same_prompt_match=True,extended_prompt_match=True)],
                     builds=[dict(policy="always",overlap_fraction=.95)])
        (self.root/"summary.json").write_text(json.dumps(summary))
        self.write_rows()
    def write_rows(self):
        (self.root/"events.jsonl").write_text("".join(json.dumps(r)+"\n" for r in self.rows))
    def test_success(self):
        report=validate(self.root)
        self.assertEqual(report["requests"],4)
        self.assertEqual(report["paired_vs_replay"][0]["median_reduction_pct"],50)
        self.assertTrue(report["restoration_verified"])
    def test_duplicate_fails(self):
        self.rows.append(self.rows[0])
        self.write_rows()
        with self.assertRaises(ValueError): validate(self.root)
    def test_trace_mismatch_fails(self):
        self.rows[-1]["prompt_sha256"]="bad"
        self.write_rows()
        with self.assertRaises(ValueError): validate(self.root)
