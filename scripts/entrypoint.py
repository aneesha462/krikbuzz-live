"""Container only. Prepare a fresh mounted volume, drop privileges, then start."""
import os
from pathlib import Path

if os.getuid()==0:
    Path("/data").mkdir(exist_ok=True)
    os.chown("/data",10001,10001)
    os.setgroups([])
    os.setgid(10001)
    os.setuid(10001)

os.umask(0o077)
os.execvp("python",["python","-m","krikbuzz.server"])
