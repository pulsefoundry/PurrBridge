# Pico 2 · CMSIS-DAP

R1B 上电后调试使用 [Raspberry Pi Debugprobe v2.3.1](https://github.com/raspberrypi/debugprobe/tree/debugprobe-v2.3.1)。本仓库只含本项目的主机工具、OpenOCD 配置与可选线路诊断扩展。普通 SWD 采集不依赖扩展。

## 本次使用的配置

在已配置好 Pico SDK、Arm 工具链、picotool、CMake 和 Ninja 的环境中，按上游说明取得源码和子模块，在 Debugprobe 源码目录中构建 Pico 2 版。GP2 为 SWCLK，GP3 为 SWDIO，GP1 留空。

```sh
cmake -S . -B build-ram -G Ninja -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
  -DPICO_BOARD=pico2 -DDEBUG_ON_PICO=ON -DPICO_NO_FLASH=1
cmake --build build-ram
```

实测使用仅在 RAM 运行的探针。按住 BOOTSEL 连接 Pico 2，先用 picotool 确认目标和镜像。只在唯一目标为 Pico 2 且 UF2 数据块全部指向其 SRAM 时才可执行 `picotool load -v -x build-ram/debugprobe_on_pico2.uf2`。启动后 BOOTSEL 磁盘退出，探针重新枚举。不要把其他开发板的镜像用于 Pico 2。

## 可选的接线诊断

usbinfo.c 仅发 CMSIS-DAP 的 DAP_Info，检查版本、SWD 能力、数据包大小。每轮三个查询。使用同一个 PROBE_SN 环境变量选择探针。

在上游工程根目录放置 sense.inc。在 CMSIS_DAP/CMSIS/DAP/Firmware/Source/DAP_vendor.c 的 DAP_ProcessVendorCommand 定义前添加 `#include "sense.inc"`，在 ID_DAP_Vendor1 分支执行 `num += sense_bus(response); break;`。重新构建后仅在使用扩展功能时运行 sense。

sense.c 仅可在该诊断固件运行且无其他 SWD 客户端时使用。临时设置 Pico 2 的 GP1、GP2、GP3 为输入，只在 GP2 和 GP3 上开关内部弱拉电阻。输出按位记录 GP1(RST)=1、GP2(CLK)=2、GP3(DIO)=4。每行先记录初始状态，再记录两路分别下下、上下、下上、上上的四个阶段。每段五个数依次为弱拉时、刚释放、约 5、50、1000 µs 后的采样值。接着正常使用 OpenOCD 即可。

R1B 上的 NRST 经 10 kΩ 上拉。STM32G431 复位后 PA14 通常下拉，PA13 上拉，详见 [ST 数据手册第 60 页](https://www.st.com/resource/en/datasheet/stm32g431cb.pdf#page=60)。三线连接时 GP1 没有接到电桥，忽略最低位。该法只能提供线索，不能代替断电通断测量。两个诊断主机工具都需要 libusb，编译示例为 `cc sense.c -o sense $(pkg-config --libs --cflags libusb-1.0)`。
