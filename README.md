# 斜边 MTF 测量与误差分析

一条模糊的黑白边界，可以告诉我们成像系统保留了多少细节。这个光学量测自学项目用 Python 从斜边图像重建空间频率响应，先用有解析解的图像检验算法，再把同一套流程用于小米 17 Pro 拍摄的打印靶样片。

![十组合成图像的理论响应与斜边估计](results/figures/baseline_curves.png)

实线是两种采样模型的理论响应，圆点是从图像估计的结果。五种模糊宽度、两种采样模型共十组，MTF50 相对理论值的平均绝对相对误差为 **0.272%**，最大为 **0.723%**。另有 MATLAB `measureSharpness` 的逐图对照，以及改变倾角、选区、分箱和噪声后的 263 次测量记录。

## 从哪里读起

- **想理解实验**，从一个模糊宽度为 1 像素的例子开始，跟随它从灰度图走到频率曲线，再看误差如何产生。[项目学习文档](docs/project-guide.zh-CN.md)
- **想自己测一张图**，工具说明书给出了安装、选区、批处理、摄像头采集和报告解读的完整示例。[工具说明书](docs/user-guide.zh-CN.md)
- **想先看输出**，合成基准包含十条有效曲线，手机预拍示例展示如何从选区预览和逐图记录判断一次测量的状态。[合成基准报告](results/examples/synthetic_baseline) · [手机预拍报告](results/examples/phone_pilot)

## 运行第一个样例

在项目根目录打开 PowerShell。以下命令使用独立的 Python 环境，可直接分析仓库附带的合成图像。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-tool.txt
.\.venv\Scripts\python.exe src/run_metrology.py --inputs data/synthetic --roi 0 0 256 256
```

终端会显示 `Accepted 10/10` 和本次报告的位置。打开报告里的 `mtf.png` 看曲线，再在 `measurements.csv` 查每张图的 MTF50，单位为 cycles/pixel。

## 仓库结构

| 路径 | 用途 |
| --- | --- |
| [src](src) | 合成图生成、斜边测量、误差分析、MATLAB 对照与批处理入口 |
| [data/synthetic](data/synthetic) | 十个线性灰度浮点数组及其 PNG 预览 |
| [data/experimental](data/experimental) · [targets](targets) | 手机预拍样片和可打印的 A4 斜边靶 |
| [results/figures](results/figures) · [results/tables](results/tables) | 验证图、理论参考、逐次试验与汇总数据 |
| [results/examples](results/examples) | 可以直接浏览的两个完整批次报告 |
| [docs](docs) | 学习文档与工具说明书 |

重新生成图表的命令和各张表的用途见[工具说明书](docs/user-guide.zh-CN.md)。
