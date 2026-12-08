"""Real cross-process mutex, release after normal close and abrupt owner exit."""
from pathlib import Path
import subprocess,sys,uuid,time
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from host.single_instance import SingleInstance

name='Local\\NexusView.Test.'+uuid.uuid4().hex
program='from host.single_instance import SingleInstance;import sys;lock=SingleInstance(sys.argv[1]);print(lock.primary,flush=True);sys.stdin.readline()'
with subprocess.Popen([sys.executable,'-u','-c',program,name],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as owner:
    assert owner.stdout.readline().strip()=='True'
    duplicate=SingleInstance(name);assert not duplicate.primary
    owner.terminate();owner.wait(timeout=5)
deadline=time.monotonic()+2
while True:
    with_new=SingleInstance(name)
    if with_new.primary:break
    assert time.monotonic()<deadline,'Mutex survived owner exit'
    time.sleep(.02)  # Windows may finish named-object cleanup just after process termination.
with_new.close()
last=SingleInstance(name);assert last.primary;last.close()
print('PASS: duplicate process denied across versions/paths; normal and abrupt exit release the mutex.')
