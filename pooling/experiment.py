"""Sequential, single-slot profile pools. Only run the supplied fixtures."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
import time
from contextlib import contextmanager, ExitStack

HERE = Path(__file__).resolve().parent


def timed(fn, *args):
    start = time.monotonic_ns()
    result = fn(*args)
    return result, round((time.monotonic_ns() - start) / 1e6, 3)


class Lab:
    def __init__(self, path):
        self.path = path
        self.seq = 0
        self.flags = ["runsc", "--root=" + str(path / "state"), "--rootless",
                      "--ignore-cgroups", "--network=none", "--platform=systrap"]
        (path / "state").mkdir()
        workspace = path / "work"
        workspace.mkdir()
        (workspace / "input").write_text("fixture\n")
        root = path / "rootfs"
        for name in ["tmp", "work", "bin"]:
            (root / name).mkdir(parents=True)
        for binary in ["/bin/bash", "/bin/sleep"]:
            for name in [binary, *sp.check_output(["ldd", binary], text=True).split()]:
                if name.startswith("/"):
                    dest = root / name[1:]
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy(name, dest)
        shutil.copy(HERE / "gh", root / "bin")
        sp.run(["runsc", "spec"], cwd=path, check=True)
        self.spec = json.loads((path / "config.json").read_text())

    def prepare(self, profile, script=None):
        self.seq += 1
        name = f"box{self.seq}"
        bundle = self.path / name
        bundle.mkdir()
        spec = json.loads(json.dumps(self.spec))
        spec["root"] = dict(path=str(self.path / "rootfs"), readonly=True)
        spec["process"].update(args=["/bin/bash", "-c", script] if script else
                               ["/bin/sleep", "300"], capabilities={},
                               env=["PATH=/bin", "HOME=/tmp"], cwd="/work")
        spec["mounts"].extend([
            dict(destination="/tmp", type="tmpfs", source="tmpfs"),
            dict(destination="/work", type="bind", source=str(self.path / "work"),
                 options=["rbind", profile, "noexec", "nosuid", "nodev"])])
        (bundle / "config.json").write_text(json.dumps(spec))
        return name, str(bundle)

    def fresh(self, profile, script):
        name, bundle = self.prepare(profile, script)
        return sp.check_output(self.flags + ["run", "--bundle", bundle, name],
                               timeout=15, text=True).strip()

    @contextmanager
    def worker(self, profile):
        name, bundle = self.prepare(profile)
        sp.run(self.flags + ["run", "--detach", "--bundle", bundle, name],
               check=True, stdin=sp.DEVNULL, stdout=sp.DEVNULL, timeout=15)
        try:
            yield self.flags + ["exec", "--cwd=/work", "--env=PATH=/bin",
                                name, "/bin/bash", "-c"]
        finally:
            sp.run(self.flags + ["delete", "--force", name], check=True, timeout=15)


def execute(cmd, script):
    return sp.check_output(cmd + [script], text=True, timeout=10).strip()


def bench(lab):
    # Model independent clients alternating calls on the same project.
    script = """read -r value </work/input && [[ $value == fixture ]] || exit 1
    [[ -e /tmp/private ]] && printf T || printf -
    [[ -e /work/output ]] && printf W || printf -
    if ( : >/work/check ) 2>/dev/null; then printf +; else printf -; fi
    """
    modes = ["fresh", "pool", "bash", "single"]
    for i in range(10):
        for mode in modes[i % 4:] + modes[:i % 4]:
            begin = time.monotonic_ns()
            with ExitStack() as stack:
                workers = {}
                def start(profile):
                    return stack.enter_context(lab.worker(profile))
                for j, profile in enumerate(["rw", "ro", "rw", "ro"]):
                    operation = script
                    if j == 0:
                        operation += "echo private >/tmp/private; echo public >/work/output"
                    prep = 0
                    if mode == "fresh":
                        seen, ms = timed(lab.fresh, profile, operation)
                    else:
                        key = "rw" if mode == "bash" else profile
                        if key not in workers or mode == "single":
                            workers[key], prep = timed(start, key)
                        seen, ms = timed(execute, workers[key], operation)
                    print(json.dumps(dict(mode=mode, trial=i, call=j, profile=profile,
                                          seen=seen, ms=ms, setup_ms=prep)), flush=True)
            print(json.dumps(dict(mode=mode, trial=i, total_ms=round(
                (time.monotonic_ns()-begin)/1e6, 3))), flush=True)
            for file in ("output", "check"):
                (lab.path / "work" / file).unlink(missing_ok=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as tmp:
        bench(Lab(Path(tmp)))
