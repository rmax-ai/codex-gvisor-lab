"""Probe surviving processes and distinguish local state from shared mount state."""
from experiment import Lab, execute, Path, tempfile, os, json

seed = """
echo selected >/work/output
echo private >/tmp/private
export ONLY_FIRST=yes
/bin/sleep 120 </dev/null >/dev/null 2>&1 &
echo $! >/work/pid
"""
probe = """
read -r pid </work/pid
[[ -f /tmp/private ]] && printf tmp,
[[ -f /work/output ]] && printf work,
[[ -n $ONLY_FIRST ]] && printf env,
if [[ -r /proc/$pid/comm ]]; then
    read -r name </proc/$pid/comm
    [[ $name == sleep && $pid != 1 ]] && printf process,
fi
echo end
"""
with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as tmp:
    lab = Lab(Path(tmp))
    for i in range(3):
        with lab.worker("rw") as rw, lab.worker("ro") as ro:
            execute(rw, seed)
            for name, cmd in [("same", rw), ("different", ro)]:
                print(json.dumps([i, name, execute(cmd, probe)]))
        with lab.worker("rw") as replacement:
            print(json.dumps([i, "recycled", execute(replacement, probe)]))
        lab.fresh("rw", seed)
        print(json.dumps([i, "fresh", lab.fresh("rw", probe)]))
