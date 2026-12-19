# Blender 三维光路图

上传一张二维光路图，Codex 识别器件和光路，在 Blender 中搭建场景，输出可编辑的 `.blend` 工程、带标注和无标注的两张高清 PNG。

![立方分束器将入射光分为两路，分别到达屏 A 和屏 B](assets/split.png)

## 安装

1. 安装 Blender（已用 4.5 LTS 测试）。如果命令行找不到 `blender`，调用时告诉 Codex 安装路径。
2. 下载并解压本仓库，把含 `SKILL.md` 的文件夹改名为 `optical-diagram-blender`，放入 `~/.codex/skills/`。若已设置 `CODEX_HOME`，放入其 `skills/` 目录。
3. 在 Codex 中新建对话，上传二维光路图，发送下面这段话。

## 调用示例

> 用 $optical-diagram-blender 将这张图绘制成论文用的三维光路图。保留原图的光路、分支和颜色，给我可编辑的 Blender 工程和两版高清图。

默认白底、正面俯视 53°，优先使用黑色横排 Arial。光束半透明、微发光，透镜和分束器保留通透感。可随图补充器件型号、间距和出图尺寸。

支持独立渲染，也可选用 Blender MCP 和 Thorlabs STEP 模型。光束与光纤用于示意，未标注的尺寸会注明估计依据。

[分束示例](references/split.json) · [光纤示例](references/fiber.md) · [布局参数](references/layout.md) · [运行与检查](references/run.md)
