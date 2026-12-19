"""Run at startup in a new factory Blender with -- /path/to/trusted/addon.py [port]."""
import bpy, sys, importlib.util, pathlib, socket
args = sys.argv[sys.argv.index("--")+1:]
path = pathlib.Path(args[0]).resolve(strict=True)
port = int(args[1]) if len(args)>1 else 9876
if bpy.data.filepath or "--factory-startup" not in sys.argv:
    raise RuntimeError("Use a new factory-startup instance")
with socket.socket() as probe:
    probe.bind(("127.0.0.1",port))
spec = importlib.util.spec_from_file_location("optical_local_mcp", str(path))
addon = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = addon
spec.loader.exec_module(addon)
addon.register()
bpy.context.scene.blendermcp_port = port
bpy.context.scene.blendermcp_auto_start_server = False
if "FINISHED" not in bpy.ops.blendermcp.start_server():
    raise RuntimeError("MCP startup failed")
server = bpy.types.blendermcp_server
assert server.host in ("127.0.0.1","localhost","::1") and server.running
print("OPTICAL_LOCAL_READY",bpy.app.version_string,server.host,port,flush=True)
