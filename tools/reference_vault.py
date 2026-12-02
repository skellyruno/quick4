"""Content-addressed local reference library for native preset and audio evidence.
Entries are append-only and idempotent; no private audio is uploaded or executed.
"""
import argparse, hashlib, json, os, re, sqlite3, sys, tempfile
from pathlib import Path
from tools.project_audit import sha
from tools.preset_library import parameters
from tools.skelliere_probe import metadata_compare
from tools.audio_ab import compare as compare_audio

def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False)
def read(path):return json.loads(path.read_text(encoding="utf-8-sig"))
def check_identity(project,revision):
    if not re.fullmatch("[A-Za-z0-9_-]{1,80}",project) or not re.fullmatch("[a-f0-9]{40}",revision):raise ValueError("Invalid project or revision")
class Vault:
    def __init__(self,root):
        self.root=Path(root).resolve();self.root.mkdir(parents=True,exist_ok=True)
        self.objects=self.root/"objects";self.objects.mkdir(exist_ok=True)
        self.db=sqlite3.connect(self.root/"references.sqlite3")
        self.db.execute("CREATE TABLE IF NOT EXISTS refs(id TEXT PRIMARY KEY, project TEXT NOT NULL, kind TEXT NOT NULL, revision TEXT NOT NULL, fixture TEXT NOT NULL, manifest TEXT NOT NULL)")
    def close(self):self.db.close()
    def __enter__(self):return self
    def __exit__(self,*exc):self.close()
    def add_object(self,path):
        if path.is_symlink() or not path.is_file() or not 0<path.stat().st_size<=128*1024*1024:raise ValueError("Unsafe or oversized reference object")
        h=sha(path);dest=self.objects/h
        if dest.exists():
            if dest.is_symlink() or sha(dest)!=h:raise ValueError("Existing object corrupt: "+h)
        else:
            fd,tmp=tempfile.mkstemp(dir=self.objects,prefix=".object-")
            try:
                with os.fdopen(fd,"wb") as out,path.open("rb") as src:
                    for part in iter(lambda:src.read(1024*1024),b""):out.write(part)
                if sha(Path(tmp))!=h:raise ValueError("Source changed during import")
                try:os.link(tmp,dest)
                except FileExistsError:
                    if sha(dest)!=h:raise ValueError("Conflicting object")
            finally:os.unlink(tmp)
        return {"sha256":h,"bytes":dest.stat().st_size}
    def add(self,project,kind,revision,fixture,files,metadata):
        check_identity(project,revision)
        if kind not in ("preset-snapshot","preset-state","audio-render") or not re.fullmatch("[A-Za-z0-9_.-]{1,120}",fixture):raise ValueError("Invalid reference identity")
        manifest={"project":project,"kind":kind,"revision":revision,"fixture":fixture,"files":{k:self.add_object(p) for k,p in sorted(files.items())},"metadata":metadata}
        encoded=canonical(manifest);key=hashlib.sha256(encoded.encode()).hexdigest()
        with self.db:self.db.execute("INSERT OR IGNORE INTO refs VALUES(?,?,?,?,?,?)",(key,project,kind,revision,fixture,encoded))
        return key
    def rows(self,project=None):
        q="SELECT id,manifest FROM refs";args=()
        if project:q+=" WHERE project=?";args=(project,)
        q+=" ORDER BY project,kind,fixture,revision,id"
        return [{"id":i,**json.loads(m)} for i,m in self.db.execute(q,args)]
    def verify(self):
        rows=self.rows();objects=set();failures=[]
        for row in rows:
            manifest={k:v for k,v in row.items() if k!="id"}
            if hashlib.sha256(canonical(manifest).encode()).hexdigest()!=row["id"]:failures.append("Changed manifest "+row["id"])
            for item in row["files"].values():
                h=item["sha256"]
                if not re.fullmatch("[a-f0-9]{64}",h):failures.append("Invalid object identity");continue
                if h in objects:continue
                objects.add(h);p=self.objects/h
                if not p.is_file() or p.is_symlink() or p.stat().st_size!=item["bytes"] or sha(p)!=h:failures.append("Missing or changed object "+h)
        return {"passed":not failures and bool(rows),"references":len(rows),"objects":len(objects),"findings":failures,
                "scope":"Local immutable evidence, not signed provenance or host-state restoration certification"}
    def export(self,key,output):
        row=next((x for x in self.rows() if x["id"]==key),None)
        if not row:raise ValueError("Unknown reference ID")
        for name,item in row["files"].items():
            if Path(name).name!=name or "\\" in name or "/" in name or not name:raise ValueError("Unsafe exported filename")
            src=self.objects/item["sha256"]
            if src.is_symlink() or not src.is_file() or sha(src)!=item["sha256"]:raise ValueError("Reference object changed")
        output.mkdir(parents=True,exist_ok=False)
        for name,item in row["files"].items():
            with (output/name).open("xb") as f:f.write((self.objects/item["sha256"]).read_bytes())
        (output/"reference.json").write_text(json.dumps(row,indent=2),encoding="utf-8")

