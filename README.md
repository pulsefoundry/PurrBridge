# PurrBridge R1B · 四线 LCR 电桥

PurrBridge 用一颗 STM32G431CBT6 产生正弦激励，同时采集元件两端的电压和流经元件的电流。通过两路基波的幅度和相位，可以求出复阻抗。首板已经用四线开尔文夹测过电阻和电容。补装 U8 后可以通过一根 USB-C 数据线独立启动，在 Mac 应用或终端里查看测量结果。带载精度和电感测量仍待验证。

[终端上位机](#终端上位机) · [Mac 应用](host) · [USB 固件与协议](firmware/usb) · [冷启动实测](measurements/2026-12-31) · [原理图 PDF](docs/PurrBridge-R1B.pdf) · [KiCad 工程](hardware) · [生产文件](fab) · [固件与接线](firmware) · [实测数据与复算](measurements)

[![PurrBridge R1B 首板实拍，左侧为 SWD，右上为 USB-C，下方是两红两黑的四线接口](docs/PurrBridge-R1B.jpg)](docs/PurrBridge-R1B.jpg)

*R1B 首板实拍。拍照时 U8 留空，12 月 31 日已补装。板上从左到右为 HCUR、HPOT、LPOT、LCUR。点击照片可查看焊接细节。*

## 用一根 USB-C 数据线测量

R1B 已通过 USB-C 独立冷启动。打开 [PurrBridge 上位机](host)，选中电桥串口后点「连接电桥」。连接时会先查询身份和关断状态。建议先让四个插座空置做关断采样。接入独立、已放电的无极性器件后，从 1 kHz、100 mV、自动挡开始。板卡已运行 PB2 时，正常测量不需要 Pico 2。

[![PurrBridge 的本地历史回放界面，224J100 薄膜电容样品](docs/PurrBridge-USB.png)](host)

*上图回放的是 12 月 25 日的原始采样。12 月 31 日独立启动时没有接夹具。下方两张终端截图展示了后续的 USB 带载读数。*

## 终端上位机

[下载终端版（ZIP）](https://github.com/pulsefoundry/PurrBridge/raw/refs/heads/main/host/tui/PurrBridge-Terminal.zip) · [操作与源码](host/tui) · [动态演示](docs/PurrBridge-Modern.gif)

解压后打开 `PurrBridge.command` 或 `PurrBridge-Modern.command`。也可以在仓库根目录用 Python 3.9 或更新版启动。

```sh
python3 host/purrbridge.py tui
```

默认回放 8 组实测样品。按 `T` 预览五套主题，回车保存，`Esc` 取消。按 `1` 至 `6` 切换读数、波形、趋势、扫频、参数和记录。连接实物前先断开其他上位机的串口，再按 `C` 选择电桥。按 `?` 查看全部快捷键。

**MODERN · 连续测量**　5 kHz、200 mV，自动量程选用 G3。第 84 帧显示串联等效电容 1.0099 nF，相位 −88.95°。

[![PurrBridge 现代主题，USB 连续测量，1.0099 nF，状态 OK](docs/PurrBridge-Terminal-Modern.png)](docs/PurrBridge-Terminal-Modern.png)

**MINIMAL · 读数告警**　5 kHz、100 mV，固定 G1。第 162 帧显示 1.0500 nF，同时出现 `I_SPAN!`。跨阻通道的整帧峰峰值异常，这一帧仅用于排查。按 `5` 可对照整帧和基波的峰峰值。

[![PurrBridge 黑白极简主题，保留第 162 帧，屏幕底部提示 I_SPAN](docs/PurrBridge-Terminal-Minimal.png)](docs/PurrBridge-Terminal-Minimal.png)

*两张截图均来自 2027 年 1 月 1 日的 PB2 2.0.0 USB 实测，点击可看原尺寸。两帧的激励和挡位不同。主题只改变显示，`OK` 不代表仪器已校准。*

## 首板测到了什么

2026-12-25，板上运行 8 MHz 临时 SRAM 固件。Pico 2 通过 SWD 传输测量指令与结果。下表每项为固定挡两轮、共 24 帧的平均值。除正偏置电解外，均使用 1 kHz 和 300 mV RMS 的 DAC 设定。电容端实际电压见各份报告。

| 被测件 | 比较基准 | 串联等效读数 | 相对偏差 |
|:--|--:|--:|--:|
| [电阻 · 10 kΩ](measurements/2026-12-25/PurrBridge-R1B-SWD-20261225.md) | 10,000 Ω | 9,955.01 Ω | −0.450% |
| [电阻 · 1 kΩ](measurements/2026-12-25/PurrBridge-R1B-1k-20261225.md) | 1,000 Ω | 1,001.660 Ω | +0.166% |
| [电阻 · 100 Ω](measurements/2026-12-25/PurrBridge-R1B-100R-20261225.md) | 99.99 Ω（标定值） | 100.443 Ω | +0.453% |
| [电阻 · 10 Ω](measurements/2026-12-25/PurrBridge-R1B-10R-20261225.md) | 10 Ω | 10.1428 Ω | +1.428% |
| [透明薄膜 · 683J](measurements/2026-12-25/PurrBridge-R1B-683J-20261225.md) | 68 nF | 71.99 nF | +5.87% |
| [固态铝电解 · 50 V](measurements/2026-12-25/PurrBridge-R1B-47uF-20261225.md) | 47 µF | 44.90 µF | −4.46% |
| [薄膜 · 224J100](measurements/2026-12-25/PurrBridge-R1B-224J100-20261225.md) | 220 nF | 210.45 nF | −4.34% |
| [独石 · 104P](measurements/2026-12-25/PurrBridge-R1B-104P-20261225.md) | 100 nF | 95.83 nF | −4.17% |

47 µF 电解使用单独的正偏置程序，在 120.19 Hz、DAC 设定 200 mV RMS 下测量。除 99.99 Ω 外，比较基准均为元件标称值。**电桥尚未校准，偏差包含元件本身的差异。**

- [短路复测](measurements/2026-12-25/PurrBridge-R1B-SHORT-20261225.md)中，仅改变夹爪接触位置，1 kHz 残余复均值的模便从 21.9 mΩ 变为 6.4 mΩ。两次都触发电压过低标志，暂不据此报告毫欧精度。
- 自动量程、同步解调和四线采集已在首板上运行。12 月 25 日的临时程序覆盖 100 Hz～1 kHz，12 月 31 日的 USB 固件支持 100 Hz～20 kHz 的频率请求。实测已发现低频换挡差异，小 ESR、损耗因数和高频性能待校准验证。
- U8 是 USB 串口一侧的电平转换器。补装后通过双向回环、独立启动及空端子测试。下一步以四线夹和已知负载验证各频率与挡位，再做开路和短路补偿。

## 硬件与装配

R1B 为 96 × 78 mm 四层板，厚 1.6 mm，贴片器件都在顶面。USB-C 和 Cubie A7Z 的供电路径由 J10 选择。R1B 采用自动平衡电桥结构，模拟开关切换跨阻放大器的反馈网络。每帧包含 1,024 对同步 ADC 样本。

| 用途 | 文件 |
|---|---|
| 查看电路与版图 | [三页原理图](docs/PurrBridge-R1B.pdf) · [KiCad 10 项目](hardware/PurrBridge-R1B.kicad_pro) · [PCB](hardware/PurrBridge-R1B.kicad_pcb) |
| 制作与装配 | [Gerber 与钻孔](fab/PurrBridge-R1B-Gerber.zip) · [SMT BOM](fab/BOM-SMT.csv) · [顶面坐标](fab/CPL-Top.csv) · [插件 BOM](fab/BOM-THT.csv) |
| 核对实物 | [顶面位号图](fab/Placement-Top.png) · [装配渲染](fab/Assembly.png) · [电源测试点](docs/PurrBridge-R1B-test-points.png) |
| 工程检查 | [首板审查](首板审查.md) · [ERC](docs/ERC.rpt) · [DRC 与原理图一致性](docs/DRC.rpt) · [仿真结果](simulation/Results.png) |

> **接线前请断电。** 只测脱离电路、充分放电且无残余电压的无源器件。四个端子都不能外接电源或地。普通交流程序用于无极性器件。正偏置实验程序仅在记录中的 47 µF 样品上验证过。

## 无硬件复算

用 Python 3.10 或更高版本，在仓库根目录运行以下命令。只需标准库。

```sh
python3 measurements/replay.py
```

脚本从原始采样复算九份汇总，校对逐帧结果和各批末帧波形。[数据说明](measurements)包含开路对照的复用方式、计算公式和精度边界。
