import json, os, shutil, subprocess as sp, tempfile, time, sys
from pathlib import Path

base = Path(os.environ["TMPDIR"])
codex = shutil.which("codex")
tools = ["build_fixture", "inspect_fixture"]
sp.run(["gcc", "-static", "-O2", "tool.c", "-o", base/"tool"], check=True)
sp.run(["go", "build", "-o", base/"model", "model.go"], check=True,
       env=dict(os.environ, CGO_ENABLED="0", GOCACHE=str(base/"cache")))

def trial(mode, job):
    work = job/"work"
    work.mkdir()
    flags = ["runsc", "--root="+str(job/"state"), "--rootless",
             "--ignore-cgroups", "--network=none", "--platform=systrap"]
    (job/"state").mkdir()

    def bundle(name):
        d = job/name
        d.mkdir()
        root = d/"rootfs"
        root.mkdir()
        server = name == "agent"
        if server:
            shutil.copyfile(codex, root/"codex")
            (root/"codex").chmod(0o755)
            shutil.copy(base/"model", root)
        if not server or mode == "shared":
            shutil.copy(base/"tool", root)
        for folder in ["tmp","work","agent"]:
            (root/folder).mkdir()
        sp.run(["runsc","spec"], cwd=d, check=True)
        path = d/"config.json"
        spec = json.loads(path.read_text())
        proc = spec["process"]
        proc.update(args=["/model","/codex"] if server else ["/tool",name],
                    env=["PATH=/","HOME=/agent","CODEX_HOME=/agent"], cwd="/work",
                    capabilities={})
        if not server:
            limit = 128 if name == tools[0] else 32
            proc["rlimits"] = [dict(type="RLIMIT_NOFILE",soft=limit,hard=limit)]
        spec["mounts"].append(dict(destination="/tmp",type="tmpfs",source="tmpfs"))
        if server: spec["mounts"].append(dict(destination="/agent",type="tmpfs",source="tmpfs"))
        if not server or mode=="shared":
            access = "ro" if name==tools[1] else "rw"
            spec["mounts"].append(dict(destination="/work",type="bind",
                source=str(work),options=["rbind",access,"nosuid","nodev","noexec"]))
        path.write_text(json.dumps(spec))
        return flags+["run","--bundle",str(d),name]

    env = dict(PATH="/usr/bin:/bin",HOME=str(job),CODEX_HOME=str(job))
    cmd = [base/"model",codex] if mode=="tools" else bundle("agent")
    commands = {t:flags+["exec","agent","/tool",t] if mode=="shared" else bundle(t) for t in tools}
    start = time.monotonic()
    p = sp.Popen(cmd, stdin=sp.PIPE, stdout=sp.PIPE, text=True, cwd=job,
                 env=env if mode=="tools" else None)
    def send(**msg):
        print(json.dumps(msg),file=p.stdin,flush=True)
    def receive():
        line=p.stdout.readline()
        if not line: raise RuntimeError("server exited")
        msg=json.loads(line)
        if "error" in msg: raise RuntimeError(msg["error"])
        return msg
    def rpc(i,method,**params):
        send(id=i,method=method,params=params)
        while True:
            msg=receive()
            if msg.get("id")==i and "result" in msg: return msg["result"]
    try:
        rpc(1,"initialize",clientInfo=dict(name="lab",version="1"),capabilities=dict(experimentalApi=True))
        send(method="initialized")
        cwd=str(work) if mode=="tools" else "/work"
        specs=[dict(type="function",name=t,description=t,inputSchema={"type":"object","properties":{}}) for t in tools]
        thread=rpc(2,"thread/start",cwd=cwd,ephemeral=True,sandbox="read-only",
                   approvalPolicy="never",dynamicTools=specs)
        ready=round(1000*(time.monotonic()-start),2)
        rpc(3,"turn/start",threadId=thread["thread"]["id"],input=[dict(type="text",text="Build then inspect.")])
        calls=[]
        while True:
            m=receive()
            method=m.get("method")
            if method=="turn/completed":
                assert m["params"]["turn"]["status"]=="completed" and len(calls)==2,m
                break
            if method=="error": raise RuntimeError(m)
            if "id" not in m: continue
            if method!="item/tool/call": raise RuntimeError(method)
            t=m["params"]["tool"]
            if t!=tools[len(calls)] or m["params"]["arguments"]!={}: raise ValueError(t)
            before=time.monotonic()
            result=sp.check_output(commands[t],text=True,timeout=10)
            calls.append(dict(tool=t,ms=round(1000*(time.monotonic()-before),2),**json.loads(result)))
            send(id=m["id"],result=dict(success=True,contentItems=[dict(type="inputText",text=result)]))
        print(json.dumps(dict(mode=mode,ready_ms=ready,turn_end_ms=round(1000*(time.monotonic()-start),2),calls=calls)),flush=True)
    finally:
        p.stdin.close()
        try: p.wait(timeout=5)
        except sp.TimeoutExpired:
            p.kill()
            p.wait()

for mode in sys.argv[1:]:
    with tempfile.TemporaryDirectory(dir=base) as job:
        trial(mode,Path(job))
