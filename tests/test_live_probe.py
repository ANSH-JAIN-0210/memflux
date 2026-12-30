import unittest
from memflux.live_probe import aggregate, percentile, prompt_for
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
