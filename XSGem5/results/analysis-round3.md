# kmhv3 前端差距归因与 two-taken

**短 pattern 的约 5 拍主要花在 RV64 的循环下标递推。长 pattern 的拐点同时受 TAGE 表冲突和预热圈数影响。16 B taken 链的第一个台阶来自 AheadBTB 组冲突，MBTB 接手后平均每个分支多一拍。** 以下模拟量均来自同一版 kmhv3，真机数字沿用第二轮。[三机原图](comparison-3way/) · [模拟配置与计数器名](round3/run.json)

## 短 pattern 的 5 拍在哪里

1 PC、长度 8、shuffled 时，kmhv3 / Zen 4 / M4 分别是 **5.239 / 3.007 / 3.017 cycles/测试分支**。分母每圈只算一次，RV64 每圈还执行一次循环回边。32,768 圈共提交 65,536 个条件分支，合计仅 1 次误预测。最终预测来自 S1/S2/S3 的次数为 49,191 / 3 / 1，提交路径的 override 气泡合计 4 拍，Fetch 请求时缺 FTQ 项的计数为 0。打开双预测和双取指后仍为 5.24 拍。[pattern 测点](round3/pattern.csv)

RV64 在读下一个数组元素之前，要用上一圈的下标算出新下标。循环尾是 `addi t1,1 → slt s0,t1,a2 → mul t1,t1,s0`，比较结果为零时乘法把下标清零。两条整数操作各占 1 拍，乘法延迟为 3 拍。这条跨圈真依赖给出 5 拍下界，且 1 PC 时每圈只摊到一个测试分支。取 shuffled ROI 中连续 257 圈的提交指令，256 个相邻 `mul` 的 FU 间隔中，194 次为 5 拍，61 次为 6 拍，1 次为 7 拍。仅把两个 IntMult 单元的 `opLat` 从 3 改到 1，原镜像降到 **3.213**，条件误预测仍为 1。两次实验的分支排布、回边和取指对齐完全相同，2.026 拍的降幅与乘法缩短的 2 拍吻合。高于 5 拍下界的约 0.24 拍尚未逐项归因。Zen 4 的内核用 `inc/cmp/cmove`，AArch64 用 `add/cmp/csel` 完成回绕。真机实测的是整圈耗时。[RV64 汇编生成器](../../AsmGen/tests/BranchHistoryTest.cs) · [逐指令 trace，333 ticks/拍](round3/short-pattern-trace.csv) · [x86 汇编](../../AsmGen/DataFiles/frontend-amd64.inc) · [AArch64 汇编](../../AsmGen/DataFiles/frontend-aarch64.inc)

## 方向预测能学多长的 pattern

用 `(shuffled 的 condMiss − alternating 的 condMiss) / 测试分支数` 读曲线。2,048 时，1 PC 和 4 PC 已分别多错 **2.30% 和 6.46%**。若统一取 10% 为门槛，两者首次过线分别在 8,192 和 4,096。作对照，8,192 时 Zen 4 的 1 PC、4 PC 仅多错 0.01%、0.26%，M4 每分支额外耗时为 0.23、1.33 拍。16 PC 时 kmhv3 在 512→1,024 从 0.67% 升至 10.04%，Zen 4 到 2,048→4,096 才从 0.53% 升至 12.94%。M4 同区间每分支额外耗时从 0.62 升至 4.13 拍，M4 仅有计时。约四倍描述的是这组测试条件下的拐点。[三机计时与误预测](comparison-3way/recovery.csv)

| kmhv3 配置 | 1 PC × 2,048 | 4 PC × 2,048 | 16 PC × 1,024 |
|---|---:|---:|---:|
| 默认 | 2.30% | 6.46% | 10.04% |
| 主 TAGE 组数 ×4 | 0.59% | 0.95% | 0.83% |
| 相同历史长度，按完整上下文查表（upper bound） | 0.01% | 0.01% | <0.01% |
| 主 TAGE 改用方向历史 | 1.54% | 9.50% | 11.38% |
| 关闭 MGSC | 1.90% | 10.73% | 25.19% |

