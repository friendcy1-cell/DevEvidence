import subprocess
import sys
import unittest
from pathlib import Path


class RealExample(unittest.TestCase):
    def test_local_zip_app(self):
        demo = Path(__file__).resolve().parents[1] / "example" / "try_it.py"
        message = subprocess.check_output([sys.executable, "-I", "-B", str(demo)],
                                          timeout=40, text=True)
        self.assertIn('"deploy": "not_recorded"', message)
        self.assertIn("different_target", message)
