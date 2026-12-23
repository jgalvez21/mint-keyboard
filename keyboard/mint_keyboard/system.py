"""Small helpers for running commands and saving files."""
import json
import os
import subprocess
import sys


def log(message):
    print("mint-keyboard: rotation:", message, file=sys.stderr, flush=True)


def run(*command):
    """Run a command and return its output, or None if it failed."""
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=10,
                              env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired) as error:
        log(f"{command[0]}: {error}")
        return None
    if done.returncode:
        log(f"{' '.join(command)}: {done.stderr.strip()}")
        return None
    return done.stdout


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".new", "w") as file:
        json.dump(data, file)
    os.replace(path + ".new", path)
