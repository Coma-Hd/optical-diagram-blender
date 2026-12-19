# 光纤、虚线和渐变输出

将下面的 JSON 保存为 `fiber.json`。这张小图使用程序化泵浦模块、虚线、两圈光子晶体光纤和渐变箭头。图中颜色只标记光路和宽带出光，不代表测量光谱。坐标和半径均以毫米计。

```json
{
  "name": "Fiber example",
  "resolution": [900, 340],
  "samples": 12,
  "camera": {"fill_x": 0.87, "fill_y": 0.63, "shift_y": -0.042},
  "nodes": {
    "A": {"at": [0, 0], "kind": "pump_module", "scale": 0.82},
    "B": {"at": [68, 0]},
    "C": {"at": [189, 0]},
    "D": {"at": [256, 0]}
  },
  "paths": [
    {"name": "Input", "style": "dashed", "tone": "red", "via": ["A", "B"], "r": 1.8, "period": 11, "arrow": true, "duty": 0.58},
    {"name": "PCF", "style": "pcf", "via": ["B", "C"], "coil": [19, 21, 18, 8], "r": 2.1, "turns": 2},
    {"name": "Output", "style": "spectrum", "via": ["C", "D"], "r": 2.3}
  ],
  "labels": [
    {"node": "A", "text": "Pump", "offset": [-0.085, -0.095]},
    {"node": "B", "text": "PCF", "offset": [0.17, -0.095]},
    {"node": "D", "text": "Output", "offset": [-0.085, -0.095]}
  ]
}
```

在技能根目录运行预览，按[运行与验收](run.md)检查成图。

```sh
blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python scripts/draw.py -- fiber.json renders/fiber01 --preview
```

## 按原图选择路径

| `paths[].style` | 用法 |
| --- | --- |
| `dashed` | `period` 指定目标周期，`duty` 为实线占比，取大于 0 且小于 1 的数。用 `"arrow":true` 添加末端箭头。 |
| `spectrum` | 沿 `via` 的两端依次着色，默认带箭头。可用 `"stops":[[0,[1,0.2,0.1]],[1,[0.1,0.5,1]]]` 设置从起点到终点的线性 RGB 色标。 |
| `fiber` | 用 `via` 串接多个控制节点，或仅给出两端并用 `points` 添加中间三维坐标，例如 `[[108,0,0],[125,20,8],[157,15,-5]]`。 |
| `pcf` | `via` 指定两端，`coil` 依次设置横向半径、纵向半径、匝间距、深度起伏。`turns` 默认 2，匝数乘以匝间距须小于两端间距。用 `up` 选择盘绕方向。 |
| `pigtail` | 画盘绕尾纤。起点向左出纤，终点向右出光。两端的 Y 坐标须不同。用 `loop_radius` 和 `depth` 调节环形与深度，`"ferrule":false` 隐藏末端套筒。 |

光纤的 `r` 是单个正数。指定中间 `points` 或多个 `via` 节点时，曲线按控制点生成，替代自动盘绕。检查 `audit.json` 中的 `fiber_checks` 和侧视图。若 `possible_self_contact` 为真，拉开匝间距、调整深度或修改控制点后再检查。

## 器件与标注

- `kind` 可选 `pump_module` 或 `sesam`。前者以出纤口定位，后者以吸收面中心定位，`axis` 指向外侧。
- 对多实体 `cad` 节点，用 `"show_parts":[0,2]` 只显示第一个和第三个实体。请先核对该模型的原始部件编号。
- 在布局顶层设置 `"angle_cue":{"node":"C","radius":0.05,"start":30,"end":120}` 可以为节点 C 加双向弧箭头。半径按画幅宽度计，角度单位为度。该标记随文字一起隐藏。

其他字段见[布局与器件](layout.md)。
