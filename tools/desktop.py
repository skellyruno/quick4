"""Quick4 local control center. Launch: python -m tools.desktop"""
from __future__ import annotations
import json
from datetime import datetime
import queue
import subprocess
import sys
import threading
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import ImageTk
from tools.quality_review import review, load_image, report_summary
from tools.quick4_projects import PROJECTS
from tools.project_audit import PROFILES, PRESET_PROTOCOLS, RACK_PROTOCOLS, EXTENDED_PROFILES, audit_profile
from tools.workspace import read_profile, doctor, pin_audit, save_profile
from tools.project_audit import sha
from tools.reference_vault import Vault

ROOT=Path(__file__).resolve().parents[1]
BG="#14171b"; PANEL="#20252b"; INK="#e9edf0"; DIM="#9ba7b2"; ACCENT="#b9cdb9"

class Desktop(tk.Tk):
    def __init__(self, initial=None):
        super().__init__()
        self.title("Quick4 | Native quality control")
        self.geometry("1160x800"); self.minsize(960,660); self.configure(bg=BG)
        self.style=ttk.Style(self); self.style.theme_use("clam")
        self.style.configure(".",background=PANEL,foreground=INK,fieldbackground=BG,bordercolor="#373e45",lightcolor="#373e45",darkcolor="#373e45",troughcolor="#30373e",font=("Segoe UI",10))
        self.style.configure("TFrame",background=BG)
        self.style.configure("TLabel",background=BG,foreground=INK)
        self.style.configure("Muted.TLabel",foreground=DIM)
        self.style.configure("Title.TLabel",font=("Segoe UI",22,"bold"),foreground=ACCENT)
        self.style.configure("TButton",padding=(12,5))
        self.style.map("TButton",background=[("active","#394740"),("disabled","#25292e")],foreground=[("disabled",DIM)])
        self.style.map("TCheckbutton",background=[("disabled",BG),("active","#303c36")],foreground=[("disabled",DIM)],indicatorcolor=[("disabled","#30373e"),("selected","#b9cdb9")])
        self.style.map("TCombobox",fieldbackground=[("readonly",PANEL)],foreground=[("readonly",INK)],selectbackground=[("readonly",PANEL)],selectforeground=[("readonly",INK)])
        self.option_add("*TCombobox*Listbox.background",PANEL); self.option_add("*TCombobox*Listbox.foreground",INK)
        self.style.configure("Treeview",background=PANEL,fieldbackground=PANEL,foreground=INK,rowheight=27)
        self.style.map("Treeview",background=[("selected","#415949")])
        self.style.configure("TNotebook",background=BG,borderwidth=0)
        self.style.configure("Vertical.TScrollbar",background="#465049",troughcolor="#20252b",arrowcolor=INK)
        self.style.configure("Horizontal.TScrollbar",background="#465049",troughcolor="#20252b",arrowcolor=INK)
        self.style.configure("TNotebook.Tab",padding=(16,8),background=PANEL,foreground=DIM)
        self.style.map("TNotebook.Tab",background=[("selected","#415949"),("active","#303c36")],foreground=[("selected",INK),("active",INK)])
        self.events=queue.Queue(); self.busy=False; self.report=None; self.photo=None
        self.folder=tk.StringVar(value=str(initial or "")); self.baseline=tk.StringVar()
        self.status=tk.StringVar(value="Ready • local evidence only")
        header=ttk.Frame(self,padding=(22,10)); header.pack(fill="x")
        ttk.Label(header,text="QUICK4",style="Title.TLabel").pack(side="left")
        ttk.Label(header,text="NATIVE QUALITY CONTROL  /  REVIEW REQUIRED",style="Muted.TLabel").pack(side="right")
        ttk.Label(self,textvariable=self.status,style="Muted.TLabel",padding=(20,4)).pack(fill="x",side="bottom")
        self.tabs=ttk.Notebook(self); self.tabs.pack(fill="both",expand=True,padx=20,pady=(0,6))
        self.review_tab=ttk.Frame(self.tabs,padding=14); self.capture_tab=ttk.Frame(self.tabs,padding=14)
        self.metrics_tab=ttk.Frame(self.tabs,padding=14); self.audit_tab=ttk.Frame(self.tabs,padding=14); self.workspace_tab=ttk.Frame(self.tabs,padding=14); self.references_tab=ttk.Frame(self.tabs,padding=14)
        for t,n in [(self.workspace_tab,"01  Workspace"),(self.review_tab,"02  Evidence"),(self.capture_tab,"03  Capture"),(self.audit_tab,"04  Skell audit"),(self.metrics_tab,"05  Results"),(self.references_tab,"06  References")]: self.tabs.add(t,text=n)
        self.make_review(); self.make_capture(); self.make_audit(); self.make_metrics(); self.make_workspace(); self.make_references()
        if initial:self.tabs.select(self.review_tab)
        self.protocol("WM_DELETE_WINDOW",self.close)
        self._poll_id=self.after(100,self.poll)
        self._initial_id=self.after(100,self.refresh) if initial else None
    def path_row(self,parent,label,var,chooser,row):
        ttk.Label(parent,text=label).grid(row=row,column=0,sticky="w",padx=(0,10),pady=2)
        ttk.Entry(parent,textvariable=var).grid(row=row,column=1,sticky="ew",pady=2)
        ttk.Button(parent,text="Browse",command=lambda:self.browse(var,chooser)).grid(row=row,column=2,padx=(8,0),pady=2)
        parent.columnconfigure(1,weight=1)
    def browse(self,var,chooser):
        result=chooser()
        if result: var.set(result)
    def make_references(self):
        f=self.references_tab
        ttk.Label(f,text="Historical reference library",font=("Segoe UI",16,"bold")).pack(anchor="w",pady=(0,6))
        ttk.Label(f,text="Local checksum-verified preset snapshots and native audio renders",style="Muted.TLabel").pack(anchor="w")
        fields=ttk.Frame(f);fields.pack(fill="x",pady=10)
        self.ref_path=tk.StringVar()
        self.path_row(fields,"Reference vault",self.ref_path,filedialog.askdirectory,0)
        bar=ttk.Frame(f);bar.pack(fill="x",pady=(0,8))
        self.ref_summary=tk.StringVar(value="Choose an existing reference vault")
        ttk.Label(bar,textvariable=self.ref_summary).pack(side="left")
        ttk.Button(bar,text="Verify & load",command=self.load_references).pack(side="right")
        self.ref_rows=ttk.Treeview(f,columns=("kind","revision","detail"),show="tree headings",selectmode="browse")
        self.ref_rows.heading("#0",text="Fixture");self.ref_rows.column("#0",width=205,minwidth=140)
        for key,label,width in (("kind","Type",140),("revision","Revision",90),("detail","Evidence",280)):
            self.ref_rows.heading(key,text=label);self.ref_rows.column(key,width=width,minwidth=70,stretch=key=="detail")
        self.ref_detail=tk.StringVar(value="Select an entry to inspect its identity")
        ttk.Label(f,textvariable=self.ref_detail,wraplength=840).pack(side="bottom",fill="x",pady=(8,2))
        scroll=ttk.Scrollbar(f,orient="vertical",command=self.ref_rows.yview);scroll.pack(side="right",fill="y");self.ref_rows.configure(yscrollcommand=scroll.set)
        self.ref_rows.pack(fill="both",expand=True)
        self.ref_rows.bind("<<TreeviewSelect>>",self.reference_selected)
        self.ref_entries={}
    def load_references(self):
        if self.busy:return
        path=Path(self.ref_path.get()).expanduser()
        if not (path/"references.sqlite3").is_file():self.status.set("Choose an existing Quick4 reference database");return
        self.busy=True;self.status.set("Verifying historical reference objects…")
        def job():
            try:
                with Vault(path) as vault:self.events.put(("references",(vault.verify(),vault.rows())))
            except Exception as exc:self.events.put(("error",str(exc)))
        threading.Thread(target=job,daemon=True).start()
    def install_references(self,value):
        result,rows=value;self.ref_rows.delete(*self.ref_rows.get_children());self.ref_entries={r["id"]:r for r in rows}
        for r in rows:
            m=r["metadata"]
            detail=(str(m.get("parameter_count","?"))+" parameter IDs; "+("state bytes" if m.get("restorable_bytes") else "snapshot only")) if r["kind"].startswith("preset") else f"{m.get('sample_rate','?')} Hz / {m.get('block_size','?')} samples"
            self.ref_rows.insert("","end",iid=r["id"],text=r["fixture"],values=(r["kind"],r["revision"][:7],detail))
        self.ref_summary.set(f"{result['references']} references • {result['objects']} objects • "+("verified" if result["passed"] else "integrity finding"))
        self.status.set("Local references verified • no DAW certification" if result["passed"] else "Reference integrity findings: "+str(result["findings"][:2]))
    def reference_selected(self,_=None):
        ids=self.ref_rows.selection()
        if ids:
            r=self.ref_entries[ids[0]];self.ref_detail.set(f"{r['project']}  |  {r['revision']}  |  {len(r['files'])} evidence files")
    def make_workspace(self):
        f=self.workspace_tab
        ttk.Label(f,text="Development workspace",font=("Segoe UI",16,"bold")).pack(anchor="w",pady=(0,6))
        ttk.Label(f,text="Reusable pinned project profiles • native checks • preserved evidence",style="Muted.TLabel").pack(anchor="w")
        fields=ttk.Frame(f); fields.pack(fill="x",pady=(10,6))
        self.workspace_profile=tk.StringVar();self.workspace_output=tk.StringVar()
        self.path_row(fields,"Workspace profile",self.workspace_profile,filedialog.askopenfilename,0)
        self.path_row(fields,"New run folder",self.workspace_output,self.choose_output,1)
        buttons=ttk.Frame(f);buttons.pack(fill="x",pady=(4,8))
        ttk.Button(buttons,text="Load profile",command=self.load_workspace).pack(side="left")
        ttk.Button(buttons,text="Open saved run",command=self.open_workspace_run).pack(side="left",padx=6)
        self.workspace_run_button=ttk.Button(buttons,text="Run suite",command=self.run_workspace);self.workspace_run_button.pack(side="right")
        self.workspace_retry_button=ttk.Button(buttons,text="Run selected",command=lambda:self.run_workspace(True));self.workspace_retry_button.pack(side="right",padx=6)
        self.workspace_rows=ttk.Treeview(f,columns=("kind","status","detail"),show="tree headings",selectmode="extended",height=7)
        self.workspace_rows.heading("#0",text="Test");self.workspace_rows.column("#0",width=200,minwidth=100)
        for key,width in (("kind",100),("status",94),("detail",450)):
            self.workspace_rows.heading(key,text=key.title());self.workspace_rows.column(key,width=width,minwidth=70,stretch=key=="detail")
        self.workspace_rows.pack(fill="both",expand=True)
        self.workspace_rows.tag_configure("failed",foreground="#f1b18e");self.workspace_rows.tag_configure("blocked",foreground="#f1b18e");self.workspace_rows.tag_configure("timeout",foreground="#f1b18e");self.workspace_rows.tag_configure("passed",foreground="#b9d5b7")
        bottom=ttk.Frame(f);bottom.pack(fill="x",pady=(6,4))
        self.workspace_summary=tk.StringVar(value="Load a profile or previous run")
        ttk.Label(bottom,textvariable=self.workspace_summary,style="Muted.TLabel").pack(side="left")
        ttk.Button(bottom,text="Review selected evidence",command=self.workspace_evidence).pack(side="right")
        self.workspace_log=tk.Text(f,height=4,bg="#101215",fg=INK,wrap="word",font=("TkFixedFont",10),padx=8,pady=6,relief="flat",state="disabled")
        self.workspace_log.pack(fill="x")
        self.workspace_root=None;self.workspace_watch=None;self.workspace_watch_mtime=None;self.workspace_loaded_hash=None
    def workspace_show(self,rows):
        selected=self.workspace_rows.selection()
        self.workspace_rows.delete(*self.workspace_rows.get_children());self.workspace_entries={row["id"]:row for row in rows}
        for row in rows:
            self.workspace_rows.insert("","end",iid=row["id"],text=row["id"],values=(row["kind"],row["status"].upper(),row.get("reason",row.get("revision","") or "")),tags=(row["status"],))
        for name in selected:
            if name in self.workspace_entries:self.workspace_rows.selection_add(name)
        self.workspace_summary.set(f"{len(rows)} jobs  •  {sum(r['status']=='passed' for r in rows)} passed  •  {sum(r['status'] in ('failed','blocked','timeout') for r in rows)} findings")
    def load_workspace(self):
        if self.busy:return
        try:
            profile=Path(self.workspace_profile.get()).expanduser().resolve()
            read_profile(profile)
            self.busy=True;self.status.set("Checking pinned binaries and source trees…")
            def job():
                try:self.events.put(("workspace-ready",(doctor(profile),sha(profile))))
                except Exception as exc:self.events.put(("error",str(exc)))
            threading.Thread(target=job,daemon=True).start()
        except (OSError,ValueError,KeyError,TypeError) as exc:messagebox.showerror("Workspace profile",str(exc))
    def open_workspace_run(self):
        if self.busy:return
        path=filedialog.askdirectory(title="Choose existing Quick4 workspace run")
        if path:self.load_workspace_run(Path(path))
    def load_workspace_run(self,path):
        try:
            data=json.loads((path/"workspace-result.json").read_text(encoding="utf-8"))
            self.workspace_show(data["jobs"]);self.workspace_root=path
            self.workspace_profile.set(data["profile"]);self.workspace_loaded_hash=data.get("profile_sha256")
            self.status.set("Workspace evidence loaded • inspect stage results")
        except (OSError,ValueError,KeyError,TypeError) as exc:self.status.set("Cannot load run: "+str(exc))
    def run_workspace(self,selected=False):
        if self.busy:return
        try:
            profile=Path(self.workspace_profile.get()).expanduser().resolve()
            data=read_profile(profile);out=self.workspace_output.get().strip()
            if self.workspace_loaded_hash and sha(profile)!=self.workspace_loaded_hash:raise ValueError("Profile changed since this run; load it explicitly before retrying")
            if not out or Path(out).expanduser().exists():raise ValueError("Select a new workspace run folder")
            ids=list(self.workspace_rows.selection()) if selected else []
            if selected and not ids:raise ValueError("Select one or more workspace jobs")
            if any(i not in {j["id"] for j in data["jobs"]} for i in ids):raise ValueError("Reload the matching profile before retrying")
            output=str(Path(out).expanduser().resolve())
            cmd=([sys.executable,"--quick4-tool","workspace"] if getattr(sys,"frozen",False) else [sys.executable,"-m","tools.workspace"])+["run","--profile",str(profile),"--output",output]
            for i in ids:cmd+=["--only",i]
            self.workspace_watch=Path(output)/"workspace-result.json";self.workspace_watch_mtime=None
            self.begin_job(cmd,output,self.workspace_log,"Running workspace suite…",event="workspace")
        except (OSError,ValueError,KeyError,TypeError) as exc:messagebox.showerror("Workspace setup",str(exc))
    def workspace_evidence(self):
        selected=self.workspace_rows.selection()
        if not selected or self.workspace_root is None:return
        name=selected[0]
        if not name or Path(name).name!=name:return
        evidence=self.workspace_entries.get(name,{}).get("evidence",name)
        folder=(self.workspace_root/evidence).resolve()
        if not folder.is_relative_to(self.workspace_root.resolve()):return
        if folder.is_dir() and (any(folder.glob("*.png")) or any((folder/n).is_file() for n in ("stress-review.json","leak-review.json","compatibility.json","regression.json","build-review.json","audio-ab.json","performance-regression.json","campaign.json","host-review.json","reaper-review.json"))):
            self.folder.set(str(folder));self.baseline.set("");self.tabs.select(self.review_tab);self.refresh()
        else:
            log=self.workspace_root/(name+".log")
            if log.is_file():
                with log.open(encoding="utf-8",errors="replace") as stream:self.write(self.workspace_log,stream.read(65536),True)
            else:self.status.set("No native evidence; inspect the blocked job reason")
    def make_review(self):
        f=self.review_tab; paths=ttk.Frame(f); paths.pack(fill="x")
        self.path_row(paths,"Capture folder",self.folder,filedialog.askdirectory,0)
        self.path_row(paths,"Baseline (optional)",self.baseline,filedialog.askdirectory,1)
        bar=ttk.Frame(f); bar.pack(fill="x",pady=(8,12))
        self.summary=tk.StringVar(value="Select a native capture folder to inspect")
        ttk.Label(bar,textvariable=self.summary).pack(side="left")
        ttk.Button(bar,text="Export report",command=self.export).pack(side="right",padx=(8,0))
        ttk.Button(bar,text="Analyze",command=self.refresh).pack(side="right")
        body=ttk.Panedwindow(f,orient="horizontal"); body.pack(fill="both",expand=True)
        left=ttk.Frame(body,padding=(0,0,6,0)); right=ttk.Frame(body); body.add(left,weight=0); body.add(right,weight=1)
        self.scenes=ttk.Treeview(left,columns=("status",),show="tree headings",selectmode="browse")
        self.scenes.heading("#0",text="Scene"); self.scenes.heading("status",text="Check")
        self.scenes.column("#0",width=170,minwidth=100); self.scenes.column("status",width=82,minwidth=70,stretch=False)
        scroll=ttk.Scrollbar(left,orient="vertical",command=self.scenes.yview); scroll.pack(side="right",fill="y"); self.scenes.configure(yscrollcommand=scroll.set)
        self.scenes.pack(fill="both",expand=True); self.scenes.bind("<<TreeviewSelect>>",self.show_selected)
        previewbar=ttk.Frame(right); previewbar.pack(fill="x",pady=(0,6))
        self.image_label=ttk.Label(previewbar,text="No scene selected",style="Muted.TLabel"); self.image_label.pack(side="left")
        ttk.Button(previewbar,text="Full size",command=self.full_size).pack(side="right")
        self.canvas=tk.Canvas(right,bg="#101215",highlightthickness=0); self.canvas.pack(fill="both",expand=True)
        self.canvas.bind("<Configure>",lambda _:self.redraw())
        self.current_path=None
        self.frame_var=tk.DoubleVar(value=0)
        nav=ttk.Frame(right); nav.pack(fill="x",pady=(6,0))
        self.frame_label=ttk.Label(nav,text="Animation: select a sequence"); self.frame_label.pack(side="left",padx=(0,10))
        self.scrub=ttk.Scale(nav,from_=0,to=1,variable=self.frame_var,command=self.scrub_frame); self.scrub.pack(side="left",fill="x",expand=True)
        self.scrub.state(["disabled"]); self.sequence=None
    def make_capture(self):
        f=self.capture_tab
        ttk.Label(f,text="Build a real local editor",font=("Segoe UI",16,"bold")).pack(anchor="w",pady=(0,8))
        ttk.Label(f,text="Use a clean, trusted local source checkout and the matching offline JUCE tree.",style="Muted.TLabel").pack(anchor="w")
        fields=ttk.Frame(f); fields.pack(fill="x",pady=(8,4))
        self.inputs={name:tk.StringVar() for name in ("project","juce","build","output","core","version","target","option","scenes","defines")}
        self.mode=tk.StringVar(value="External • RackStrip"); ttk.Label(fields,text="Renderer profile").grid(row=0,column=0,sticky="w")
        modes=["External • RackStrip","External • manifest"]+sorted(PROJECTS)
        mode=ttk.Combobox(fields,textvariable=self.mode,values=modes,state="readonly"); mode.grid(row=0,column=1,sticky="ew"); mode.bind("<<ComboboxSelected>>",lambda _:self.profile_defaults())
        for i,(key,label) in enumerate([("project","Source checkout"),("juce","JUCE source"),("build","Build cache"),("output","New evidence folder"),("core","SkellCore (if needed)")],1):
            self.path_row(fields,label,self.inputs[key],self.choose_output if key=="output" else filedialog.askdirectory,i)
        advanced=ttk.Frame(f); advanced.pack(fill="x",pady=(0,6))
        advanced.columnconfigure(1,weight=1); advanced.columnconfigure(3,weight=1)
        for i,(key,label) in enumerate([("version","JUCE version"),("target","CMake target"),("option","Enable option"),("scenes","Scenes (comma-separated)"),("defines","Defines (separate with ;)")]):
            row,col=divmod(i,2); col*=2
            ttk.Label(advanced,text=label).grid(row=row,column=col,sticky="w",padx=(0,8),pady=2)
            ttk.Entry(advanced,textvariable=self.inputs[key]).grid(row=row,column=col+1,columnspan=3 if i==4 else 1,sticky="ew",padx=(0,8),pady=2)
        self.profile_defaults()
        self.run_button=ttk.Button(f,text="Build & capture",command=self.run_capture); self.run_button.pack(side="bottom",anchor="e",pady=(4,0))
        self.log=tk.Text(f,height=3,bg="#101215",fg=INK,insertbackground=INK,wrap="word",font=("TkFixedFont",10),relief="flat",highlightthickness=1,highlightbackground="#373e45",padx=7,pady=5,state="disabled")
        self.log.pack(fill="both",expand=True,pady=(4,0))
    def make_audit(self):
        f=self.audit_tab
        ttk.Label(f,text="Skell ecosystem audit",font=("Segoe UI",16,"bold")).pack(anchor="w",pady=(0,8))
        ttk.Label(f,text="Replay an exact native renderer in a temporary profile. Inspect all evidence after capture.",style="Muted.TLabel").pack(anchor="w")
        fields=ttk.Frame(f); fields.pack(fill="x",pady=(12,8))
        self.audit_vars={k:tk.StringVar() for k in ("renderer","commit_file","renderer_sha256","output","baseline")}
        self.audit_plugin=tk.StringVar(value="skelliere-rack"); self.audit_origin=tk.StringVar(value="local-build")
        self.audit_save=tk.BooleanVar(value=True); self.audit_extended=tk.BooleanVar(value=False); self.audit_protocol=tk.StringVar(value="current")
        ttk.Label(fields,text="Plugin").grid(row=0,column=0,sticky="w")
        plugin_selector=ttk.Combobox(fields,textvariable=self.audit_plugin,values=sorted(PROFILES),state="readonly")
        plugin_selector.grid(row=0,column=1,sticky="ew",pady=2)
        ttk.Label(fields,text="Binary origin").grid(row=1,column=0,sticky="w")
        ttk.Combobox(fields,textvariable=self.audit_origin,values=["local-build","artifact-replay"],state="readonly").grid(row=1,column=1,sticky="ew",pady=2)
        for i,(key,label,chooser) in enumerate([("renderer","Native renderer",filedialog.askopenfilename),("commit_file","Commit marker",filedialog.askopenfilename),("output","New evidence folder",self.choose_output),("baseline","Baseline (optional)",filedialog.askdirectory)],2):
            self.path_row(fields,label,self.audit_vars[key],chooser,i)
        ttk.Label(fields,text="Expected renderer SHA-256").grid(row=6,column=0,sticky="w",padx=(0,10))
        ttk.Entry(fields,textvariable=self.audit_vars["renderer_sha256"]).grid(row=6,column=1,columnspan=2,sticky="ew",pady=3)
        ttk.Label(fields,text="Renderer protocol").grid(row=7,column=0,sticky="w")
        self.audit_protocol_box=ttk.Combobox(fields,textvariable=self.audit_protocol,values=RACK_PROTOCOLS,state="readonly")
        self.audit_protocol_box.grid(row=7,column=1,sticky="ew",pady=2)
        options=ttk.Frame(f); options.pack(fill="x",pady=4)
        self.audit_save_box=ttk.Checkbutton(options,text="Skelliere preset-save regression",variable=self.audit_save);self.audit_save_box.pack(side="left")
        self.audit_extended_box=ttk.Checkbutton(options,text="Extended Preset / DeEsser audit",variable=self.audit_extended);self.audit_extended_box.pack(side="left",padx=(14,0))
        plugin_selector.bind("<<ComboboxSelected>>",lambda _ :self.sync_audit_options(True))
        self.audit_protocol_box.bind("<<ComboboxSelected>>",lambda _ :self.sync_audit_options(False))
        self.sync_audit_options(False)
        footer=ttk.Frame(f);footer.pack(fill="x",side="bottom")
        ttk.Button(footer,text="Save workspace profile",command=self.save_audit_profile).pack(side="left")
        self.audit_button=ttk.Button(footer,text="Run monitored audit",command=self.run_audit); self.audit_button.pack(side="right")
        self.audit_log=tk.Text(f,height=5,bg="#101215",fg=INK,wrap="word",font=("TkFixedFont",10),padx=8,pady=6,relief="flat",state="disabled")
        self.audit_log.pack(fill="both",expand=True,pady=(8,0))
    def sync_audit_options(self,reset=False):
        plugin=self.audit_plugin.get()
        protocols=PRESET_PROTOCOLS if plugin=="skell-preset-vst" else RACK_PROTOCOLS if plugin=="skelliere-rack" else ("current",)
        self.audit_protocol_box.configure(values=protocols)
        if reset or self.audit_protocol.get() not in protocols:self.audit_protocol.set("current")
        legacy=self.audit_protocol.get()!="current"
        can_save=plugin=="skelliere-rack" and not legacy
        can_extend=plugin in EXTENDED_PROFILES and not legacy
        for box,var,enabled in ((self.audit_save_box,self.audit_save,can_save),(self.audit_extended_box,self.audit_extended,can_extend)):
            box.state(["!disabled"] if enabled else ["disabled"])
            if not enabled:var.set(False)
    def audit_parameters(self):
        plugin=self.audit_plugin.get();protocol=self.audit_protocol.get()
        preset=protocol if plugin=="skell-preset-vst" else "current"
        rack=protocol if plugin=="skelliere-rack" else "current"
        extended=self.audit_extended.get()
        profile=audit_profile(plugin,extended,preset,rack)
        return extended,preset,rack,self.audit_save.get() and profile["save_check"]
    def save_audit_profile(self):
        if self.busy:return
        try:
            v={k:x.get().strip() for k,x in self.audit_vars.items()};m=self.audit_plugin.get()
            if not v["renderer"] or not v["commit_file"]:raise ValueError("Choose the native renderer and its revision marker first")
            base=None
            current=Path(self.workspace_profile.get()).expanduser()
            if self.workspace_profile.get() and current.is_file():
                if messagebox.askyesno("Workspace profile","Add this audit to a new copy of the loaded profile?"):base=current
            name=m+"-ui"
            if base:
                ids={j["id"] for j in read_profile(base)["jobs"]}
                n=2
                while name in ids:name=f"{m}-ui-{n}";n+=1
            target=filedialog.asksaveasfilename(title="Save new pinned workspace profile",defaultextension=".json",filetypes=[("Quick4 profile","*.json")],initialdir=str(base.parent) if base else None)
            if not target:return
            extended,preset,rack,save=self.audit_parameters()
            job=pin_audit(m,Path(v["renderer"]),Path(v["commit_file"]),self.audit_origin.get(),
                extended=extended,save_test=save,
                baseline=Path(v["baseline"]) if v["baseline"] else None,expected=v["renderer_sha256"] or None,job_id=name,preset_protocol=preset,rack_protocol=rack)
            path=save_profile(job,Path(target),base)
            self.audit_vars["renderer_sha256"].set(job["binary"]["sha256"])
            self.workspace_profile.set(str(path));self.tabs.select(self.workspace_tab);self.load_workspace()
        except (OSError,ValueError,KeyError,TypeError) as exc:messagebox.showerror("Save workspace profile",str(exc))
    def audit_command(self):
        v={k:x.get().strip() for k,x in self.audit_vars.items()}
        if not all(v[k] for k in ("renderer","commit_file","renderer_sha256","output")): raise ValueError("Provide the native binary, commit marker, expected SHA-256 and a new output folder")
        if Path(v["output"]).expanduser().exists(): raise ValueError("Choose a new output folder")
        m=self.audit_plugin.get()
        cmd=[sys.executable,"--quick4-tool","project_audit"] if getattr(sys,"frozen",False) else [sys.executable,"-m","tools.project_audit"]
        cmd+=["--plugin",m,"--origin",self.audit_origin.get()]
        for k in ("renderer","commit_file","output","baseline"):
            if v[k]: cmd+=["--"+k.replace("_","-"),str(Path(v[k]).expanduser().resolve())]
        cmd+=["--renderer-sha256",v["renderer_sha256"],"--timeout","600"]
        extended,preset,rack,save=self.audit_parameters()
        if save:cmd.append("--save-test")
        if preset!="current":cmd+=["--preset-protocol",preset]
        if rack!="current":cmd+=["--rack-protocol",rack]
        if extended:cmd.append("--extended")
        return cmd,v["output"]
    def run_audit(self):
        if self.busy: return
        try: cmd,output=self.audit_command()
        except ValueError as exc: messagebox.showerror("Audit setup",str(exc)); return
        self.begin_job(cmd,output,self.audit_log,"Running isolated native audit…")
    def choose_output(self):
        parent=filedialog.askdirectory(title="Choose the parent folder for a new capture run")
        return str(Path(parent)/datetime.now().strftime("quick4-%Y%m%d-%H%M%S-%f")) if parent else ""
    def profile_defaults(self):
        m=self.mode.get(); item=PROJECTS.get(m)
        self.inputs["target"].set(item["target"] if item else "Snapshot" if m.endswith("RackStrip") else "")
        self.inputs["option"].set(item["option"] if item else "RACK_TOOLS" if m.endswith("RackStrip") else "")
        self.inputs["version"].set("8.0.15" if m.endswith("RackStrip") else "")
    def make_metrics(self):
        ttk.Label(self.metrics_tab,text="Native checks & review findings",font=("Segoe UI",16,"bold")).pack(anchor="w",pady=(0,10))
        self.metrics=tk.Text(self.metrics_tab,bg=PANEL,fg=INK,wrap="word",font=("Segoe UI",11),padx=14,pady=12,spacing3=3,relief="flat",highlightthickness=0,state="disabled")
        scroll=ttk.Scrollbar(self.metrics_tab,orient="vertical",command=self.metrics.yview); scroll.pack(side="right",fill="y"); self.metrics.configure(yscrollcommand=scroll.set)
        self.metrics.pack(fill="both",expand=True)
    def write(self,widget,text,clear=False):
        widget.configure(state="normal")
        if clear: widget.delete("1.0","end")
        widget.insert("end",text); widget.see("end" if not clear else "1.0"); widget.configure(state="disabled")
    def refresh(self):
        if self.busy: return
        folder=self.folder.get().strip()
        if not folder: return
        self.busy=True; self.status.set("Analyzing native evidence…")
        baseline=self.baseline.get().strip() or None
        def job():
            try: self.events.put(("review",review(Path(folder),Path(baseline) if baseline else None)))
            except Exception as exc: self.events.put(("error",str(exc)))
        threading.Thread(target=job,daemon=True).start()
    def install_report(self,r):
        self.report=r; self.scenes.delete(*self.scenes.get_children())
        self.sequence=None; self.current_path=None; self.photo=None; self.canvas.delete("all")
        self.scrub.state(["disabled"]); self.frame_label.configure(text="Animation: select a sequence"); self.image_label.configure(text="No native scene in this report")
        for i,s in enumerate(r["scenes"]):
            c=s.get("comparison")
            state="Flat" if s["flat"] else "Changed" if c and (not c["same_size"] or c.get("changed_fraction",0)>.01) else "Review"
            self.scenes.insert("","end",iid=f"s{i}",text=s["file"],values=(state,))
        for i,s in enumerate(r["sequences"]):
            self.scenes.insert("","end",iid=f"a{i}",text=s["name"],values=(f"{s['frames']} frames",))
        self.summary.set(f"{len(r['scenes'])} scenes  •  {len(r['warnings'])} findings  •  Review required")
        self.write(self.metrics,report_summary(r),True)
        if r["scenes"]:
            self.scenes.selection_set("s0"); self.show_selected()
        if not r["scenes"] and not r["sequences"]:self.tabs.select(self.metrics_tab)
        self.status.set("Evidence loaded • not a release approval")
    def show_selected(self,_=None):
        selected=self.scenes.selection()
        if not selected or not self.report: return
        key=selected[0]; idx=int(key[1:]); root=Path(self.report["folder"])
        if key.startswith("s"):
            self.sequence=None; self.scrub.state(["disabled"]); self.frame_label.configure(text="Animation: select a sequence")
            row=self.report["scenes"][idx]; self.current_path=root/row["file"]
            c=row.get("comparison"); comparison="" if not c else f"  •  {c['changed_fraction']:.2%} changed" if c["same_size"] else "  •  dimensions changed"
            self.image_label.configure(text=f"{row['file']}  |  {row['size'][0]} × {row['size'][1]}"+comparison)
        else:
            s=self.report["sequences"][idx]; names=[s["transitions"][0]["from"]]+[x["to"] for x in s["transitions"]]
            self.sequence=[root/s["name"]/n for n in names]
            self.scrub.configure(to=len(names)-1); self.scrub.state(["!disabled"]); self.frame_var.set(0)
            self.scrub_frame(0)
        self.redraw()
    def scrub_frame(self,value):
        if self.sequence:
            i=max(0,min(len(self.sequence)-1,round(float(value))))
            self.current_path=self.sequence[i]; self.frame_label.configure(text=f"Frame {i+1}/{len(self.sequence)}")
            self.image_label.configure(text=self.current_path.name); self.redraw()
    def redraw(self):
        if not self.current_path: return
        try:
            image=load_image(self.current_path); w=max(1,self.canvas.winfo_width()-12); h=max(1,self.canvas.winfo_height()-12)
            image.thumbnail((w,h))
            self.photo=ImageTk.PhotoImage(image); self.canvas.delete("all")
            self.canvas.create_image(self.canvas.winfo_width()/2,self.canvas.winfo_height()/2,image=self.photo)
        except Exception as exc: self.status.set(f"Preview failed: {exc}")
    def full_size(self):
        if not self.current_path: return
        try: image=load_image(self.current_path)
        except (OSError,ValueError) as exc: self.status.set(str(exc)); return
        window=tk.Toplevel(self); window.title(self.current_path.name+" • 100%")
        window.geometry(f"{min(image.width+24,1000)}x{min(image.height+24,800)}")
        canvas=tk.Canvas(window,bg="#101215",highlightthickness=0,scrollregion=(0,0,image.width,image.height))
        x=ttk.Scrollbar(window,orient="horizontal",command=canvas.xview); x.pack(side="bottom",fill="x")
        y=ttk.Scrollbar(window,orient="vertical",command=canvas.yview); y.pack(side="right",fill="y")
        canvas.configure(xscrollcommand=x.set,yscrollcommand=y.set); canvas.pack(fill="both",expand=True)
        canvas.photo=ImageTk.PhotoImage(image); canvas.create_image(0,0,anchor="nw",image=canvas.photo)
    def export(self):
        if not self.report: return
        name=filedialog.asksaveasfilename(defaultextension=".json",filetypes=[("JSON report","*.json")])
        if not name: return
        try:
            with open(name,"x",encoding="utf-8") as f: json.dump(self.report,f,indent=2)
            self.status.set("Report exported")
        except OSError as exc: messagebox.showerror("Export failed",str(exc))
    def capture_command(self):
        v={k:x.get().strip() for k,x in self.inputs.items()}
        if not all(v[k] for k in ("project","juce","build","output")): raise ValueError("Set source, JUCE, build and output directories")
        if Path(v["output"]).expanduser().exists(): raise ValueError("Choose a new evidence directory")
        v={k:str(Path(x).expanduser().resolve()) if k in ("project","juce","build","output","core") and x else x for k,x in v.items()}
        m=self.mode.get()
        if getattr(sys,"frozen",False) and m in PROJECTS:
            raise ValueError("Packaged build: use an explicit native renderer profile; registered legacy router needs source Python")
        if m in PROJECTS:
            if not sys.platform.startswith("linux"): raise ValueError("Legacy registered project router requires Linux/Xvfb; use an external native renderer profile on Windows")
            cmd=[sys.executable,str(ROOT/"tools/quick4_projects.py"),"--plugin",m]
            if v["core"]: cmd+=["--skellcore",v["core"]]
        else:
            cmd=([sys.executable,"--quick4-tool","native_capture"] if getattr(sys,"frozen",False) else [sys.executable,str(ROOT/"tools/native_capture.py")])+["--protocol","rackstrip" if m.endswith("RackStrip") else "manifest","--target",v["target"],"--enable",v["option"]]
            if v["version"]: cmd+=["--juce-version",v["version"]]
            for scene in v["scenes"].split(","):
                if scene.strip(): cmd+=["--scene",scene.strip()]
        for k in ("project","juce","build","output"): cmd+=["--"+k,v[k]]
        for item in v["defines"].split(";"):
            if item.strip(): cmd+=["--define",item.strip()]
        return cmd,v["output"]
    def run_capture(self):
        if self.busy: return
        try: cmd,output=self.capture_command()
        except ValueError as exc: messagebox.showerror("Capture setup",str(exc)); return
        self.begin_job(cmd,output,self.log,"Running local build and native capture…")
    def begin_job(self,cmd,output,log,status,event="capture"):
        self.busy=True; self.run_button.state(["disabled"]); self.audit_button.state(["disabled"]); self.workspace_run_button.state(["disabled"]); self.workspace_retry_button.state(["disabled"]); self.status.set(status)
        self.active_log=log; self.write(log,status+"\n",True)
        def job():
            try:
                with subprocess.Popen(cmd,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors="replace") as p:
                    for line in p.stdout: self.events.put(("log",line))
                    result=p.wait()
                self.events.put((event,(result,output)))
            except OSError as exc: self.events.put(("error",str(exc)))
        threading.Thread(target=job,daemon=True).start()
    def poll(self):
        for _ in range(200):
            try: kind,value=self.events.get_nowait()
            except queue.Empty: break
            if kind=="log": self.write(self.active_log,value)
            elif kind=="references":
                self.busy=False;self.install_references(value)
            elif kind=="review":
                self.busy=False; self.install_report(value)
            elif kind=="error":
                self.busy=False; self.run_button.state(["!disabled"]); self.audit_button.state(["!disabled"]); self.workspace_run_button.state(["!disabled"]); self.workspace_retry_button.state(["!disabled"]); self.status.set("Failed: "+value)
            elif kind=="workspace-ready":
                self.busy=False;self.workspace_root=None;self.workspace_show(value[0]);self.workspace_loaded_hash=value[1];self.status.set("Profile checked • choose a fresh output folder")
            elif kind=="workspace":
                self.busy=False; self.run_button.state(["!disabled"]); self.audit_button.state(["!disabled"]); self.workspace_run_button.state(["!disabled"]); self.workspace_retry_button.state(["!disabled"])
                self.workspace_watch=None;code,folder=value;self.load_workspace_run(Path(folder));self.tabs.select(self.workspace_tab)
                if code:self.status.set("Workspace completed with findings • review failed stages")
            elif kind=="capture":
                self.busy=False; self.run_button.state(["!disabled"]); self.audit_button.state(["!disabled"]); self.workspace_run_button.state(["!disabled"]); self.workspace_retry_button.state(["!disabled"])
                code,folder=value
                if code==0: self.folder.set(folder); self.tabs.select(self.review_tab); self.refresh()
                else: self.status.set(f"Capture failed • exit {code}; see build log")
        if self.workspace_watch and self.workspace_watch.is_file():
            try:
                stamp=self.workspace_watch.stat().st_mtime_ns
                if stamp!=self.workspace_watch_mtime:
                    state=json.loads(self.workspace_watch.read_text(encoding="utf-8"));self.workspace_show(state["jobs"]);self.workspace_watch_mtime=stamp
            except (OSError,ValueError,KeyError):pass
        self._poll_id=self.after(100,self.poll)
    def destroy(self):
        for token in (getattr(self,"_poll_id",None),getattr(self,"_initial_id",None)):
            if token:
                try:self.after_cancel(token)
                except tk.TclError:pass
        super().destroy()
    def close(self):
        if self.busy: messagebox.showinfo("Quick4","A local job is running. Close after it completes."); return
        self.destroy()

if __name__=="__main__":
    Desktop(sys.argv[1] if len(sys.argv)>1 else None).mainloop()
