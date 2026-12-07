# 斜边 MTF 工具说明书

本手册按实际操作顺序编写。第一次运行，建议用仓库中的十张基准图核对安装；以后换成自己的图，通常只需更换输入路径与选区。有关 ESF、LSF 和频率响应的推导，以及误差实验的解释，请读[项目学习文档](project-guide.zh-CN.md)。

## 1　安装并确认入口

以下命令在项目根目录的 PowerShell 中执行。这里用 Python 3.13 验证过安装。打开终端后用 `python --version` 确认解释器，再创建本项目的独立环境。直接调用环境里的解释器，无须修改 PowerShell 的执行策略。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-tool.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe src/run_metrology.py --help
```

为便于粘贴下文的命令，在**同一个 PowerShell 窗口**中定义一次 `$py`。重新打开终端后再执行这一行。

```powershell
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
```

[基础依赖](../requirements.txt)包含 NumPy、SciPy、Matplotlib 和 Pillow，可运行造图、基准验证和 Python 误差实验。[工具依赖](../requirements-tool.txt)还包含 OpenCV，用于缩略图定位和视频采集，已经包含基础依赖。在 macOS/Linux 上，建环境后用 `.venv/bin/python` 替换 Windows 解释器路径，直接以它运行各脚本。验证图使用中文标注，系统有微软雅黑、Noto Sans CJK SC 或苹方时可正常显示。

## 2　先跑一次可以核对答案的测量

```powershell
& $py src/run_metrology.py --inputs data/synthetic --roi 0 0 256 256
```

这条命令读取十张线性浮点图，以整幅图为选区，终端应显示 `Accepted 10/10`。报告写入 `results/runs/` 下的新目录，每次运行会生成独立目录。打开 `measurements.csv` 找到 `edge_A_sigma1.0.npy`，倾角约 5°，MTF50 约为 0.186479 cycles/pixel。同名模型 B 的结果约为 0.179267。仓库附有这个命令对应的[示例报告](../results/examples/synthetic_baseline)。

处理单个文件时直接给路径。`--out` 可以指定一个**尚未存在**的目录，已有目录会触发错误。下面的命令给一次报告起名；若再次执行，换一个名字或省略 `--out` 即可。

```powershell
& $py src/run_metrology.py --inputs data/synthetic/edge_A_sigma1.0.npy --roi 0 0 256 256 --out results/runs/first-edge
```

## 3　换成自己的照片

### 输入格式与亮度

`--inputs` 后可以接多个文件或目录。有空格的路径要加引号。目录只扫描当前这一层，识别 `.jpg`、`.jpeg`、`.png` 和 `.npy`。同一目录有同名 NPY 和 PNG 时优先选择 NPY，避免把预览图重复计数。要有意研究量化的影响，可以直接指定那个 PNG 文件。

| 输入 | `--encoding auto` 的行为 | 什么时候手动指定 |
| --- | --- | --- |
| 二维数值型 NPY | 按线性灰度直接读入，要求有限实数 | 通常保持默认。NPY 不接受 `srgb`。 |
| 8 位 RGB 或单通道 JPEG/PNG | 按 sRGB 解码；RGB 先逐通道线性化，再按 0.2126、0.7152、0.0722 加权成灰度 | 已知文件保存的是线性灰度时，选 `--encoding linear`。 |
| 仓库的合成 PNG | 自动模式同样会按普通图像处理 | 生成器直接量化了线性亮度，测这些 PNG 应明确写 `--encoding linear`。 |

灰度编码会改变 ESF 的形状。相同图像只改 `--encoding` 就可能得到不同读数，因此报告会记录实际采用的编码。透明 PNG、调色板或高位深图像需要先准备成受支持的格式；已有线性数值数据可以直接存成二维 NPY。

### 自动定位与手动选区

先用自动定位跑公开手机样片，再查看生成的 `previews/`。如需核对固定位置，可以运行第二条命令。

```powershell
& $py src/run_metrology.py --inputs data/experimental/xiaomi17pro_pilot.jpg --auto-size 128
& $py src/run_metrology.py --inputs data/experimental/xiaomi17pro_pilot.jpg --roi 1578 1088 128 128
```

自动定位先在最长边不超过 800 像素的缩略图上做轻度平滑，寻找相对水平或竖直轴倾斜 1° 至 20° 的长线段，再选择靠近画面中心、能容纳指定选区的线段。默认正方形边长是**原图上的 128 像素**。之后程序回到原始像素裁剪，缩略图只参与定位和预览。公开样片的自动报告可用于核对选区和原因字段。[预拍报告](../results/examples/phone_pilot)

手动参数依次为 `X Y W H`，即左上角横坐标、纵坐标、宽和高，以校正 EXIF 显示方向后的原图为准。原点为左上角 (0, 0)，向右、向下坐标增大。例中的框覆盖列 1578 到 1705、行 1088 到 1215。手动框的宽、高均须至少 32 像素，并完整落在图内。选区里应有一条贯穿的直边，两侧保留平台，避开角点、另一条边、纸张外框和明显高光。固定装置用同一位置方便比较；手持组即便用同一组坐标，也要逐张看预览。

## 4　摄像头、视频与重复测量

照片可直接从手机拷到电脑后按上一节处理。`--camera` 使用电脑上可被 OpenCV 打开的摄像头索引。焦距、采集分辨率和曝光取决于所用设备和驱动。下面第一条命令从设备 0 取 10 帧，采集间隔设为 1 秒。第二条从已有视频的起始位置依次读 3 帧；请将示例文件名替换为自己的视频路径。

```powershell
& $py src/run_metrology.py --camera 0 --count 10 --interval 1
& $py src/run_metrology.py --video "test.avi" --count 3
```

采集到的每一帧都保存为 `frames/frame_001.png` 等无损 PNG，之后通过同一套测量函数分析。摄像头在两次读帧之间持续抓取并丢弃缓冲帧。视频模式读取连续帧，`--interval` 只影响实时摄像头。如果视频帧数少于请求数，报告保留已经获取的帧和分析结果，`capture_error` 记录流结束的位置。

若打算估计重复性，先固定靶、照明、倍率、焦点、图像尺寸与曝光策略，连续独立采集同一条件的图像，并预先规定选区规则。假设十张照片已放进 `data/experimental/series01`，可用以下命令。请按实际图像选取坐标。

```powershell
& $py src/run_metrology.py --inputs data/experimental/series01 --roi 1578 1088 128 128 --repeat-series
```

`--repeat-series` 表示使用者确认这些输入属于同一测量条件。至少两张有效，且有效图像的尺寸、选区尺寸和编码一致时，软件会用有效 MTF50 计算均值、样本标准差（分母 $n-1$）和相对标准差 $100s/\bar f$。汇报时同时给出有效数和总数。例如，8/10 张有效就应保留“8/10”，再给这 8 张的统计量。十个不同模型条件或同一照片的多个裁剪适合比较条件效应，不适合当成十次独立拍摄。

## 5　怎样读一份报告

| 文件 | 建议先看什么 |
| --- | --- |
| `summary.json` | 输入模式、来源、选区、亮度编码、总数、有效数和拒绝数。采集中断读 `capture_error`，重复组读 `repeat_series`。 |
| `previews/*.png` | 每张可解码的输入有一张缩略预览。绿色框表示测量通过，橙红框表示候选框内测量被拒。无法得到可绘制选区时预览可能没有框。 |
| `measurements.csv` | 每图一行。先读 `status` 和 `reason`，再读有效图的 `tilt_deg`、`fit_rms_px` 和 `mtf50_cycles_per_pixel`。后者为空表示这张图没有有效读数。 |
| `mtf_curves.csv` | 每个有效样本在各频率处的完整数据，包括源文件、频率和归一化 MTF。整批被拒时保留表头。 |
| `mtf.png` | 有效曲线叠图，最多显示前十条，全部数值保存在曲线 CSV 中。至少有一条有效曲线时才生成。 |
| `frames/` | 摄像头或视频模式下保存的原始解码帧，适合事后检查或用固定 ROI 再测。 |

逐图表里的 `image_w/image_h` 是整图宽高，`roi_x/roi_y/roi_w/roi_h` 是实际测量位置，`encoding` 是本次采用的响应假设。`tilt_deg` 是相对最近图像轴的无符号倾角，`fit_rms_px` 衡量逐行边缘中心与拟合直线的偏离程度。仓库内的 `source` 按项目根目录写相对路径，`preview` 按本次报告目录写相对路径。外部照片的来源路径会保留在自己的本地报告中。

程序完成一批分析，即使所有图都被质量检查拒绝，也会正常结束。自动化调用时应读取 `accepted` 和 `rejected` 判断有没有有效测量。输入目录不存在、无法建立报告、采集设备打不开或视频提前结束等运行错误则返回非零退出码。PowerShell 可用 `$LASTEXITCODE` 查看。

## 6　重新生成理论图、验证表与 MATLAB 对照

下面三步有顺序。第一步生成输入和理论值，第二步独立测量并保存基准，第三步核对基准并运行误差实验。这组命令会重新生成同名基准产物，日常测自己的照片只需使用 `run_metrology.py`。

```powershell
& $py src/simulate_edge.py
& $py src/validate_baseline.py
& $py src/analyze_measurement_error.py
```

要重算 MATLAB 对照，用下列命令替换第三步。需要能运行 `matlab -batch`，并装有提供 `measureSharpness` 的 Image Processing Toolbox。可将 `matlab` 换成可执行文件的完整路径。普通 Python 路径可以独立运行前三步，仓库另附已生成的 MATLAB 对照表。

```powershell
& $py src/analyze_measurement_error.py --matlab matlab
```

| 文件 | 记录的内容 |
| --- | --- |
| [theory_mtf50.csv](../results/tables/theory_mtf50.csv) · [integration_check.csv](../results/tables/integration_check.csv) | 模型参数与解析 MTF50，面积积分由 8 × 8 加密到 16 × 16 的亮度变化 |
| [baseline_mtf50.csv](../results/tables/baseline_mtf50.csv) | 从像素估计的倾角、拟合误差、MTF50 以及与理论的差 |
| [baseline_curve_errors.csv](../results/tables/baseline_curve_errors.csv) · [baseline_curves.csv](../results/tables/baseline_curves.csv) | 各图完整频率响应的 RMSE、最大绝对差和对应频率，以及计算这些量所用的每个频点 |
| [sensitivity_trials.csv](../results/tables/sensitivity_trials.csv) · [sensitivity_summary.csv](../results/tables/sensitivity_summary.csv) | 逐次实验的条件、种子和状态，以及分组有效数、均值和样本标准差 |
| [matlab_comparison.csv](../results/tables/matlab_comparison.csv) | 两套实现与理论值的逐图对照，附 MATLAB 返回的角度与置信标志 |

生成器、测量函数、误差脚本和对照函数分别位于 [simulate_edge.py](../src/simulate_edge.py)、[measure_edge.py](../src/measure_edge.py)、[analyze_measurement_error.py](../src/analyze_measurement_error.py) 和 [crosscheck_matlab.m](../src/crosscheck_matlab.m)。[validate_baseline.py](../src/validate_baseline.py)负责测完图后再打开答案表。[metrology_io.py](../src/metrology_io.py)负责读图、定位和采集，[run_metrology.py](../src/run_metrology.py)负责解析命令并写报告。

## 7　命令参数速查

| 参数 | 作用和默认值 |
| --- | --- |
| `--inputs PATH [PATH ...]`、`--camera INDEX`、`--video FILE` | 三选一。分别读取文件或文件夹、电脑摄像头、已有视频。 |
| `--roi X Y W H`、`--auto-size N` | 两种选区方式互斥。默认自动选原图 128 × 128 区域；N 至少为 32。 |
| `--encoding auto/srgb/linear` | 默认 `auto`。选择输入响应，实际命令只写一个值。 |
| `--count N` | 请求的摄像头或视频帧数，默认 10，最少 1。 |
| `--interval S` | 实时摄像头帧间隔，单位为秒，默认 1，允许 0。 |
| `--repeat-series` | 把可比采集声明为重复组，满足条件时汇总有效读数。默认关闭。 |
| `--out DIR` | 指定新的报告目录，默认在 `results/runs/` 下自动建目录。 |
| `--help` | 打印当前版本的完整参数和用法。 |

## 8　出现拒绝或运行错误时

| 现象 | 怎样定位 |
| --- | --- |
| `No suitable long slanted line` | 查看原图，确认边缘足够长且略有倾斜。可手工框一段单边，或减小 `--auto-size`。 |
| `out of bounds or smaller than 32 pixels` | 按校正方向后的原尺寸重新计算坐标，核对右侧和底部边界。 |
| `less than one pixel of lateral motion` 或 `Empty ESF bins` | 选区内各行覆盖的亚像素位置不足。可试稍长的边或稍改拍摄倾角。 |
| `Row centers deviate ... more than 1 pixel RMS` | 逐行中心不能稳定拟合直线。放大原图，检查细纹、第二条边、阴影和失焦，再决定换选区或重拍。 |
| `MTF50 lies outside the evaluated band` | 在 0 到 0.5 cycles/pixel 内没有半高交点。此时应保留原因和空读数。 |
| `File exists` 或不能打开视频设备 | 前者换一个输出目录。后者核对设备索引、系统相机权限或视频路径，再查摘要中已经获得的帧数。 |

排查时保留原图和本次的坐标。只改一个因素，并让下一次测量进入新目录；这样，两份报告的预览、配置和读数可以逐项对照。
