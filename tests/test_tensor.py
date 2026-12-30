import tempfile
import unittest
try:
    import numpy as np
    from memflux.tensor_probe import TinyAttention
except ImportError:
    np=None

@unittest.skipIf(np is None,"optional NumPy required")
class Tensor(unittest.TestCase):
    def test_checkpoint_logits(self):
        with tempfile.TemporaryDirectory() as d:
            b=TinyAttention(d)
            b.forward(0,"a test prefix")
            b.save(0,"cache.kv")
            b.erase(0)
            b.restore(0,"cache.kv")
            restored=b.forward(0,"a test prefix extended")
            fresh=b.forward(1,"a test prefix extended")
            np.testing.assert_allclose(restored,fresh,rtol=1e-12,atol=1e-12)

    def test_changed_prefix(self):
        with tempfile.TemporaryDirectory() as d:
            b=TinyAttention(d)
            b.forward(0,"alpha")
            actual=b.forward(0,"other")
            expected=b.forward(1,"other")
            np.testing.assert_allclose(actual,expected,rtol=1e-12,atol=1e-12)
