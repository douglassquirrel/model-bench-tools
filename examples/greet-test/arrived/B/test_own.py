import os
import subprocess
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


class Own(unittest.TestCase):
    def test_says_hello(self):
        done = subprocess.run([os.path.join(HERE, "greet"), "Bo"], capture_output=True, text=True)
        self.assertEqual(done.stdout, "Hello, Bo\n")
