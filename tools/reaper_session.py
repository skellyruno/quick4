"""Disposable REAPER Linux lifecycle smoke test. Uses a supplied licensed/evaluation executable.
No install, licensing changes, user projects, existing preferences, or physical audio device.
"""
import argparse,json,math,os,re,shutil,struct,sys,tempfile,wave
from pathlib import Path
from tools.cached_build import tree_sha
from tools.project_audit import prefix,sha
from tools.skelliere_probe import identity,isolated_env
from tools.process_monitor import run_monitored

LUA=r'''
local root=os.getenv("QUICK4_REAPER_ROOT")
local evidence=os.getenv("QUICK4_REAPER_EVIDENCE")
local product=os.getenv("QUICK4_REAPER_PRODUCT")
local parameter=os.getenv("QUICK4_REAPER_PARAMETER")
local seconds=tonumber(os.getenv("QUICK4_REAPER_SECONDS"))
local cycles=tonumber(os.getenv("QUICK4_REAPER_CYCLES"))
local safe=false
local result={host="REAPER",host_version=reaper.GetAppVersion(),editor_opens=0,editor_closes=0,peak=0,play_seconds=0,unload_during_playback=false,project_reopened=false}
local function check(x,message) if not x then error(message,2) end end
local function report(ok,message)
  result.passed=ok;result.error=message or ""
  local f=assert(io.open(evidence.."/reaper-native.tsv","w"))
  for k,v in pairs(result) do f:write(k,"\t",tostring(v):gsub("[\r\n\t]"," "),"\n") end
  f:close()
  if safe then reaper.OnStopButton();reaper.defer(function() reaper.Main_OnCommand(40004,0) end) end
end
local function run(fn)
  local ok,err=xpcall(fn,debug.traceback)
  if not ok then report(false,err) end
end
local function visible(track,fx)
  local w=reaper.TrackFX_GetFloatingWindow(track,fx)
  return w~=nil and w~=0
end
local track,second,fx,param,saved,start,next_event,phase,project
local function verify_reopen()
  local _,filename=reaper.EnumProjects(-1,"")
  check(filename==project,"Unexpected reopened project")
  check(reaper.CountTracks(0)==2,"Track count not restored")
  local t=reaper.GetTrack(0,0);local s=reaper.GetTrack(0,1)
  check(reaper.TrackFX_GetCount(t)==1 and reaper.TrackFX_GetCount(s)==1,"FX count not restored")
  check(not reaper.TrackFX_GetOffline(t,0) and not reaper.TrackFX_GetOffline(s,0),"Restored plugin is offline")
  local ok,name=reaper.TrackFX_GetParamName(t,0,param,"")
  check(ok and name==parameter,"Parameter identity changed")
  local value=reaper.TrackFX_GetParamNormalized(t,0,param)
  result.recall_error=math.abs(value-saved)
  result.restored_value=value
  check(result.recall_error<0.005,"Project state not restored")
  result.project_reopened=true
  -- Save a second disposable copy if the host considers reopening dirty.
  if reaper.IsProjectDirty(0)~=0 then reaper.Main_SaveProjectEx(0,evidence.."/verified.rpp",8) end
  report(true)
end
local function tick()
  run(function()
    local now=reaper.time_precise()
    check(reaper.GetPlayState()&1==1,"Transport stopped before lifecycle test completed")
    local position=reaper.GetPlayPosition2()
    result.play_seconds=math.max(result.play_seconds,position)
    local peak=reaper.Track_GetPeakInfo(track,0)
    check(peak==peak and peak>=0 and peak<100,"Invalid host meter")
    result.peak=math.max(result.peak,peak)
    if now>=next_event and result.editor_closes<cycles then
      if phase=="open" then reaper.TrackFX_Show(track,fx,3);phase="verify_open"
      elseif phase=="verify_open" then check(visible(track,fx),"Floating editor did not open");result.editor_opens=result.editor_opens+1;reaper.TrackFX_Show(track,fx,2);phase="verify_close"
      else check(not visible(track,fx),"Floating editor did not close");result.editor_closes=result.editor_closes+1;phase="open" end
      next_event=now+0.20
    end
    if now-start>=seconds and result.editor_closes==cycles then
      check(result.play_seconds>=seconds*0.75 and result.peak>0.00001,"Audio transport or track output not established")
      check(reaper.TrackFX_Delete(second,0),"Could not unload second instance")
      check(reaper.TrackFX_GetCount(second)==0 and reaper.GetPlayState()&1==1,"Unload during playback failed")
      result.unload_during_playback=true
      reaper.OnStopButton()
      reaper.Main_openProject("noprompt:"..project)
      reaper.defer(function() run(verify_reopen) end)
    else reaper.defer(tick) end
  end)
end
local audio_deadline
local function begin_session()
  run(function()
  local ok,mode=reaper.GetAudioDeviceInfo("MODE");result.audio_mode=mode or ""
  result.audio_running=reaper.Audio_IsRunning()
  if not ok or result.audio_running==0 then
    check(reaper.time_precise()<audio_deadline,"Dummy audio failed to initialize within startup deadline")
    reaper.defer(begin_session);return
  end
  check(ok and mode:lower():find("dummy",1,true),"Expected dummy audio device")
  local sr,rate=reaper.GetAudioDeviceInfo("SRATE");local bs,block=reaper.GetAudioDeviceInfo("BSIZE")
  check(sr and bs and tonumber(rate) and tonumber(block),"Could not read actual device settings")
  result.sample_rate=tonumber(rate);result.block_size=tonumber(block)
  local matches={}
  for i=0,100000 do
    local found,name,ident=reaper.EnumInstalledFX(i)
    if not found then break end
    local label="VST3: "..product
    if name==label or name:sub(1,#label+2)==label.." (" then matches[#matches+1]={name=name,ident=ident} end
  end
  check(#matches==1,"Expected exactly one matching installed VST3, found "..#matches)
  result.fx_name=matches[1].name;result.fx_ident=matches[1].ident
  for i=0,1 do
    reaper.InsertTrackAtIndex(i,true)
    local t=reaper.GetTrack(0,i)
    local index=reaper.TrackFX_AddByName(t,matches[1].name,false,-1)
    check(index==0 and reaper.TrackFX_GetCount(t)==1 and not reaper.TrackFX_GetOffline(t,index),"Could not load actual VST3")
    local exists,kind=reaper.TrackFX_GetNamedConfigParm(t,index,"fx_type")
    check(exists and kind=="VST3","Loaded effect is not VST3")
    local item=reaper.AddMediaItemToTrack(t);local take=reaper.AddTakeToMediaItem(item)
    local source=reaper.PCM_Source_CreateFromFile(evidence.."/stimulus.wav")
    check(source and reaper.SetMediaItemTake_Source(take,source),"Could not assign original fixture audio")
    reaper.SetMediaItemInfo_Value(item,"D_POSITION",0);reaper.SetMediaItemInfo_Value(item,"D_LENGTH",seconds+30)
    if i==0 then track=t;fx=index else second=t end
  end
  result.instances=2
  for i=0,reaper.TrackFX_GetNumParams(track,fx)-1 do
    local got,name=reaper.TrackFX_GetParamName(track,fx,i,"")
    if got and name==parameter then check(param==nil,"Ambiguous parameter name");param=i end
  end
  check(param~=nil,"Requested automation parameter absent")
  local previous=reaper.TrackFX_GetParamNormalized(track,fx,param)
  saved=previous>0.5 and 0.25 or 0.75
  check(reaper.TrackFX_SetParamNormalized(track,fx,param,saved),"Host parameter change failed")
  result.saved_value=reaper.TrackFX_GetParamNormalized(track,fx,param)
  check(math.abs(result.saved_value-saved)<0.005,"Host parameter value not acknowledged")
  saved=result.saved_value
  project=evidence.."/fixture.rpp"
  reaper.SetEditCurPos(0,false,false);reaper.Main_SaveProjectEx(0,project,8)
  check(reaper.file_exists(project),"Could not save disposable project")
  reaper.UpdateArrange();reaper.OnPlayButton()
  start=reaper.time_precise();next_event=start+0.5;phase="open"
  reaper.defer(tick)
  end)
end
run(function()
  check(root and evidence and product and parameter and seconds and cycles,"Missing isolated session configuration")
  check(reaper.GetResourcePath()==root,"Unexpected resource directory: refusing user project interaction")
  local _,filename=reaper.EnumProjects(-1,"")
  check(filename=="" and reaper.CountTracks(0)==0,"Expected a new empty project")
  safe=true
  reaper.Audio_Init()
  audio_deadline=reaper.time_precise()+10
  reaper.defer(begin_session)
end)
'''

