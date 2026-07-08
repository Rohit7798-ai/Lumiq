import unittest
from unittest.mock import patch, MagicMock
import subprocess
from fastapi.testclient import TestClient

# Import the app from main
from main import app

class TestSandboxAPI(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    @patch("subprocess.run")
    def test_execute_success(self, mock_run):
        # Setup mock subprocess.run response
        mock_process = MagicMock()
        mock_process.returncode = 0
        mock_process.stdout = "Hello World\n"
        mock_process.stderr = ""
        mock_run.return_value = mock_process

        payload = {"code": "print('Hello World')"}
        response = self.client.post("/execute", json=payload)
        
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["stdout"], "Hello World\n")
        self.assertEqual(data["stderr"], "")
        self.assertEqual(data["return_code"], 0)
        self.assertFalse(data["timeout"])

        # Verify docker run command arguments
        mock_run.assert_called_once()
        args = mock_run.call_args[0][0]
        self.assertIn("docker", args)
        self.assertIn("run", args)
        self.assertIn("--rm", args)
        
        # Verify network constraint
        network_idx = args.index("--network")
        self.assertEqual(args[network_idx + 1], "none")
        
        # Verify memory constraint
        mem_idx = args.index("-m")
        self.assertEqual(args[mem_idx + 1], "512m")
        
        self.assertIn("ml-sandbox-image", args)
        self.assertIn("python", args)

    @patch("subprocess.run")
    def test_execute_timeout(self, mock_run):
        # Simulate timeout on the first call to subprocess.run (docker run)
        # and success on the second call (docker kill)
        mock_run.side_effect = [
            subprocess.TimeoutExpired(cmd=["docker", "run"], timeout=15),
            MagicMock()  # for docker kill
        ]

        payload = {"code": "while True: pass"}
        response = self.client.post("/execute", json=payload)

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["timeout"])
        self.assertEqual(data["return_code"], -1)
        self.assertIn("timed out", data["stderr"].lower())

        # Verify docker kill was called
        self.assertEqual(mock_run.call_count, 2)
        kill_args = mock_run.call_args_list[1][0][0]
        self.assertIn("docker", kill_args)
        self.assertIn("kill", kill_args)

if __name__ == "__main__":
    unittest.main()
