"""Bounded monitoring of local test subprocesses (not an audio CPU profiler)."""
from __future__ import annotations
import json, subprocess, time, math
from pathlib import Path
import psutil

def run_monitored(command, log, report, timeout=180, interval=.15, env=None, cwd=None):
    if not math.isfinite(timeout) or not math.isfinite(interval) or timeout<=0 or not .05<=interval<=5:
        raise ValueError("Invalid timeout or sampling interval")
    log,report=Path(log),Path(report)
    if log.exists() or report.exists(): raise FileExistsError("Choose new log and report files")
    start=time.monotonic(); samples=[]; seen={}; peak=0; timed_out=False
    with log.open("x",encoding="utf-8") as out:
        p=subprocess.Popen([str(x) for x in command],stdout=out,stderr=subprocess.STDOUT,env=env,cwd=cwd)
        root=psutil.Process(p.pid)
        try:
            while True:
                elapsed=time.monotonic()-start; rss=0; live=0
                try: processes=[root,*root.children(recursive=True)]
                except (psutil.NoSuchProcess,psutil.AccessDenied): processes=[]
                for child in processes:
                    try:
                        with child.oneshot():
                            key=(child.pid,child.create_time())
                            times=child.cpu_times()
                            seen[key]=max(seen.get(key,0.),times.user+times.system)
                            rss+=child.memory_info().rss; live+=1
                    except (psutil.NoSuchProcess,psutil.AccessDenied): pass
                peak=max(peak,rss)
                samples.append({"elapsed_s":round(elapsed,4),"rss_sum_bytes":rss,"observed_cpu_s":round(sum(seen.values()),4),"processes":live})
                if p.poll() is not None: break
                if elapsed>=timeout:
                    timed_out=True
                    # Only terminate the observed child tree, never unrelated DAWs.
                    for child in reversed(processes):
                        try: child.terminate()
                        except (psutil.NoSuchProcess,psutil.AccessDenied): pass
                    _,alive=psutil.wait_procs(processes,timeout=2)
                    for child in alive:
                        try: child.kill()
                        except (psutil.NoSuchProcess,psutil.AccessDenied): pass
                    break
                time.sleep(interval)
        finally:
            if p.poll() is None:
                p.kill()
            code=p.wait()
    result={"exit_code":code,"timed_out":timed_out,"elapsed_s":round(time.monotonic()-start,4),
            "peak_sampled_rss_sum_bytes":peak,"observed_cpu_s":round(sum(seen.values()),4),
            "sample_interval_s":interval,"samples":samples,
            "note":"Process-tree RSS may double count shared memory; short-lived children or peaks can be missed. Not DAW audio CPU or leak certification."}
    with report.open("x",encoding="utf-8") as f: json.dump(result,f,indent=2)
    return result
