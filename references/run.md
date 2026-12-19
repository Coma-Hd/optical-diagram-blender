# 运行与验收

在技能根目录运行命令。示例使用随附的 [分束布局](split.json)，替换为自己的 `layout.json` 即可。每次选择新的输出目录，避免覆盖已有结果。布局内的网格和贴图路径相对于布局文件。

## 独立 Blender 渲染

已有布局和所需的几何数据时，只需 Blender。脚本使用 Blender 内置 Python，无需安装 MCP 或 Gmsh。开发时使用 Blender 4.5.1 LTS。

命令中的 `blender` 表示 Blender 可执行文件。若它不在 PATH 中，换成完整路径。Windows PowerShell 可用 `& "安装目录\blender.exe"`，macOS 可用 `"/Applications/Blender.app/Contents/MacOS/Blender"`。含空格的路径分别加引号。把脚本参数放在 `--` 之后。

先渲染预览。

```text
blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python scripts/draw.py -- references/split.json renders/preview01 --preview
```

打开 `renders/preview01/preview.png`，按下方检查项修正布局。确认预览后提交高清渲染。

```text
blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python scripts/draw.py -- references/split.json renders/final01
```

如要求在本机 Blender 中交互运行，可改用下方 MCP 路径完成同一任务。

## 可选的外部 Python 环境

仅在使用本机 MCP 或转换 STEP 时需要对应的额外依赖。下文的 `python` 表示外部 Python 3.10 或更新版本。可用 `python -m venv .venv` 建立独立环境。未激活时，后续命令中的 `python` 分别替换为 Windows 的 `.venv\Scripts\python.exe` 或 macOS、Linux 的 `.venv/bin/python`。

### 本机 Blender MCP

1. 在外部环境中运行 `python -m pip install -r requirements-mcp.txt`。其中包含 MCP 客户端和 [mcp-for-blender](https://github.com/ahujasid/mcp-for-blender) 服务程序。连接还需要 Blender 端的配套插件。
2. 若已有监听本机的插件，可直接探测。若要启动专用实例，先用下方第一条命令查看配套插件路径。把第二条命令的 `ADDON_PATH` 换成该路径。仅加载已信任的插件。专用实例使用临时注册，不保存为启动项。在单独的终端启动，等到 `OPTICAL_LOCAL_READY` 再从工作终端连接。

```text
python -c "from pathlib import Path; import blender_mcp.bundled as b; print(Path(b.__file__).with_name('addon.py'))"
blender --factory-startup --disable-autoexec --python scripts/start_local.py -- "ADDON_PATH" 9876
```

3. 运行 `python scripts/mcp_render.py` 做只读探测。检查场景列表和 `OPTICS_PROBE` 返回的 Blender 版本、当前文件、对象数及渲染状态。用户仅要求测试连接时，到此结束。
4. 确认目标是可用于本次绘图的空闲实例。构建会新建场景，并在该进程中切换视图和渲染设备。预览完成并检查后再发起第二条命令。

```text
python scripts/mcp_render.py references/split.json --preview --out renders/preview01
python scripts/mcp_render.py references/split.json --out renders/final01
```

`OPTICS_QUEUED` 表示任务已提交。查看输出目录中的 `status.json`，等待 `state` 变为 `done`。渲染时主线程可能繁忙，避免重复提交。若 `state` 为 `error`，查看记录的错误详情。在结束本次专用实例前完成工程导出，保留用户原有的 Blender 会话。

客户端只连接本机回环地址。若端口冲突，启动端指定另一空闲端口，探测和提交均加相同的 `--port`。客户端优先查找同一 Python 环境中的 `mcp-for-blender`，也可用 `--server` 或环境变量 `BLENDER_MCP_EXE` 指定可执行文件。加 `--verbose` 可查看服务日志。若插件限制本地脚本执行，保留安全设置，在任务允许时使用独立 Blender 渲染并说明实际路径。

### STEP 模型转换

已有可用的 `.mesh.json` 时可跳过转换。以下第一条命令按型号从厂商下载公开 STEP，使用外部 Python 标准库，已有 STEP 时省略。第二条命令安装 Gmsh，第三条在本地生成可用于布局的网格。

```text
python scripts/fetch_step.py CM254-050-E03 assets
python -m pip install -r requirements-cad.txt
python scripts/step_mesh.py assets/CM254-050-E03.step assets/CM254-050-E03.mesh.json --item CM254-050-E03
```

按 [布局与器件](layout.md) 核对 CAD 光轴、反射顶点和单位。发布前检查模型、贴图和字体的来源与可分发范围。

## 检查和交付

- 查看 `audit.json` 的 `warnings`。包围盒检查只用于初筛，仍需对照原图检查光路、非连通交叉、元件遮挡、箭头、文字方向、下标、单位和缩小后的可读性。
- 高清目录包含 `labeled.png`、`clean.png`、场景库 `optics.blend`、`audit.json` 和 `status.json`。确认两张图的像素尺寸和可见内容。纯光路图不含文字与贴图插图。
- 用以下命令把单个场景库导出为独立工程并重新打开检查。选用全新的工程文件名，核对 `OPTICS_PUBLISHED` 和 `OPTICS_VERIFIED`。交付 `project.blend` 及所需图像，保留布局、相应网格、源图和来源记录。可在 Blender 中单独隐藏集合 04 的标注和插图。

```text
blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python scripts/publish.py -- renders/final01/optics.blend renders/project.blend
blender --background --factory-startup --disable-autoexec renders/project.blend --python-exit-code 1 --python scripts/verify.py
```

## 折叠光路与光纤检查

导出独立工程后运行下方命令。报告文件须使用新文件名。

```sh
blender --background --factory-startup --disable-autoexec renders/project.blend --python-exit-code 1 --python scripts/geometry_check.py -- renders/geometry.json
```

检查 `warnings`。每段光束用中心线和 16 条束边采样线检查与非端点器件的交叉。透明件命中也会提示，先对照原图确认是否需要把该器件加入路径。光纤检查比较同一根光纤非相邻部分的距离。若有自接触，调整匝间距或深度后重新出图。检查依据为场景中保存的布局与图示几何，只用于绘图排错，无法验证实际装调间隙或光学性能。
