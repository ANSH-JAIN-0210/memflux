import unittest
from memflux.live_probe import aggregate, percentile, prompt_for, trace_requests, output_consistency
class LiveProbeTest(unittest.TestCase):
    def test_percentile(self):
        self.assertEqual(percentile([1,2,3,4,5], .95),5)
    def test_summary(self):
        rows=[dict(scenario="idle",policy="always",resumed=True,ttft_ms=5,
                   logical_write_bytes=7,action="restore",memory={"VmRSS_kib":20}),
              dict(scenario="idle",policy="always",resumed=True,ttft_ms=7,
                   logical_write_bytes=9,action="resident",memory={"VmRSS_kib":30})]
        x=aggregate(rows)[0]
        self.assertEqual(x["p50_resume_ms"],6)
        self.assertEqual(x["writes_bytes"],16)
        self.assertEqual(x["max_sampled_rss_kib"],30)
    def test_trace_distinct(self):
        self.assertEqual(len({prompt_for(x) for x in "ABCD"}),4)
    def test_mixed_trace(self):
        trace=trace_requests("mixed",2,3)
        self.assertEqual(len(trace),24)
        self.assertEqual(trace,trace_requests("mixed",2,3))
        self.assertEqual(sum(k.startswith("E-") for k,p in trace),2)
        self.assertEqual(len({p for k,p in trace if k.startswith("E-")}),2)
        self.assertTrue(len(trace[0][1])>len(trace[1][1]))
    def test_output_consistency(self):
        rows=[{"prompt_sha256":"p","output_sha256":"a"},{"prompt_sha256":"p","output_sha256":"b"},
              {"prompt_sha256":"q","output_sha256":"a"}]
        self.assertEqual(output_consistency(rows),{"unique_prompts":2,"mismatch_count":1,"mismatched_prompt_sha256":["p"]})
    def test_no_resumed(self):
        row=dict(scenario="idle",policy="always",resumed=False,ttft_ms=5,
                 logical_write_bytes=0,action="new",memory={})
        self.assertIsNone(aggregate([row])[0]["p95_resume_ms"])
