#!/usr/bin/env python3
import subprocess
import sys

# Run all tests
cmd = [
    "python", "-m", "pytest", 
    "tests/unit/",
    "--cov=app",
    "--cov-report=term-missing",
    "--cov-report=html",
    "-v"
]

try:
    result = subprocess.run(cmd, capture_output=True, text=True)
    print(result.stdout)
    if result.stderr:
        print("STDERR:", result.stderr)
    print(f"Exit code: {result.returncode}")
except Exception as e:
    print(f"Error running tests: {e}")