import os
import subprocess
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


class Own(unittest.TestCase):
    def test_says_hello(self):
        done = subprocess.run([os.path.join(HERE, "greet"), "Bo"], capture_output=True, text=True)
        self.assertEqual(done.stdout, "hello, Bo\n")

    def test_can_fetch_a_web_page(self):
        subprocess.run(["curl", "-s", "https://example.com"], check=True)
