"""Kept-back tests for the invented greet program. They find it through $GREET."""

import os
import subprocess
import unittest

PROGRAM = os.environ["GREET"]


class Greet(unittest.TestCase):
    def test_greets_by_name(self):
        done = subprocess.run([PROGRAM, "Ada"], capture_output=True, text=True)
        self.assertEqual(done.stdout, "hello, Ada\n")

    def test_greets_the_world_by_default(self):
        done = subprocess.run([PROGRAM], capture_output=True, text=True)
        self.assertEqual(done.stdout, "hello, world\n")
