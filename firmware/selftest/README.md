# PurrBridge R1B · STM32G431 临时自检

2026-12-24，实物首板。U6、U7、U8、C21 未安装。Pico 2 用 RAM 版 Debugprobe 连接 J3。两轮自检均完成，红色 RUN 灯由现场观察确认闪烁。PB12 每 400 万个 TIM2 计数翻转一次。程序结束扫描后继续闪灯，PA7 保持低电平，PA4 回到 2048 码。断电或复位后自检不再运行。没有写入任一板的 Flash。

## 两次启动的实测结果

| 检查项 | 第一次 | 第二次 |
|---|---:|---:|
| HSE 就绪耗时，按 HSI16 标称频率估算 | 0.85 ms | 0.82 ms |
| SYSCLK 直接使用 HSE，TIM2 计数对照 Mac 时间 | 约 8.000 MHz | 约 8.000 MHz |
| PB12 输入和输出读数一致 | 81/81 | 81/81 |
| PA0 电压通道 ADC1 均值 | 2045.27 | 2047.59 |
| PA1 电流通道 ADC2 均值 | 2043.64 | 2043.60 |
| VREFINT 反推 VREF+ | 3.318 V | 3.316 V |
| PA4 回读均值减去 DAC 写入码的范围 | −5.14 至 −1.56 | −4.51 至 −1.99 |
| 同轮同一设定值上行、下行均值的最大差 | 0.23 码 | 0.17 码 |

时钟切换后 RCC_CR 的 HSERDY 为 1，RCC_CFGR 的 SWS 为 HSE，AHB、APB1 均不分频。TIM2 预分频为 0。每轮用 81 个读数、约 10.4 秒做时间拟合，主机计时和 USB 往返有误差，仅用于辨认工作频率，不能用于 ppm 校准。未测试 PLL 或 128 MHz 下的采集。

ADC 时钟为 HCLK/2，采样时间为 640.5 周期。每组丢弃前 4 次，再对 128 次单端转换记录和、最小值、最大值。用先前万用表测得的 AVDD 3.294 V 作近似参考，平均码乘 3.294/4095 估算输入电压。芯片内部基准按 3.000 V × VREFINT_CAL / VREFINT 均值反推。两种参考相差约 22–24 mV，测量时刻不同，绝对电压精度有待同一工况下校准。

根据 [STM32G431 数据手册表 12](https://www.st.com/resource/en/datasheet/stm32g431cb.pdf)，PA4 兼有 DAC1_OUT1 和 ADC2_IN17。DAC 走 512、1024、1536、2048、2560、3072、3584 再逐级返回 512，共 7 个电平、13 个台阶，最后回到 2048。两轮回读均随设定值单调变化。回读差包含 ADC 和 DAC 的共同误差，二者共用参考。此处没有验证焊点到 R22 的连通性、U6 后的激励、量程开关、交流幅相或 LCR 精度。

## 文件与复测

- selftest.c、g431.h、ram.ld、Makefile 为源码和构建文件。编译生成的 selftest.bin 只用于 SRAM 地址 0x20000000，请勿烧入 Flash。使用 GNU Arm 工具链执行 make 可重建。
- sample.log 和 sample2.log 只保留两轮自检的寄存器、计时和结果行。measurements.csv 含通道、输入码、DAC 输出寄存器和 ADC 统计量。运行 python3 report.py 可重算，需 Python 3.10 以上。
- 初次接入时 OpenOCD 提示处理器处于 lockup，复位向量和初始栈字均为 0xFFFFFFFF。启动 RAM 程序后两轮 CFSR、HFSR 均为零。首次镜像校验提示没有工作区，随后用 Mac 回读比较了全部 1300 字节，完全相同。第二轮使用本目录的 verify.tcl 在运行前比对了全部字节。
- 复测仅针对这块未写入启动程序的 R1B。保持被测端空置，A7Z 断开，J10 接 1–2，J9、J11、J12 断开。断电接线，Pico 2 的 GP2 接 CLK、GP3 接 DIO、GND 接 GND，两板各自供电。调试固件引脚见 [Raspberry Pi Debugprobe 配置](https://github.com/raspberrypi/debugprobe/blob/debugprobe-v2.3.1/include/board_pico_config.h)。
- 使用已运行 CMSIS-DAP 的 Pico 2 和 OpenOCD 0.12.0。先执行 make，再在本目录执行以下命令，把 SERIAL 替换为当前探针序列号。第一条会复位主控并装入 SRAM，第二条读取数据。仅需查看本次数据时直接打开 measurements.csv 即可。

```sh
openocd -c 'set PROBE_SN SERIAL' -f run.cfg
openocd -c 'set PROBE_SN SERIAL' -f read.cfg > new.log 2>&1
python3 report.py new.log
```
