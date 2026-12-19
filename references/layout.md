# 布局和器件

所有坐标、半径和长度为毫米。图纸向右为 +X，向上为 +Y，+Z 表示离开图纸。二维坐标自动补 z=0。像素定位先翻转图像的纵坐标。透明件采用光学中心，镜子采用反射面中心，光源采用出射口。所有文件引用都相对于布局文件，字体可给本机绝对路径。下面是可直接渲染的折转光路，坐标仅作示例。

```json
{
  "name":"Folded beam",
  "resolution":[3000,1800],
  "camera":{"yaw":0,"elevation":53,"fill_x":0.82,"fill_y":0.65},
  "nodes":{
    "S":{"at":[0,0],"kind":"source"},
    "L":{"at":[60,0],"kind":"lens","axis":[-1,0,0],"thickness":6},
    "M":{"at":[135,0],"kind":"mirror","reflect":["L","D"]},
    "D":{"at":[135,90],"kind":"screen","size":[4,38,38],"axis":[0,-1],"material":"plate"}
  },
  "straight":[["S","L","M"]],
  "paths":[{"name":"Signal","via":["S","L","M","D"],"r":[5,5,2.8,0.8],"tone":"orange","core":0}],
  "labels":[
    {"node":"S","text":"Laser","offset":[-0.09,0.12]},
    {"node":"L","text":"L","offset":[0,0.09]},
    {"node":"M","text":"M","offset":[0,-0.09]},
    {"node":"D","text":"Screen","offset":[0,0.11]}
  ],
  "assumptions":["Illustrative spacing"]
}
```

## 字段

- `nodes` 以唯一 ID 索引，`at` 必填。只写 `at` 是虚拟点，可用于路径起止、束腰或弯折采样。物件的局部 +Z 沿 `axis`，默认指向世界 +X。局部 +Y 朝 `up`，默认向上。也可用 `along:[起点ID,终点ID]` 对准两点方向。镜子设 `reflect:[相邻入射点ID,相邻出射点ID]`，自动以出射方向减入射方向求法向。直通透射不能用于反射法向。平腔端镜可用相同的相邻点表示原路返回。
- `kind` 可选 source、box、crystal、screen、cube、splitter、lens、plate、disc、etalon、mirror、cad、pump_module、sesam。长方体与光源用 `size:[轴长,宽,高]`，圆片用 `radius`、`thickness`。lens 为平凸透镜，凸面朝局部 +Z，可设 `sag`。mirror 为平镜，凹面和柱面等优先导入 CAD。显示缩放用 `scale`，默认 1。内置 `material` 有 glass、plate、mirror、violet、jade、sapphire、graphite、dark、steel、white。按用途修改，不要把实际镀膜性能归因于渲染材质。
- `paths` 每条用 `via` 指定连续节点。共享分束节点，分别画透射和反射段。相同空间路径避免重复叠光。闭路设置 `closed:true` 并重复首节点。可用 `straight` 声明需要按顺序共线的三元组。透射延长线和无偏折薄元件适合此检查，折射、棱镜移轴等按实情布点。
- 盘绕和自定义光纤、虚线、渐变箭头及双向调节标记见[光纤与输出示例](fiber.md)。自由空间光束与光纤使用同一个端点 ID，避免出射口错位。
- `r` 是单一束半径或与节点等长的正半径数组，分段线性插值。光束 `color`、`core_color` 用线性 RGB 数组，`core` 是细芯半径比例，0 表示仅包络。`opacity` 和 `edge` 控制基础透明混合量与边缘增量。末段需要方向箭头时设 `arrow:true`。分束、折射、曲面聚焦和模式传播由助手根据输入指定路径和半径，程序不推导真实腔模。
- `camera` 的 yaw 和 elevation 单位为度。fill_x、fill_y 给出器件包围盒占画幅的上限。shift_x、shift_y 按画幅宽高比例移动取景中心。clearance 为最低点离接影面的距离。默认正视，yaw 为 0°、elevation 为 53°。默认版式为横图。顶层 `background` 为线性 RGB，`shadow` 控制阴影强度，`samples` 是高清 Cycles 采样数。顶层 `gpu:false` 可改用 CPU。
- `labels` 的 `node` 锚定器件，或用 `uv:[u,v]` 从左下角定位。`offset:[dx,dy]` 两轴均按画幅宽度归一，向上为正。`size` 为字号与画幅宽比，默认继承顶层 `label_size`，缺省值 0.0285。文字锁在相机平面。默认强制为黑色，旧布局中不同的文字颜色会被忽略。仅在用户需要彩色字体时设 `colored_labels:true` 并通过 `colors` 定义具名颜色。可用 `image` 代替 text，配 `width` 宽比及可选 `crop:[左,上,右,下]` 原图像素边界，通过 Blender 纹理显示用户的光斑插图。考虑到贴图会打包整个源文件，有敏感内容时使用用户允许打包的独立素材。中文标签指定支持相应字形且允许嵌入的 `font`。检查下标、负号及特殊符号。
- `assumptions` 记录未指定的尺寸、型号替代、假色和省略因素。为清晰而改变的几何与实测参数分开记载。扩展形状时保留原点、局部轴和集合约定。

