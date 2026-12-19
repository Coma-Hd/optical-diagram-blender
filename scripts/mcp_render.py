"""Probe a local Blender MCP add-on or queue a new optical scene through it."""
import argparse, asyncio, datetime, os, pathlib, shutil, sys

def arguments():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("layout", nargs="?", type=pathlib.Path, help="omit to test the MCP connection")
    ap.add_argument("--out", type=pathlib.Path, help="new or empty directory for this run")
    ap.add_argument("--preview", action="store_true", help="render a small preview only")
    ap.add_argument("--port", default=9876, type=int, help="local Blender add-on port (default 9876)")
    ap.add_argument("--server", default=os.getenv("BLENDER_MCP_EXE"),
                    help="path to the mcp-for-blender executable (or BLENDER_MCP_EXE)")
    ap.add_argument("--verbose", action="store_true", help="show MCP server diagnostics")
    args = ap.parse_args()
    if not 1 <= args.port <= 65535:
        ap.error("--port must be between 1 and 65535")
    if not args.layout and (args.preview or args.out):
        ap.error("provide a layout JSON to render")
    return args

async def main(a):
    try:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
    except ModuleNotFoundError as error:
        raise SystemExit(f"{error}. Install optional MCP dependencies with python -m pip install -r requirements-mcp.txt") from error
    sibling = pathlib.Path(sys.executable).with_name("mcp-for-blender"+(".exe" if os.name=="nt" else ""))
    exe = a.server or (str(sibling) if sibling.is_file() else shutil.which("mcp-for-blender"))
    if not exe:
        raise SystemExit("Specify --server with a trusted mcp-for-blender executable")
    # Let the MCP SDK inherit its normal environment. Preserve add-on settings
    # such as BLENDER_MCP_SAFE_MODE without forwarding unrelated credentials.
    settings = {k:v for k,v in os.environ.items()
                if k.startswith(("BLENDER_", "BLENDERMCP_", "XDG_"))}
    server = StdioServerParameters(command=exe, args=[], env={**settings,
        "BLENDER_MCP_DISABLE_TELEMETRY":"true", "BLENDER_HOST":"127.0.0.1","BLENDER_PORT":str(a.port)})
    if a.layout:
        spec = a.layout.resolve(strict=True)
        folder = (a.out or spec.parent/("preview" if a.preview else "render")).resolve()
        if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
            raise SystemExit("Choose an empty --out directory. Existing output will be preserved.")
        script = pathlib.Path(__file__).resolve().with_name("draw.py")
        code = ("import runpy\nrunpy.run_path("+repr(str(script))+", init_globals={'JOB':"+
                repr([str(spec),str(folder),a.preview])+"})")
    else:
        code = ("import bpy, json\nprint('OPTICS_PROBE', json.dumps(dict(version=bpy.app.version_string, "
                "scene=bpy.context.scene.name, file=bpy.data.filepath, objects=len(bpy.context.scene.objects), "
                "render_busy=bpy.app.is_job_running('RENDER'))))")
    async def request(name, data, expected=None):
        r = await session.call_tool(name,data)
        out = "\n".join(t.text for t in r.content if t.type=="text")
        if r.isError or not out.strip() or (expected and expected not in out) or out.lstrip().lower().startswith("error"):
            raise RuntimeError(out or f"{name} returned no result")
        print(out,flush=True)
    with open(os.devnull,"w") as quiet:
        async with stdio_client(server,errlog=sys.stderr if a.verbose else quiet) as (r,w):
            async with ClientSession(r,w,read_timeout_seconds=datetime.timedelta(seconds=120)) as session:
                await session.initialize()
                if not a.layout:
                    await request("get_scene_info",{})
                await request("execute_blender_code", {"code":code}, "OPTICS_QUEUED" if a.layout else "OPTICS_PROBE")
    if a.layout:
        print("Observe status.json in",folder,"until done or error. Do not resubmit a running job.")

if __name__ == "__main__":
    asyncio.run(main(arguments()))

