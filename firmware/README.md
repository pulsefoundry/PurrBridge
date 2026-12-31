# R1B · 首板调试

当前首板已安装 U8 和 [PB2 USB 固件](usb)，能够从 Flash 独立冷启动。日常使用请看 [Mac 应用与接线](../host)。本页下半部分保留 2026-12-24 至 25 日空白首板的 SWD 调试步骤。

| 目录 | 用途 | 验证范围 |
|---|---|---|
| [usb](usb) | 日常使用的 Flash 镜像及配套 RAM 测试版本 | 2026-12-31，64 MHz，USB 独立启动和空端子检查通过 |
| [selftest](selftest) | 首次上电，晶振、RUN 灯、ADC 和 DAC 回读 | 2026-12-24，U6、U7、U8 和 C21 当时未装 |
| [meter](meter) | 普通交流测量，电阻、无极性电容和夹具对照 | 2026-12-25，U7 已装、U8 未装，100 Hz～1 kHz |
| [polymer](polymer) | 仅用于此次有极性电解的正偏置实验 | 47 µF / 50 V 单颗样品，固定 G0 |
| [probe](probe) | Pico 2 探针构建说明、目标 ID 检查和接线诊断 | GP2、GP3、GND 三线 |

## 早期 SRAM 版离线构建

以下是早期空白板的临时程序，断电后失效。selftest、meter 和 polymer 不能写入 Flash。已烧录的首板不适用本页后续 SWD 操作。

使用 GNU Arm Embedded 工具链和 make。首板实测版重建使用 arm-none-eabi-gcc 16.2.0。链接脚本把代码、数据和栈放在片上 SRAM，GNU ld 可能报告单个 RWX 段。构建命令本身不访问设备。两种测量程序的合成波形测试另需 Python 3 和主机 C 编译器。

```sh
make -C firmware/selftest
make -C firmware/meter
make -C firmware/polymer
python3 firmware/meter/offline.py
python3 firmware/polymer/offline.py
```

## 四线接法

断电时选 J10 的 1–2 脚，电桥由 USB-C 供电。J9、J11、J12 断开，A7Z 不接。Pico 2 和电桥分别供电。J3 从方焊盘起编号。

| J3 | Pico 2 |
|---|---|
| 1 · 3V3 | 留空 |
| 2 · DIO | GP3 |
| 3 · GND | GND |
| 4 · CLK | GP2 |
| 5 · RST | 留空 |

J5 HCUR 与 J6 HPOT 接红夹的两片夹爪，J7 LPOT 与 J8 LCUR 接黑夹的两片夹爪。同一只夹的两片都应接触同一根器件引脚。两夹只接已经脱离电路、充分放电的无源器件，黑夹不接地。换件前须确认激励已关。

## 普通交流测量

以下操作仅适用于相同的空白首板，会复位主控并覆盖 SRAM。只需看数据时请用[离线复算](../measurements)。先按[探针说明](probe)配置 Pico 2。主机使用 OpenOCD 0.12 和 Python 3。将环境变量 PROBE_SN 设为实际探针的 16 位十六进制序列号。保持测试端空置，两夹各自闭合、彼此绝缘。

在仓库根目录依次执行，先检查三次 DEV_ID 均为 0x468、Flash 容量为 128 KiB。run.cfg 会检查复位向量为空，装载镜像并回读比对。只有看到 READY_IDLE 才继续。

```sh
cd firmware/meter
openocd -c "set PROBE_SN $PROBE_SN" -f ../probe/id.cfg -c "identify_pb; shutdown"
openocd -c "set PROBE_SN $PROBE_SN" -f run.cfg
```

先测关断和开路。检查每批结束返回 `IDLE A=0 B=1 DAC=2048 TIM2=0 TIM6=0`。异常时停止测量并确认关断。

```sh
python3 meter.py baseline_new 1000 0 2 3
python3 meter.py open_new 1000 100 2 3
```

确认关断后，夹上独立 10 kΩ 电阻，按以下示例试测。首行触发采集，次行只重算已有记录。

```sh
python3 meter.py r10k_new 1000 100 2 8
python3 meter.py --read data/r10k_new
```

每次使用新标签。后四个参数依次为频率（100～1,000 Hz）、DAC 设定（0 表示关断，交流为 100～300 mV RMS）、量程（0～3 为固定挡，4 为自动）、重复次数（1～12）。程序只在采集期间接通激励。

## 实测中遇到的问题

更换 GP2 至 CLK 的连接线后 SWD 恢复。早期 128 MHz 版本的失联原因未确定，当时采用 HSE 直接驱动的 8 MHz 版。首次 DAC DMA 测试报错后，将外设端写入改为 32 位，内存端仍为 16 位。后续完成了九组测量。U8 的串口通路已于 12 月 31 日[另行验证](../measurements/2026-12-31)。
