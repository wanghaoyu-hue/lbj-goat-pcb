# 走线转角与阶梯清理

DRC 负责检查规则和连通性。另做一次几何检查，可以找到满足电气间距但仍绕远的走线。例如两个焊盘在对角线上，相邻的五段水平和竖直短线可能直接合并成一段 45° 斜线。

## 改前、改后用同一口径

先备份工程。用 Gateway 的 `source` 导出当前 PCB 的文档源，或者从专业版命令行调用 `eda.sys_FileManager.getDocumentSource()`，确认工程和文档 UUID 后保存 UTF-8 文本。源码和坐标明细保留在本机。

```sh
python scripts/gateway.py --window WINDOW_ID source --project PROJECT_UUID --doc PCB_UUID --out before.txt
python scripts/route_audit.py before.txt --out before-angles.json
python scripts/gateway.py --window WINDOW_ID source --project PROJECT_UUID --doc PCB_UUID --out after.txt
python scripts/route_audit.py after.txt --out after-angles.json --max-right 0 --max-sharp 0
```

脚本读取单张 PCB 的实时快照，按网络、层和精确端点连接有网络名的 LINE。遇到过孔中心、分支、线宽变化、锁定或组合的线段就断开统计。以行进方向计算转角，90° 允许 ±0.01° 的浮点误差，更大的转向计入 sharp。输出长度为所列线段的中心线总长度，重合段会重复计长。坐标单位为 mil。

`--max-right` 和 `--max-sharp` 是示例验收阈值，超限时退出码为 1。实际设计中保留有意的分支、阻抗过渡、特殊射频结构和器件扇出，逐个说明原因。另查未分割的 T 形接点、线段中途跨过的焊盘、同网重叠、不同宽度的连接、圆弧及多段线。这些几何关系不能仅靠端点计数判定。

## 布线流程

1. 走线前把焊盘、过孔、分支、测试点和线宽变化点固定。找出被走线穿过但没有同坐标端点的焊盘，在接触处拆分路径或设置必经区域。保留隔离区、差分对、等长要求、电源回路、采样点和散热设计。若用户要求原路径完全相同，只报告问题。
2. 在两固定点间先试直连，再试水平或竖直段与 45° 斜段的组合。能合并一串阶梯时优先整体替换。空间受限时缩短倒角。去掉重复和回折的线段后，将共用线段接成明确的分支。
3. `scripts/route_simplify.py` 的 `simplify(points, allowed, required=...)` 生成单条路径的候选坐标。调用方提供 `allowed(new, old)`，按当前层线宽的一半加上规则间距检查完整路径，覆盖板边、孔、禁布区、异网铜和已通过的其他候选。每次接受后更新障碍物。可用 `required=[((x, y), r)]` 保住额外焊盘的接触区域。输入复杂板的约束不完整时，保留原线并报告原因。
4. 写回前对比所有焊盘和过孔的连通分组，检查同网重复、交叉和悬空线。只写回核准的走线。不能为消除拐角缩线、降低规则或移动器件。
5. 重铺全部铜区、运行严格 DRC、比对原理图与 PCB 的每个引脚。保存后从编辑器及工程备份重新读取实际线段，复查转角。编辑器可能自动合并短线。再用本版 Gerber 和钻孔文件验证各层实际连通性，按[下单来源验收](order-verification.md)记录平台判定。