主 TAGE 有 **8 张表，每表 2,048 组 × 2 路，即 4,096 项**，历史长度依次为 4、9、17、29、56、109、211、397。一次 taken 把分支 PC 和目标的 15 位哈希混入路径历史。单线程默认用预测块起始 PC 右移 1 位与折叠路径历史异或得到 11 位组号，再混入 ASID。13 位 tag 混入更高 PC 位、两种宽度的历史折叠和块内分支位置。不同 PC 和历史可能落在同组，长历史表中的分配还要找到可替换的 way。16 PC × 1,024 的 shuffled 窗口中，扩表让找不到可替换 way 的表级尝试从 **17,059 降到 943**。保留历史长度、改用按分支 PC 和完整历史建键的可增长表后，这个点只剩 6 次条件误预测。由此能把差距定位到有限表的映射、替换和学习过程。两种商用核的内部表大小无法从这些曲线反推。[TAGE 源码](https://github.com/OpenXiangShan/GEM5/blob/87f1bc59026ce74191116d75b963b80ba7d8bec1/src/cpu/pred/btb/btb_tage.cc) · [完整历史对照实现](https://github.com/OpenXiangShan/GEM5/blob/87f1bc59026ce74191116d75b963b80ba7d8bec1/src/cpu/pred/btb/btb_tage_ub.cc)

预热也会移动拐点。独立启动、只执行指定 shuffled 点，所有热循环 PC 和数据地址与原镜像相同。16 PC × 1,024 在原配置下把预热从 12 个完整周期加到 48 个，同一个 131,072 分支测量窗口由 **9,613 错降到 50 错**。同样延长预热，4 PC × 4,096 的绝对 miss 比例只从 15.88% 降至 13.23%，大足迹下仍有明显损失。这组单点对照使用绝对 miss 数，整组顺序运行时还会继承前序测点的预测器状态。[预热对照及镜像摘要](round3/warm.csv)

![方向预测配置扫描与 10% 参考线](round3/pattern-capacity.svg)

## 哪一级能供给每拍一个 taken

| 生效组件 | 容量 | 首次给出预测的级 |
|---|---|---|
| uBTB | 32 项，全相联 | S1（`numDelay=0`） |
| AheadBTB | 1,024 项，256 组 × 4 路 | S1。提前一个预测块选组，当前块比 tag，命中时优先于 uBTB |
| MicroTAGE | 2 张 512 项直接映射表，历史 5、9 | S1 方向，使用 S3 训练 |
| MBTB / 主 TAGE | 8,192 项、双 SRAM 各 1,024 组 × 4 路 / 上述 8 表 | S2（`numDelay=1`），覆盖 S1 时插入 1 拍 |
| MGSC / ITTAGE / RAS | MGSC 启用全局、路径、后向、IMLI 与 bias 表。RAS 16 项、32 个在途项 | S3（`numDelay=2`） |

默认 BPU 为三级，预测宽度 64 B，`ftq_size=fsq_size=64`。该路径没有独立 loop predictor。MGSC 有循环相关历史，独立 MGSC 已启用，主 TAGE 自身的 `enableSC=false`。RAS 的返回误预测在深度 16、17、18 分别为 **1/32,769、6/32,777、1,827/32,779**。深度 18 共 1,821 圈，约每圈多错一个返回。[生效配置](round3/run.json) · [RAS 数据](round3/ras.csv)

16 B 等间距链中，AheadBTB 组号的 PC 部分每次加 8（PC 右移 1 位），256 组只走过 32 组，连续 taken 时传入的方向历史低位趋于固定，4 路对应约 **128 个热分支**。具体实现是顶层将方向历史 `s0History` 传给 AheadBTB，组号再混入该历史的低 4 位和 ASID 哈希。128→192 的条件链上，AheadBTB 的提交分支命中从 32,713 降到 **4**，有效项替换从 66 升到 **32,848**，S2 提供最终预测的次数从 67 升到 **32,845**。提交路径的 override 气泡从 56 拍升至 32,827 拍，约每个测试分支多花 1 拍。两个点的条件误预测均为 2，L1 I-cache 请求全部命中。只把 AheadBTB 扩到 4,096 项，512 点仍约 1 拍，1,024 点才到 2 拍。64 B 间距把 PC 组号的步长增到 32，默认表只覆盖约 8 组 × 4 路，无条件链实测也在 32→64 点从 1 拍升到 2 拍。关掉 AheadBTB 后，32 点仍约 1 拍，64 点已到 2 拍，与 uBTB 的 32 项吻合。M4 的 192→256、Zen 4 的 2K→4K 是同间距无条件链的计时拐点。4 B 条件链还受块内多分支干扰，大足迹另有 I-cache 影响。[AheadBTB 索引](https://github.com/OpenXiangShan/GEM5/blob/87f1bc59026ce74191116d75b963b80ba7d8bec1/src/cpu/pred/btb/abtb.hh) · [逐点 BTB stats](round3/btb.csv)

![AheadBTB 扩容和关闭对照](round3/ahead-btb.svg)

## Two-taken 的收益取决于 Fetch 和执行端

沿用 `kmhv3.py`，按 `idealkmhv3.py` 的方式设置 `branchPred.pairtage.enabled=True` 和 `branchPred.pairtage.enableTwoTaken=True`。另测 `cpu.enableTwoFetch=True`。前者让达到饱和置信度 10 的 PairTAGE 条目在首块无需 override 且 FTQ 有余量时同拍送出第二块。后者允许 Fetch 在目标匹配、前向范围不超过 64 B 时跨到下一个 FTQ 块。[BPU 入队逻辑](https://github.com/OpenXiangShan/GEM5/blob/87f1bc59026ce74191116d75b963b80ba7d8bec1/src/cpu/pred/btb/decoupled_bpred.cc) · [Fetch 跨块条件](https://github.com/OpenXiangShan/GEM5/blob/87f1bc59026ce74191116d75b963b80ba7d8bec1/src/cpu/o3/fetch.cc)

| 16 B 条件链，cycles/测试分支 | 128 点 | 192 点 | 256 点 |
|---|---:|---:|---:|
| 默认 | 1.00 | 2.00 | 2.00 |
| 仅 two-fetch | 1.00 | 2.00 | 2.00 |
| 仅 PairTAGE 预测，禁同拍第二块 | 1.00 | 1.06 | 1.19 |
| PairTAGE + two-taken | 1.00 | 1.00 | 1.05 |
| PairTAGE + two-taken + two-fetch | **0.50** | **0.57** | **0.94** |

16 B 条件链到 128 点，两端都开启后，第二块同拍入队 16,386 次，Fetch 跨块成功 16,393 次。只开预测一侧，两项分别是 15 和 0，另有 16,367 次因 FTQ 已领先超过 4 块而跳过。PairTAGE 本身也参与 S1 预测，这解释了 192 点仅启用 PairTAGE 就能降至 1.06 拍。

16 B **无条件**链即使双开，128 点也只到 0.99 拍。无条件跳转在原调度器仅有一个端口支持的 IntJp 单元上执行。在双开的基础上，把一个 IntBr 端口改为第二个 IntJp 端口，同镜像即达 0.50 拍。64 B 间距又受 Fetch 窗口限制，条件链 128 点双开只跨块成功 6 次。到 12,288 点，16 B 条件链三种主配置都约为 16 拍/分支，小足迹的翻倍收益到这里已消失。[六条 BTB 链逐点对照](round3/btb.csv)

![全尺寸、两种分支与三种间距的 two-taken 叠图](round3/btb-two-taken.svg)

使用 gem5 `87f1bc59`，已核对模拟器和十个基线镜像的 SHA-256。BTB 主叠图的三种配置均使用原镜像，覆盖两种分支、三种间距、每条曲线 16 个点。辅助消融只跑到能判别拐点的尺寸，部分镜像副本用等宽 NOP 跳过后续测点。保留点沿用原顺序，并对照原镜像已完成窗口的全部导出计数器。对应参数和镜像哈希均列在实验记录中。所有入图的扫描均核对 guest 完成标记、逐点校验和、动态分支数和 stats 窗口数。CSV 的计时取自 guest 的两次 `rdcycle`。在仓库根目录执行 `python3 XSGem5/results/round3/plot.py` 可重画三图。M4 的周期由耗时乘标定频率估算。[实验记录](round3/run.json) · [M4 标定记录](m4/NOTES.md)
