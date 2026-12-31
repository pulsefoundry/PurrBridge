# R1B · PB2 固件 2.0.0

目标为 STM32G431CBT6、8 MHz HSE，PA9 / PA10 经 U8 连接 CH340N。由 Mac 发送一条命令触发一帧。上电不自动测量。USB-C 经 CH340N 提供串口，芯片本身不用枚举 USB。J2 的 A7Z 串口未启用。

## 构建

在仓库根目录使用 GNU Arm Embedded 工具链与 make。下列命令只编译。首板构建使用 arm-none-eabi-gcc 16.2.0。

~~~sh
make -C firmware/usb
~~~

| 文件 | 装载位置 | 首板版本 |
|---|---|---|
| build/PurrBridge-R1B.hex | 自带地址的 Flash 镜像 | 起始 0x08000000 |
| build/PurrBridge-R1B.bin | 0x08000000 | 6,544 字节，含启动向量 |
| build/ram.bin | 0x20000000 | 6,456 字节，只适用于调试器装载 |

首板已经烧录并通过冷启动，无须再次写入。Flash 版开启独立看门狗，RAM 版便于调试，未启用该看门狗。应用固件不提供擦除或自编程命令。首板的安装检查与镜像指纹见[台架记录](../../measurements/2026-12-31)。其他板卡应先核对型号、供电、连线和现有固件，保留原有内容，按烧录器的校验流程操作。不要把 ram.bin、早期 meter 或 polymer 调试程序写入 Flash。

诊断构建可单独使用 make -C firmware/usb BUILD=build-direct EXTRA=-DPB_DIRECT，将时钟改为 HSE 直驱，限制 100～1,000 Hz。使用独立构建目录，避免混用两种时钟配置。

## 采集过程

- 上电将 PA7 拉低，PB0～PB2 置为 G0。验证晶振、时钟、双 ADC 校准和输出关断后回应 READY。RUN 灯表示请求处理，初始化失败或硬故障也可能常亮。
- 通常由 8 MHz HSE 经 PLL 得到 64 MHz，ADC 同步时钟 32 MHz。TIM6 触发 DAC1 正弦查表，TIM2 同时触发两路 ADC。ADC 与 DAC 使用不同的整周期采样点数，满足 ADC 点数 × 分频计数 = DAC 点数 × 分频计数。
- 每路保存 1,024 个样本，包含整数个周期。基波 DFT 输出峰值相量。实际合成频率由时钟除以每周期总计数计算，取决于晶振实际频率。100～20,000 Hz 的整数请求均能生成时序，最差标称合成偏差约 2.50%。测量计算使用合成值。1 kHz 以上尚无本版的已知负载验证。
- 自动挡从 G0 开始，按电流幅值选择反馈网络，跨阻放大器削顶时退挡。每次采集结束先断开输出，再停定时器和 DMA、恢复 DAC 中点和 G0。关断检查包含 PA7 的引脚读值和输出寄存器。每条请求有限长，拔掉主机串口不会启动下一帧。故障可能要求重新上电。
- 硬件实现参照 [ST RM0440](https://www.st.com/resource/en/reference_manual/dm00355726-stm32g4-series-advanced-armbased-32bit-mcus-stmicroelectronics.pdf) 与 [STM32G431 器件头文件](https://github.com/STMicroelectronics/cmsis-device-g4/blob/master/Include/stm32g431xx.h)。本工程直接操作寄存器。

## PB2 串口协议

115200 bit/s，8N1，无流控。ASCII，LF 结尾，接收可带 CRLF。同时只允许一个未完成请求。除裸查询 ID? 和 S? 以外，每条请求和所有响应都在正文后追加星号与四位大写十六进制 CRC，再发 LF。CRC-16/CCITT-FALSE 仅覆盖正文，初始值 0xFFFF，多项式 0x1021，非反射，无末异或。123456789 的结果是 29B1。超时或校验失败应停止并重新查状态，避免盲重发。

| 请求正文 | 行为 |
|---|---|
| ID? | 固件识别。返回 PB2,R1B,版本,时钟Hz,最高频率Hz,最大mV,READY,FLASH 或相应故障与运行位置 |
| S? | 返回 S,IDLE,成功帧数,拒绝计数,末帧序号。上电清零 |
| M,序号,频率Hz,激励mV,挡位 | 频率 100～20,000 整数，100～300 mV RMS，挡位 A 或 0～3。0 mV 仅允许固定挡 0，用于输出关断采样 |
| W,序号 | 只读上一个成功帧的一周期原码，返回 W,序号,点数,V0,I0,V1,I1,…。不重新激励 |
| B,序号,频率Hz,激励mV,0 | 正偏置实验，限 100、120 或 200 Hz 和 100～200 mV RMS。独立限制 DAC 码及差分直流读值。当前板的 USB 版未带夹具验证，图形界面不启用 |

序号为 1～999999。两条查询的冷启动响应实例如下。

~~~text
PB2,R1B,2.0.0,64000000,20000,300,READY,FLASH*8D01
S,IDLE,0,0,0*1FCF
~~~

采样成功返回 22 个字段。故障回复为 ERR,原因，均带校验。

~~~text
Z,id,kind,hz,ticks,n,mV,g,flags,Vre,Vim,Ire,Iim,Vdc,Idc,Vlo,Vhi,Ilo,Ihi,dac_n,dac_ticks,IDLE
~~~

hz 为请求值，实际频率 f = clock / (n × ticks)。g 为实际挡位。V 通道是两倍差分电压，I 通道是反相跨阻输出，数值均为 ADC 输入端的 µV。复数的实部与虚部按峰值给出。flags 位 0、1 分别表示 V、I 削顶，位 2、3 分别表示 V、I 基波峰值低于 4 mV。健康标志为零且非关断时才换算阻抗。

常通支路是 100 kΩ 与 22 pF 并联。G0～G2 分别再并入 100 Ω / 330 pF、1 kΩ / 100 pF 或 10 kΩ / 33 pF 的并联 RC，每个可选支路串联约 3.7 Ω 的开关导通电阻。G3 仅用常通支路。以标称网络求得反馈阻抗 Zf，计算 Z = −0.5 × Zf × V / I。串联等效电容 Cs = −1 / (2πf Xs)，仅取负电抗。串联等效电感 Ls = Xs / (2πf)，仅取正电抗。换算结果不含夹具补偿。

[Mac 应用与 Python 控制台](../../host) · [离线测试](../../tests)