def stimulus(path,seconds,rate=48000):
    with wave.open(str(path),"wb") as w:
        w.setnchannels(2);w.setsampwidth(2);w.setframerate(rate)
        for start in range(0,seconds*rate,4096):
            out=bytearray()
            for i in range(start,min(start+4096,seconds*rate)):
                t=i/rate;x=int(32767*(.07*math.sin(2*math.pi*173*t)+.025*math.sin(2*math.pi*4300*t)))
                out.extend(struct.pack("<hh",x,int(x*.8)))
            w.writeframesraw(out)

def read_native(path):
    values={}
    for line in path.read_text(encoding="utf-8").splitlines():
        k,v=line.split("\t",1)
        if k in values:raise ValueError("Duplicate REAPER report key")
        values[k]=v
    for k in ("editor_opens","editor_closes","instances","sample_rate","block_size","audio_running"):
        if k in values:values[k]=int(float(values[k]))
    for k in ("peak","play_seconds","saved_value","restored_value","recall_error"):
        if k in values:values[k]=float(values[k])
    for k in ("passed","unload_during_playback","project_reopened"):
        if k in values:
            if values[k] not in ("true","false"):raise ValueError("Invalid boolean evidence")
            values[k]=values[k]=="true"
    return values

def findings(n,seconds,cycles):
    errors=[]
    if n.get("host")!="REAPER" or not n.get("host_version") or not n.get("fx_ident"):errors.append("Missing host or plugin identity")
    if n.get("passed") is not True:errors.append(n.get("error","REAPER script failed"))
    if n.get("instances")!=2 or n.get("editor_opens")!=cycles or n.get("editor_closes")!=cycles:errors.append("Incomplete native host lifecycle")
    for k in ("project_reopened","unload_during_playback"):
        if n.get(k) is not True:errors.append("Unverified "+k)
    for k,lo,hi in (("play_seconds",seconds*.75,seconds+30),("peak",.00001,100),("recall_error",0,.004999),("sample_rate",8000,384000),("block_size",16,16384)):
        v=n.get(k)
        if not isinstance(v,(int,float)) or isinstance(v,bool) or not math.isfinite(v) or not lo<=v<=hi:errors.append("Invalid or missing "+k)
    if "dummy" not in n.get("audio_mode","").lower():errors.append("Dummy device not verified")
    return errors

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("reaper","bundle","commit-file","output"):p.add_argument("--"+k,type=Path,required=True)
    for k in ("reaper-sha256","module-sha256","product","parameter"):p.add_argument("--"+k,required=True)
    p.add_argument("--seconds",type=int,default=12);p.add_argument("--cycles",type=int,default=5)
    a=p.parse_args(argv)
    try:
        if not sys.platform.startswith("linux"):raise ValueError("This REAPER dummy-audio adapter currently requires Linux")
        host,bundle,out=a.reaper.resolve(),a.bundle.resolve(),a.output.resolve()
        if bundle.suffix!=".vst3" or not bundle.is_dir() or out.is_relative_to(bundle) or bundle.is_relative_to(out):raise ValueError("Invalid disposable test paths")
        if not 6<=a.seconds<=120 or not 1<=a.cycles<=30:raise ValueError("Invalid REAPER workload")
        if not re.fullmatch("[a-f0-9]{64}",a.reaper_sha256) or sha(host)!=a.reaper_sha256:raise ValueError("REAPER executable checksum mismatch")
        native=bundle/"Contents/x86_64-linux"/(bundle.stem+".so")
        prov=identity(native,a.commit_file,a.module_sha256);original=tree_sha(bundle)
        out.mkdir(parents=True,exist_ok=False);report={**prov,"host_sha256":a.reaper_sha256,"host_type":"REAPER-dummy-audio","daw_verified":False,"fl_studio_verified":False,"physical_audio_device":False,"passed":False,"findings":[]}
        try:
            stimulus(out/"stimulus.wav",a.seconds+30)
            with tempfile.TemporaryDirectory(prefix="quick4-reaper-") as temp:
                home=Path(temp);env=isolated_env(home);resource=home/"resource";resource.mkdir();plugins=home/".vst3";plugins.mkdir()
                staged=plugins/bundle.name;shutil.copytree(bundle,staged)
                if tree_sha(staged)!=original:raise ValueError("Staged bundle mismatch")
                ini=resource/"reaper.ini"
                ini.write_text("[reaper]\naudiocfgopen=0\nloadlastproj=0\nvstpath="+str(plugins)+"\nvstpath64="+str(plugins)+"\n[audioconfig]\naudiodev=dummy\nmode=0\n",encoding="utf-8")
                lua=out/"quick4-session.lua";lua.write_text(LUA,encoding="utf-8")
                env.update(QUICK4_REAPER_ROOT=str(resource),QUICK4_REAPER_EVIDENCE=str(out),QUICK4_REAPER_PRODUCT=a.product,QUICK4_REAPER_PARAMETER=a.parameter,QUICK4_REAPER_SECONDS=str(a.seconds),QUICK4_REAPER_CYCLES=str(a.cycles))
                execution=run_monitored([*prefix(window_manager=True),host,"-newinst","-cfgfile",ini,"-nosplash","-new",lua],out/"reaper.log",out/"monitor.json",timeout=a.seconds+120,env=env,cwd=home)
                report["execution"]={k:execution[k] for k in ("exit_code","timed_out","elapsed_s")}
                if execution["exit_code"]!=0 or execution["timed_out"]:report["findings"].append("REAPER failed to exit normally")
                if tree_sha(bundle)!=original or tree_sha(staged)!=original or sha(host)!=a.reaper_sha256:report["findings"].append("Source bundle, staged bundle or host changed")
                if (out/"reaper-native.tsv").is_file():
                    n=read_native(out/"reaper-native.tsv");report["native"]=n;report["findings"]+=findings(n,a.seconds,a.cycles)
                else:report["findings"].append("No completed REAPER script evidence; possible startup dialog or failed scan")
                if not (out/"fixture.rpp").is_file():report["findings"].append("Disposable project not saved")
            report["passed"]=not report["findings"];report["daw_verified"]=report["passed"]
        except (OSError,ValueError,KeyError,RuntimeError) as e:report["findings"].append(str(e))
        report["scope"]="REAPER dummy-device smoke only. Native script verifies transport, track peak, floating editor cycles, unloading during playback, project reopen and one parameter recall. No physical audio, crackle detection, FL Studio, or release certification."
        with (out/"reaper-review.json").open("x",encoding="utf-8") as f:json.dump(report,f,indent=2)
        print(json.dumps(report,indent=2));return 0 if report["passed"] else 1
    except (OSError,ValueError,KeyError,TypeError) as e:print(str(e),file=sys.stderr);return 1
if __name__=="__main__":raise SystemExit(main())
