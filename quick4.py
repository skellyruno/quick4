"""Quick4 desktop/CLI entry; also supports frozen Windows self-invocation."""
import sys
def main():
    if len(sys.argv)>1 and sys.argv[1]=="--self-test":
        from tools import desktop, native_capture, project_audit, process_monitor, quality_review, stress_session, repair_gate, leak_audit, repair_run, windows_pointer, host_session, workspace, cached_build, audio_ab, discovery, release_gate, vst3_intake, diagnosis, performance_regression, reference_vault, repair_campaign, archive_audit, windows_vst3_build, repo_contract, external_host
        print("Quick4 modules imported");return 0
    if len(sys.argv)>2 and sys.argv[1]=="--quick4-tool":
        name=sys.argv[2]; args=sys.argv[3:]
        if name=="native_capture":
            from tools.native_capture import main as run
        elif name=="project_audit":
            from tools.project_audit import main as run
        elif name=="stress_session":
            from tools.stress_session import main as run
        elif name=="repair_gate":
            from tools.repair_gate import main as run
        elif name=="leak_audit":
            from tools.leak_audit import main as run
        elif name=="repair_run":
            from tools.repair_run import main as run
        elif name=="windows_pointer":
            from tools.windows_pointer import main as run
        elif name=="host_session":
            from tools.host_session import main as run
        elif name=="workspace":
            from tools.workspace import main as run
        elif name=="skelliere_probe":
            from tools.skelliere_probe import main as run
        elif name=="cached_build":
            from tools.cached_build import main as run
        elif name=="audio_ab":
            from tools.audio_ab import main as run
        elif name=="discovery":
            from tools.discovery import main as run
        elif name=="release_gate":
            from tools.release_gate import main as run
        elif name=="vst3_intake":
            from tools.vst3_intake import main as run
        elif name=="diagnosis":
            from tools.diagnosis import main as run
        elif name=="performance_regression":
            from tools.performance_regression import main as run
        elif name=="reference_vault":
            from tools.reference_vault import main as run
        elif name=="repair_campaign":
            from tools.repair_campaign import main as run
        elif name=="archive_audit":
            from tools.archive_audit import main as run
        elif name=="windows_vst3_build":
            from tools.windows_vst3_build import main as run
        elif name=="repo_contract":
            from tools.repo_contract import main as run
        elif name=="external_host":
            from tools.external_host import main as run
        else:raise SystemExit("Unsupported packaged tool")
        return run(args)
    from tools.desktop import Desktop
    Desktop(sys.argv[1] if len(sys.argv)>1 else None).mainloop()
    return 0
if __name__=="__main__":raise SystemExit(main())
