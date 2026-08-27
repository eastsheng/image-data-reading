# Image Data Reading

从学术论文图片中提取定量数据并保存为 CSV 的 Codex Skill。

支持散点图、曲线图、点线图、误差棒、热图和云图，也可处理一定程度的模糊、重叠与遮挡。输出包含数据值、提取不确定度、置信度和 QA 叠加图。

## 功能

- 散点和标记点检测
- 连续曲线与短缺口曲线追踪
- 水平、垂直误差棒提取
- 热图、云图的颜色条数值映射
- 线性、对数和反向坐标标定
- 模糊或遮挡数据的受约束推测
- CSV 与提取结果叠加图输出

## 安装

将仓库克隆到 Codex 个人技能目录：

```bash
git clone https://github.com/eastsheng/image-data-reading.git ~/.codex/skills/image-data-reading
```

Windows PowerShell：

```powershell
git clone https://github.com/eastsheng/image-data-reading.git "$env:USERPROFILE\.codex\skills\image-data-reading"
```

辅助脚本依赖：

```bash
python -m pip install opencv-python numpy pandas
```

## 使用

上传论文图片后对 Codex 说：

```text
使用 $image-data-reading 提取这张图中的数据，保存为 CSV，
生成 QA 叠加图，并标记推测值、置信度和提取误差。
```

也可以直接运行脚本：

```bash
python scripts/digitize.py points --image figure.png --config config.json --output data.csv --overlay overlay.png
```

可用模式：

- `points`：散点与标记点
- `curve`：连续或虚线曲线
- `errorbars`：误差棒
- `heatmap`：热图与云图
- `manual`：人工审核像素坐标后转换

配置说明见 [`references/configuration.md`](references/configuration.md)，CSV 字段见 [`references/csv-schema.md`](references/csv-schema.md)。

## 测试

```bash
python scripts/self_test.py
```

## 精度说明

图片数字化无法保证恢复作者未公开的原始数据。Skill 会区分直接读取值和推测值，并保存 `inferred`、`confidence` 与 `uncertainty_*` 字段。缺少坐标范围、颜色条或有效图像信息时，应停止推测并请求更清晰的原图或 PDF。
