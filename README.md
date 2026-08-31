# Image Data Reading

从学术论文图片中提取定量数据并保存为 CSV 的 Codex Skill。

支持散点图、曲线图、点线图、误差棒、热图和云图。默认输出宽表 CSV：第一列为横坐标，后续每列为一条数据线。

本地图片默认采用单次本地处理，不调用浏览器、网络连接、MCP 或外部 API；失败时最多进行一次有参数变化的重试。

## 功能

- 散点和标记点检测
- 连续曲线与短缺口曲线追踪
- 水平、垂直误差棒提取
- 热图、云图的颜色条数值映射
- 线性、对数和反向坐标标定
- 模糊或遮挡数据的受约束推测
- 无法辨认时估计模糊数据点或线带的中心，再结合邻近轨迹平滑补全
- 散点和曲线采用置信度加权平滑，近乎不变的曲线自动加强抑噪
- 大数据点取完整标记的几何中心，粗曲线取上下边界的中线
- manual 模式同样执行平滑；QA 图严格由最终 CSV 反投影生成
- 支持排除图例、文字、水印和异常同色组件，防止额外错误数据进入 CSV
- 提取后把最终 CSV 数据重新绘制到原图上，输出严格对应的重叠对比图
- 补全共同横坐标上被其他序列覆盖的点
- 排他识别距离很近的相似颜色序列
- 误差上下限作为对应数据线的相邻列
- 不保存置信度、像素位置等非核心列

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
使用 $image-data-reading 提取这张图中的数据。
CSV 第一列保存公共横坐标，后面每列保存一条数据线，误差数据单独放列，其他信息不要。
```

也可以直接运行脚本：

```bash
python scripts/digitize.py points --image figure.png --config config.json --output data.csv --overlay overlay.png
```

共享采样横坐标或共同原点时，可在配置中加入：

```json
"sampling": {
  "expected_x": [0, 1, 2, 3, 4],
  "shared_x": true,
  "shared_origin": true
}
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

图片数字化无法保证恢复作者未公开的原始数据。被覆盖点只在共享横坐标、邻近趋势或共同原点提供依据时补全，并保存 `inferred`、`confidence` 与 `uncertainty_*`。缺少有效约束时不会凭空造数。
