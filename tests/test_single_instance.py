from concurrent.futures import ThreadPoolExecutor
import subprocess
import sys
import unittest
from uuid import uuid4

from notebook.single_instance import SingleInstance


@unittest.skipUnless(sys.platform == "win32", "Uses Windows named synchronization objects")
class SingleInstanceTests(unittest.TestCase):
    def test_concurrent_relaunches_activate_the_primary_and_exit(self):
        name = fr"Local\COTWNotebook-test-{uuid4()}"
        primary = SingleInstance.acquire(name)
        self.assertIsNotNone(primary)
        child_code = (
            "import sys; from notebook.single_instance import SingleInstance; "
            "sys.exit(0 if SingleInstance.acquire(sys.argv[1]) is None else 1)"
        )

        def relaunch(_):
            return subprocess.run([sys.executable, "-c", child_code, name], timeout=10).returncode

        try:
            self.assertFalse(primary.take_activation_request())
            with ThreadPoolExecutor(max_workers=4) as pool:
                self.assertEqual(list(pool.map(relaunch, range(4))), [0, 0, 0, 0])
            self.assertTrue(primary.take_activation_request())
            self.assertFalse(primary.take_activation_request())
        finally:
            primary.close()

        replacement = SingleInstance.acquire(name)
        self.assertIsNotNone(replacement)
        try:
            self.assertFalse(replacement.take_activation_request())
        finally:
            replacement.close()
