"""Transport for the pinned local tools. No credential goes on process argv."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys

here = Path(__file__).resolve().parent
scripts = here / 'provider'
sys.path[:0] = [str(scripts), str(here / 'deps')]
start = subprocess.run
CACHE_RUN = """import sys,json,runpy
sys.argv=json.load(sys.stdin)
runpy.run_path(sys.argv[0],run_name='__main__')
"""

def piped(argv, **kwargs):
    # Only redirect the cache CLI transport. Execute the unmodified CLI with
    # identical arguments, in an isolated interpreter and with an anonymous pipe.
    if len(argv) < 3 or argv[0] != sys.executable or Path(argv[1]).resolve() != scripts / 'skill_cache_cli.py':
        raise ValueError("Unexpected process")
    return start([sys.executable, '-ISB', '-X', 'utf8', '-c', CACHE_RUN], input=json.dumps(argv[1:]), **kwargs)

subprocess.run = piped
args = json.load(sys.stdin)
if not isinstance(args, list) or not args or args[0] not in ('auth.py', 'issue.py', 'query.py'):
    raise ValueError("Unknown operation")
if args[0] == 'auth.py' and args[1] not in ('terms-check', 'terms-accept', 'send-sms', 'verify', 'token-verify'):
    raise ValueError("Unsupported auth method")
sys.argv = [str(scripts / args[0])] + args[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
