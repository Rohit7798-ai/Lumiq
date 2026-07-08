import uuid
import tempfile
import subprocess
import logging
from pathlib import Path
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ml_sandbox")

app = FastAPI(
    title="ML Sandbox Executor",
    description="Microservice to execute Python code in a containerized Docker sandbox.",
    version="1.0.0"
)

class ExecuteRequest(BaseModel):
    code: str = Field(..., description="The Python code to be executed in the sandbox.")

class ExecuteResponse(BaseModel):
    stdout: str = Field(..., description="Standard output from executing the code.")
    stderr: str = Field(..., description="Standard error output from executing the code.")
    return_code: int = Field(..., description="Exit code of the execution process.")
    timeout: bool = Field(..., description="Flag indicating if the execution timed out.")

@app.post("/execute", response_model=ExecuteResponse)
def execute_code(request: ExecuteRequest):
    # Unique container name for clean tracking/termination
    container_name = f"ml_sandbox_{uuid.uuid4().hex}"
    
    with tempfile.TemporaryDirectory() as tmp_dir:
        # Write user code to script.py inside the temporary directory
        script_path = Path(tmp_dir) / "script.py"
        script_path.write_text(request.code, encoding="utf-8")
        
        # Build Docker execution command
        # - --rm: Clean up the container when it exits
        # - --network none: Disable network access
        # - -m 512m: Enforce 512 MB memory limit
        # - -v <temp_dir>:/app: Mount the temp directory containing the script
        # - ml-sandbox-image: The Docker image to run
        # - python /app/script.py: Executed command
        cmd = [
            "docker", "run", "--rm",
            "--name", container_name,
            "--network", "none",
            "-m", "512m",
            "-v", f"{Path(tmp_dir).absolute()}:/app",
            "ml-sandbox-image",
            "python", "/app/script.py"
        ]
        
        logger.info(f"Running command: {' '.join(cmd)}")
        
        try:
            # Execute with a 90-second timeout (matches sandbox execution limit)
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=90
            )
            return ExecuteResponse(
                stdout=result.stdout,
                stderr=result.stderr,
                return_code=result.returncode,
                timeout=False
            )
        except subprocess.TimeoutExpired:
            logger.warning(f"Execution timed out. Killing container: {container_name}")
            # Ensure container is terminated immediately
            # ponytail: kill container on timeout to avoid leaking CPU/memory on host
            subprocess.run(
                ["docker", "kill", container_name],
                capture_output=True,
                text=True
            )
            return ExecuteResponse(
                stdout="",
                stderr="Execution timed out after 90 seconds.",
                return_code=-1,
                timeout=True
            )
        except Exception as e:
            logger.error(f"Error during sandbox execution: {str(e)}")
            raise HTTPException(
                status_code=500,
                detail=f"Sandbox execution failed: {str(e)}"
            )
