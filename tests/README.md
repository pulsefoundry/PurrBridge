# R1B 离线检查

在仓库根目录运行。需要支持 AddressSanitizer 和 UndefinedBehaviorSanitizer 的主机 C 编译器、Python 3.10+ 与 Node.js。默认不打开串口或调试器，不向设备发送命令。

~~~sh
tests/check.sh
python3 measurements/replay.py
~~~

- firmware.c 编译实际时序计算、解调、换挡和 PB2 协议代码，模拟采集回调，检查全部整数频点、波形码域、时序、异常包、故障锁定和换挡。无法替代实板模拟前端验证。
- replay_adc.py 把 159 对末帧文件送入 demod.c 和固件的原版 C 解调函数，比较两路相量、直流、极值及状态位。
- host.py 检查历史记录、回放文件可复现性、12 月 31 日的 67 帧、关断状态及错误处理。host.cjs 独立比较 JavaScript 与存档参考值，检查选择帧、序号、时钟一致性、串并联换算与 CSV 生成。
- terminal.py 检查终端仪表各页、主题预览和保存、渐变菜单、波形断点、ASCII 回退、打包版、回放与导出。使用本机伪终端模拟 CH340，在真实的串口收发代码上测试身份查询、关断、序号回绕、单次和连续采集、扫频、夹具测试、削顶告警及恢复、通信故障。测试替换了设备枚举入口，不访问实物。
- fixture.cjs 用归档的 288 帧短路、4 帧 G3 开路和 48 帧关断记录核对有符号残余、离散程度及异常拒绝条件。
- ui.cjs 通过 Playwright 使用本地模拟串口，检查 F1 到 F6 翻页、两种屏幕、历史帧选择、采集、停止、导出及五种窗口宽度。还会核对打开夹具窗口不会激励、逐帧握手、停止、错误中断及独立导出。可选安装 playwright-core 并将 CHROMIUM 环境变量指向本机 Chromium 可执行文件后运行 tests/check.sh。测试使用的合成信号不进入应用或实测存档。
- SerialCheck.swift 是独立的 Mac 实板关断测试，未包含在上述脚本中。仅在空端子、唯一的 CH340 确认为本板，且应用已释放串口时使用。需显式传入 --empty-baseline。仅检查身份、关断及一周期波形。

完整离线复算包含 159 个独立批次、1,662 帧。部分早期报告复用了同一批开路数据，逐文件比对计数包含这些重复行。

## Mac 菜单与显示检查

在 Mac 的图形登录会话里运行以下命令。测试在独立的偏好设置中切换两种屏幕，核对归档读数、未连接时夹具启动锁定、窗口最小尺寸和重新载入后的选择。测试窗口没有注册串口消息处理器。

~~~sh
tempdir="$(mktemp -d)"
host/mac/build.sh "$tempdir"
swiftc -parse-as-library -swift-version 5 -O host/mac/Link.swift host/mac/Panel.swift host/mac/DisplayMenu.swift tests/DisplayCheck.swift -o "$tempdir/DisplayCheck"
"$tempdir/DisplayCheck" "$tempdir/PurrBridge.app/Contents/Resources/web/index.html"
~~~