def import_compat(vault,project,folder):
    report=read(folder/"compatibility.json")
    old,new=report["old"],report["new"];rows=report["fixtures"]
    if not isinstance(rows,list) or not rows or len(rows)>256 or len({r["factory"] for r in rows})!=len(rows):raise ValueError("Invalid historical fixture inventory")
    staged=[]
    for row in rows:
        n=row["factory"]
        if type(n)is not int or not 0<=n<=10000:raise ValueError("Invalid factory index")
        path=folder/f"factory-{n}";a,b=read(path/"old/native-state.json"),read(path/"new/native-state.json")
        comparison=metadata_compare(a,b)
        if comparison["passed"]!=row["passed"] or comparison["max_error"]!=row["max_error"] or comparison["old_parameter_count"]!=row["old_parameter_count"] or comparison["new_parameter_count"]!=row["new_parameter_count"]:raise ValueError("Archived compatibility result disagrees with snapshots")
        for label,data,identity in (("old",a,old),("new",b,new)):
            parameters(data["parameters"]);check_identity(project,identity["source_commit"])
            files={"native-state.json":path/label/"native-state.json","compatibility.json":folder/"compatibility.json"}
            state=path/label/"state.bin"
            if state.is_file():
                if label!="old" or sha(state)!=row["fixture_sha256"]:raise ValueError("Unverified serialized state")
                files["state.bin"]=state
            metadata={"factory":n,"binary_sha256":identity["binary_sha256"],"parameter_count":len(data["parameters"]),"historical_comparison_passed":comparison["passed"],"restorable_bytes":state.is_file(),"original_fixture_sha256":row["fixture_sha256"]}
            staged.append((project,"preset-state" if state.is_file() else "preset-snapshot",identity["source_commit"],f"factory-{n}",files,metadata))
    return [vault.add(*row) for row in staged]

def import_ab(vault,project,folder):
    report=read(folder/"audio-ab.json");prov=report["provenance"];a,b=folder/"old",folder/"new"
    actual=compare_audio(a,b,report["thresholds"]["relative_error_db"],report["thresholds"]["rms_delta_db"])
    if actual["input_sha256"]!=report["input_sha256"] or actual["output_hashes"]!=report["output_hashes"] or actual["passed"]!=report["passed"]:raise ValueError("Archived A/B evidence disagrees with raw audio")
    m=actual["baseline"];factory=prov["factory"]
    if type(factory)is not int or factory<0:raise ValueError("Invalid factory ID")
    fixture=f"factory-{factory}-{m['sample_rate']}Hz-{m['block_size']}-{m['frames']}frames"
    ids=[]
    for label in ("old","new"):
        path=folder/label;identity=prov[label]
        check_identity(project,identity["source_commit"])
        files={name:path/name for name in ("audio.json","input.f32","output.f32")}
        files["audio-ab.json"]=folder/"audio-ab.json"
        wav=folder/("A-baseline.wav" if label=="old" else "B-candidate.wav")
        if wav.is_file():files["listening.wav"]=wav
        ids.append(vault.add(project,"audio-render",identity["source_commit"],fixture,files,{"factory":factory,"binary_sha256":identity["binary_sha256"],"sample_rate":m["sample_rate"],"block_size":m["block_size"],"input_sha256":actual["input_sha256"],"comparison_passed":actual["passed"],"listening_wav":"archived derivative; raw samples are authoritative"}))
    return ids

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--vault",type=Path,required=True);s=p.add_subparsers(dest="mode",required=True)
    for name in ("import-compat","import-ab"):
        a=s.add_parser(name);a.add_argument("--project",required=True);a.add_argument("--folder",type=Path,required=True)
    a=s.add_parser("list");a.add_argument("--project");s.add_parser("verify")
    a=s.add_parser("export");a.add_argument("--id",required=True);a.add_argument("--output",type=Path,required=True)
    a=p.parse_args(argv)
    try:
        with Vault(a.vault) as v:
            if a.mode=="verify":
                result=v.verify();print(json.dumps(result,indent=2));return 0 if result["passed"] else 1
            if a.mode=="list":result=v.rows(a.project)
            elif a.mode=="export":v.export(a.id,a.output);return 0
            else:result=(import_compat if a.mode=="import-compat" else import_ab)(v,a.project,a.folder)
            print(json.dumps(result,indent=2));return 0
    except (OSError,ValueError,KeyError,TypeError,sqlite3.Error) as e:print(str(e),file=sys.stderr);return 1
if __name__=="__main__":raise SystemExit(main())