## 字体、光束和透明度

高清 PNG 通过 `ppi` 设置打印密度，默认 600。实际宽度（毫米）等于横向像素数乘以 25.4 再除以 ppi。例如双栏 177.8 mm 可使用 4200 像素和 600 ppi。只改密度标记不会增加细节。需要更高精度时提高 resolution 和采样数。预览图使用缩小的像素尺寸。

- **字体**。优先在本机查找 Arial Regular。显式指定的布局 `font` 或启动 Blender 前设置的环境变量 `OPTICAL_FONT` 可覆盖默认值。使用有权使用的本地字体路径，绝对路径或布局文件所在目录的相对路径均可。缺少 Arial 时按可用性回退到 Liberation Sans、DejaVu Sans 或 Blender 内置字体，在 audit.json 中告知替代情况。中文字体可按需指定。不要把未获分发授权的 .ttf 上传到公共仓库。
- **字号与上下标**。使用单行标签。上下标数字可写成 L₁、Nd:YVO₄ 和 M²。脚本将这些特殊数字转成同一字体、缩小至 70% 的独立文字段落，随相机保持水平。每一行分别调整 offset。标注高度由字体字形决定，报告中的 height_px 为成图像素高度。按拟发表版面核对实际字号。
- **光束**。参考图有明确色彩编码时使用 `color:[r,g,b]` 线性 RGB，还可单独设 `core_color`。否则用 `tone:"red"`、`"orange"` 或 `"yellow"`，省略时按路径顺序循环。默认 `opacity:0.33`，`edge:0.095`，`core:0.30`，`glow:0.082`。glow 为淡发光外层混合量，0 关闭。粗泵浦光可降至 0.04。保持 0 ≤ opacity + edge ≤ 1。
- **玻璃**。glass 对应透镜，plate 对应分光片和透明耦合片，splitter_glass 与 splitter_film 对应立方体和内部薄层。多实体 CAD 的玻璃片和机械件分配不同材质。脚本使用带折射的玻璃，与随观察角度变化的透明分量混合。顶层 `"glass_clear":{"glass":0.72,"plate":0.74,"splitter_glass":0.84,"splitter_film":0.8}` 可按材质覆盖其正面直通分量，数值越大，遮挡越少。范围 0 到 1，属于画面表现参数，不代表实际透射率。检查图中玻璃内的光束仍可辨认，边缘、斜面和厚度保留。若透明件转为灰块，先检查实体叠层、材质和视角，再逐步提高该分量。高反镜及遮光壳体保持不透明。

## 分束和颜色

参考 [双屏分束布局](split.json)。内置示例采用立方分束器。平板分束器用 `kind:"plate"` 和 `reflect:["L","R"]`，L 是入射路径相邻点，R 是反射路径相邻点。透射路径另写并检查共线。90° 立方分束器用 `kind:"splitter"` 和同样的 reflect，`side` 设置边长，`coating` 设置内部对角面材质。普通 cube 只画外形。未指定偏振细节时不要推断分光比。顶层 `colors` 字典提供自定义发光材质，例如 `{"blue":[0.01,0.25,1]}` 可同时供标签与屏上光斑使用。光芯默认在光束颜色上稍作提亮。

## 官方 CAD

1. 先查项目素材或历史库。需要新型号时核对 [Thorlabs 产品目录](https://www.thorlabs.com/) 的规格与厂商 CAD，优先使用实际型号。运行 `python scripts/fetch_step.py 型号 项目/assets` 下载单个可公开获取的 Thorlabs STEP 与来源记录。接口变动或被限时改用厂商产品页 CAD 下载，或已有的已核对文件。将 `python scripts/step_mesh.py INPUT.step OUTPUT.mesh.json --item 型号` 用于转换。两条命令位于技能的 scripts 下。
2. 打开网格元数据核对单位、反射顶点、偏心、轴向、零基部件顺序。示例节点为 `{"kind":"cad","at":[40,0],"file":"assets/CM254-050-E03.mesh.json","origin":[0,0,3],"cad_axis":[0,0,1],"cad_up":[0,1,0],"reflect":["L","M2"],"material":"mirror","url":"https://www.thorlabs.com/item/CM254-050-E03"}`。原点为此版本曲面顶点。不同模型版本重新查验。用 `parts:{"2":"glass","4":"glass"}` 指定多实体不同材质。可用 `show_parts:[2,4]` 仅显示第三、第五个实体，原部件编号保持不变。CAD 轴指本地光轴，场景轴用 axis、along 或 reflect。
3. 立方分光器的内界面须与两路光方向一致。用 CAD 局部基向量和 up 控制滚转。柱面镜还要核对母线方向。旋光器与隔离器、相机外壳与传感器分别核实。备选型号只作为几何参考。
