# 连接、导入与排线

## 选择正确的客户端

1. 运行 `python scripts/gateway.py status`。脚本检查回环端口 49620–49629，要求 `/health` 的服务标识为 `easyeda-bridge`，再读取 `/eda-windows`。空数组表示没有发现桥；有端口而 `windows` 为空表示桥已经运行，但 EDA 客户端还没有接入。两种状态的处理不同。
2. 没有桥时，按官方仓库说明准备 Node.js 与依赖，在官方技能目录运行一次 `node scripts/bridge-server.mjs`。需要后台运行时用本机的后台进程机制。先复查健康端点，再考虑重启；已经有桥且只有客户端掉线时，保留该桥。系统登录自启动只在用户需要时配置，并先验证手工启动命令。
3. 没有窗口时，确认专业版已启动、Gateway 扩展已安装启用。若该版本必须通过扩展的“AI 连接”操作，告知用户手动完成一次，再轮询状态。多个窗口用 `python scripts/gateway.py --port 49620 --window WINDOW_ID context` 识别当前工程、板、原理图页、PCB 和团队。后续操作显式指定窗口，避免用户切换活动窗口后写错板。[官方 API skill 和桥接服务](https://github.com/easyeda/easyeda-api-skill) · [Gateway 扩展](https://jlc-ext.com/item/oshwhub/run-api-gateway)

## 导入一个独立工程

先列 ZIP 目录。KiCad 源包通常有 `.kicad_pcb`、`.kicad_sch`，有时还有 `.kicad_pro` 和本地库；Gerber、钻孔和飞针表属于制造输出。只有制造输出时可做 CAM 检查；需要可编辑设计时说明哪些位号、网络和原理图信息仍待重建。

确认用户指定的目标团队和新工程名，使用已核实的窗口。下例的 `TEAM_UUID` 等均替换为 `context` 返回值。导入只应执行一次。

```sh
python scripts/gateway.py --port 49620 --window WINDOW_ID import-new --team TEAM_UUID --name adapter-review source.zip
```

脚本把本地文件交给官方 `sys_FileManager.importProjectByProjectFile`，使用 `New Project` 并返回 UUID。也可传专业版归档 `.epro` 或 `.epro2`。客户端版本、KiCad 格式或工程体积可能影响支持情况。接口返回超时、空值或连接断开时先查询目标团队工程列表并按新名查找；若工程已存在，打开并核对内容。直接 KiCad 导入不受支持时，可用该版本随附的文件转换器把源包转成专业版副本，再按专业版类型导入。普通迁移保留其导入来源。团队写权限、项目创建对话或格式转换只能手动处理时，写明具体阻塞点。

打开返回的工程后读取 `context`。对含多块板的工程，按板名和 UUID 配对原理图与 PCB，检查符号、封装、板框及 PCB 网络。特别留意新版 KiCad 以名称保存的焊盘/线段网络：出现“线还在、电气网络却为空”时，先从 KiCad 基准网表定位转换问题。优先采用兼容版本的转换工具，在副本上处理。

## DRC、飞线和修复

```sh
python scripts/gateway.py --window WINDOW_ID netlist --project PROJECT_UUID --doc PAGE_UUID --kind sch --out sch.json
python scripts/gateway.py --window WINDOW_ID netlist --project PROJECT_UUID --doc PCB_UUID --kind pcb --out pcb.json
python scripts/compare_pins.py sch.json pcb.json
python scripts/gateway.py --window WINDOW_ID drc --project PROJECT_UUID --doc PCB_UUID --out drc-before.json
```

`drc` 调用严格模式 `eda.pcb_Drc.check(true,false,true)`，保留原始诊断数组。空数组退出 0，有诊断退出 1；连接、目标错误或不支持的返回结构按执行失败处理。分组版返回值要数每组的实际叶项，分别列出短路、间距、未布通等类别和位置。确认本板 DRC 配置启用了相应检查，不能将缺少类别解释为该项合格。

- **飞线**是尚待实铜连接的提示。先查看 `pcb_Document.getCalculatingRatlineStatus()`；状态表示是否启用计算，不能作为飞线数量。需要时用 `startCalculatingRatline()` 开启计算。即使显示层关掉，也要核验物理连接。
- 两端网络名不同，先排查原理图连接、封装针号、换面和同步。网络名一致仍有飞线时，查端点有没有落到本层焊盘或过孔中心、层间是否真的有金属化过孔、旧铺铜是否未重建或成了孤岛。找出具体断点，再按该网线宽和可用层补铜线。禁止以关闭检查、隐藏飞线或给孤立铜线改名代替布通。
- 保存修改，按实际铜区重铺，重新读取网表、严格 DRC 及制造文件。原理图和 PCB 网表一致只说明连接意图；要验证铜层，请按下一份参考中的物理连通性方法检查。[等价验证](native-rebuild.md)
- 每次修改后用最终保存的 PCB 执行[下单来源验收](order-verification.md)，记录下单助手的实际识别和所用入口。
- 如果工程之前有获准保留的规则例外，记录对象、规则与理由。报告列出修改前后数量，以及仍需检查的焊盘或网络。
