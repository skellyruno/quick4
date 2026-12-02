"""Read-only Windows VST3 package intake. No extraction, installation or code execution."""
import argparse, hashlib, json, re, stat, struct, sys, zipfile
from pathlib import Path, PurePosixPath
from tools.project_audit import sha

def safe_entries(z):
    items=z.infolist();seen=set()
    if len(items)>4096 or sum(i.file_size for i in items)>1024**3:raise ValueError("Package exceeds inspection limits")
    for i in items:
        name=i.filename.rstrip("/");p=PurePosixPath(name)
        if not name or p.is_absolute() or p.as_posix()!=name or "\\" in name or ":" in name or ".." in p.parts or name.casefold() in seen or stat.S_ISLNK(i.external_attr>>16):
            raise ValueError("Unsafe or duplicate archive entry")
        seen.add(name.casefold())
    return [i.filename for i in items if not i.is_dir()]

def pe_x64(data):
    if len(data)<256 or data[:2]!=b"MZ":raise ValueError("Missing DOS header")
    at=struct.unpack_from("<I",data,60)[0]
    if at+26>len(data) or data[at:at+4]!=b"PE\0\0":raise ValueError("Invalid PE header")
    machine,sections=struct.unpack_from("<HH",data,at+4)
    optional_size,flags=struct.unpack_from("<HH",data,at+20)
    if machine!=0x8664 or not sections or optional_size<2 or not flags&0x2000 or struct.unpack_from("<H",data,at+24)[0]!=0x20b:raise ValueError("Not an x86-64 PE32+ DLL")
    return {"machine":"x86_64","format":"PE32+ DLL","sections":sections}

def inspect(path,revision,expected_archive_sha=None):
    if not re.fullmatch("[a-f0-9]{40}",revision):raise ValueError("Exact expected source revision required")
    if path.stat().st_size>1024**3:raise ValueError("Archive too large")
    archive_hash=sha(path)
    if expected_archive_sha and archive_hash!=expected_archive_sha.lower():raise ValueError("Archive checksum mismatch")
    with zipfile.ZipFile(path) as z:
        names=safe_entries(z)
        bins=[n for n in names if re.fullmatch(r"[^/]+\.vst3/Contents/x86_64-win/[^/]+\.vst3",n)]
        infos=[n for n in names if re.fullmatch(r"[^/]+-BUILD-INFO\.txt",n)]
        if len(bins)!=1 or len(infos)!=1:raise ValueError("Expected one VST3 module and one embedded BUILD-INFO file")
        module=bins[0];bundle=module.split("/")[0]
        if z.getinfo(infos[0]).file_size>65536:raise ValueError("Build metadata too large")
        info=z.read(infos[0]).decode("utf-8-sig")
        fields={}
        for line in info.splitlines():
            if ": " not in line:continue
            key,value=line.split(": ",1)
            if key in fields:raise ValueError("Duplicate build metadata key: "+key)
            fields[key]=value
        source_markers=[fields[k] for k in ("PR Source Commit","Source Commit") if k in fields]
        if not source_markers and "Commit" in fields:source_markers=[fields["Commit"]]
        if not source_markers or any(v!=revision for v in source_markers):raise ValueError("Embedded source commit mismatch")
        checkout_markers=[fields[k] for k in ("CI Checkout Commit","Commit") if k in fields]
        if any(not re.fullmatch("[a-f0-9]{40}",v) for v in checkout_markers) or len(set(checkout_markers))>1:raise ValueError("Invalid or conflicting checkout commit markers")
        checkout=checkout_markers[0] if checkout_markers else None
        if fields.get("Bundle")!=bundle:raise ValueError("Embedded bundle identity mismatch")
        if z.getinfo(module).file_size>256*1024**2:raise ValueError("Module too large")
        data=z.read(module);digest=hashlib.sha256(data).hexdigest()
        if fields.get("Binary SHA256","").lower()!=digest:raise ValueError("Embedded module SHA-256 mismatch")
        pe=pe_x64(data)
        metadata=bundle+"/Contents/Resources/moduleinfo.json"
        if metadata not in names or z.getinfo(metadata).file_size>1024*1024:raise ValueError("Missing or oversized moduleinfo")
        mi=json.loads(z.read(metadata));classes=mi.get("Classes",[])
        cids=[c.get("CID") for c in classes]
        if not classes or any(not isinstance(c,str) or not re.fullmatch("[a-fA-F0-9]{32}",c) for c in cids) or len({c.upper() for c in cids})!=len(cids):raise ValueError("Invalid or duplicate VST3 class identities")
        if not any(c.get("Category")=="Audio Module Class" for c in classes):raise ValueError("Audio module class absent")
        if fields.get("Product")!=mi.get("Name") or fields.get("Version")!=mi.get("Version"):raise ValueError("Build and module metadata disagree")
    if sha(path)!=archive_hash:raise ValueError("Archive changed during inspection")
    return {"passed":True,"source_commit":revision,"checkout_commit":checkout,"archive_sha256":archive_hash,"binary_sha256":digest,"module":module,"pe":pe,"product":mi["Name"],"version":mi["Version"],"classes":classes,"workflow_run":fields.get("Workflow Run"),"build_info":info,
        "host_validation":"not performed","release_approval":False,"scope":"Archive structure, PE header and embedded provenance consistency only. Caller must verify CI provenance; module was not loaded, signed or installed."}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--archive",type=Path,required=True);p.add_argument("--commit",required=True);p.add_argument("--archive-sha256");p.add_argument("--output",type=Path,required=True);a=p.parse_args(argv)
    try:
        result=inspect(a.archive,a.commit,a.archive_sha256)
        with a.output.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
        print(json.dumps(result,indent=2));return 0
    except (OSError,ValueError,KeyError,TypeError,zipfile.BadZipFile) as e:print(str(e),file=sys.stderr);return 1
if __name__=="__main__":raise SystemExit(main())
