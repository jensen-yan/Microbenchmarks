# XiangShan Kunminghu v3 前端微基准对比（kmhv3 vs Zen 4 vs Apple M4）

本目录基于 Chips and Cheese 的 [AsmGen](../AsmGen/) 移植并校正了 RISC-V 前端微基准，在 **kmhv3（XS GEM5 默认配置）**、**AMD Zen 4（EPYC 9684X）** 与 **Apple M4** 三台平台上完成了第四轮完整扫描（每机 261 点：BTB 96、Pattern 81、Indirect 67、RAS 17）及 Two-taken 专题测试。

> **口径提示**：
> - **kmhv3**：XS GEM5 默认配置（S1 `uBTB 32` + `AheadBTB 1K/4-way` + `MicroTAGE`；S2 `MBTB 8K` + `主 TAGE 8×4K`；S3 `MGSC` + `ITTAGE 2K` + `RAS 16+32`），计时来自 guest `rdcycle`，误预测统计提交条件/返回/间接分支。
> - **Zen 4**：安静物理核 + 空闲 SMT 同胞，每点独立进程重复 7 次取中位数（pattern 额外做了 31 次复核），使用用户态 pinned PMU。
> - **Apple M4**：仅做前后校频的墙钟周期估算（每点 43 次重复筛选），**无硬件误预测计数**，且独立预热只测到 192 圈；仅作周期趋势参照。
> - 第四轮已修正旧 RV64 循环下标的 3 拍乘法依赖（1 PC × 长度 8 从 5.24 降到 3.15 拍，与 Zen 4 3.01 / M4 3.01 基本拉平），并补齐独立加倍预热，因此历史轮次中“短序列多 2 拍”和“TAGE 容量小 4 倍”两个测试偏差已消除。

---

## 核心结论速览

| 维度 | kmhv3（GEM5 默认） | Zen 4（EPYC 9684X） | Apple M4（估频计时） | 核心差异判断 |
| --- | --- | --- | --- | --- |
| **BTB 快速层（16B 链 1 拍范围）** | **128** 分支（192 起掉到 2.00 拍） | **2,048** 分支（1.04 拍） | **192** 分支维持 **0.50 拍**（2-taken） | **明显短板**：AheadBTB 索引在 16B 等间距下仅用到 32/256 组，浪费 7/8 空间 |
| **BTB 大容量层（16B / 64B）** | 16B 有效 **8K**；64B 折半为 **4K** | 约 **8K**（16B 在 8K→12K 溢出） | 16B 至 **32K** 仍仅 2.6–3.0 拍 | 大 BTB 容量与 **Zen 4 持平**、小于 M4；溢出后无条件跳转 5 拍优于 Zen 4 的 12 拍（predecode 更快），条件分支均约 16–19 拍 |
| **方向预测（TAGE 长序列）** | `16×2048` 384 圈达 0.03%；`1×8192` / `4×4096` 1536 圈仍剩 **9.3% / 6.4%** | `1×8192` / `4×4096` 12–192 圈稳在 **0.017%**；多 PC 点独立启动有波动 | `16×2048→4096` 额外周期 0.38→4.42 | **真实短板**：不是固定倍数容量差，而是长序列上**学习收敛极慢 + 有限表冲突** |
| **误预测恢复成本** | **25.27** 拍/额外错误（`16×8192`） | **26.75** 拍/额外错误（`16×8192`） | 无 PMU 计数 | **基本持平**，不算短板 |
| **RAS 返回栈深度** | **16 层**（2.07 拍）；17 层起每圈必错 | **32 层**（4.04 拍）；36 层起变慢 | 18 层略慢（2.27 拍），**48→64 层**才大幅掉速 | **明显短板**：committed stack 仅 16 项（浅层更快源于 RV64 显式保存 `ra`） |
| **间接分支（ITTAGE）** | 单站短历史 **4.64 拍**；多站 `16×64` **12.23 拍**（36.9% 错） | 单站短历史 15.01 拍；`16×64` **4.64 拍** | 单站短历史 **3.05 拍**；`16×64` **4.45 拍** | **明显短板**：2048 项直接映射 + 最大历史 32，在 `sites × targets ≈ 1024` 处冲突爆发 |
| **Two-taken（实验特性）** | 双开 PairTAGE + two-fetch 可达 **0.52–0.57 拍** | 全组合均约 **1.02–1.04 拍** | cond/jump 组合 **0.53 拍** | 条件/直接跳转链可追平 M4 峰值，但纯 `jal`/间接跳转受后端单 `IntJp` 口限制，且限 64B 取指窗 |

详细数据与单轮完整归因见：[第四轮完整分析](results/analysis-round4.md) · [Two-taken 专题分析](results/analysis-two-taken.md) · [第三轮消融分析](results/analysis-round3.md)

---

## 1. BTB：Taken 吞吐与容量层级

![BTB 三方对比：无条件与条件链在 4B / 16B / 64B 间距下的周期表现](results/round4/comparison-3way/btb.svg)

| 16B 无条件链（cycles/branch） | 128 点 | 192 点 | 256 点 | 2,048 点 | 4,096 点 | 8,192 点 | 12,288 点 | 16,384 点 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **kmhv3** | **1.01** | **2.00** | 2.00 | 2.00 | 2.00 | **2.50** | **5.00** | 5.00 |
| **Zen 4** | 1.01 | 1.01 | 1.01 | **1.04** | 1.61 | **2.16** | **9.49** | 12.00 |
| **Apple M4** | **0.50** | **0.50** | 1.25 | 2.12 | 2.12 | 2.12 | 2.13 | 3.55 |

| 16B 条件链（cycles/branch） | 128 点 | 192 点 | 2,048 点 | 4,096 点 | 8,192 点 | 12,288 点 | 16,384 点 | 32,768 点 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **kmhv3** | **1.00** | **2.00** | 2.00 | 2.00 | **2.50** | **16.00** | 16.00 | 16.00 |
| **Zen 4** | 1.01 | 1.01 | 1.05 | 1.58 | **2.28** | **14.74** | 18.85 | 18.86 |
| **Apple M4** | 0.70 | 0.72 | 1.16 | 2.35 | 2.42 | 2.42 | 2.53 | 2.61 |

**差异解读**：
- **S1 快速层差距约 16 倍（AheadBTB 组冲突）**：16B 间距链上，kmhv3 在 `128→192` 从 1.01 拍跳到 2.00 拍，而 Zen 4 到 2,048 点仍维持 1.04 拍。原因是 AheadBTB（1,024 项 / 4-way / 256 sets）按 `PC >> 1` 取低 8 位作索引并异或 4 位方向历史；16B 步长只踩到 32 个 set（`32 × 4 = 128` 项），连续 taken 时方向历史低位为常量无法打散，导致 S1 频繁 miss、退回 S2 MBTB 产生每分支 1 拍 override 气泡。64B 间距同理在 `32→64` 掉到 2 拍。
- **S2 大容量层与 Zen 4 持平（8K 级），小于 M4**：MBTB 按 64B 右移索引（双 SRAM 各 `1024 sets × 4 ways`），16B 链可均匀用满全部 **8,192 项**，与 Zen 4（同样在 `8,192→12,288` 溢出）处于同一档；但在 **64B 等间距链**下因固定命中单个 SRAM，MBTB 有效容量折半为 **4,096 项**（64B 条件链 `4,096→8,192` 从 5.00 跳到 16.00 拍）。M4 在 16B 条件链上直至 32,768 点仍仅 2.61 拍，末级覆盖明显更大。
- **大足迹反转需分分支类型看**：超出 8K BTB 后，16B **无条件**链 kmhv3 稳在 **5.00 拍**（前端 predecode 即可重定向），显著优于 Zen 4 的 12.00 拍；但 16B **条件**链 BTB miss 需等执行端重定向，kmhv3 掉到 **16.00 拍**，与 Zen 4（14.7–18.9 拍）接近。
- **4B 间距备注**：AArch64 指令宽 4B，4B 间距目标恰为下一条指令；kmhv3 的 4B 链在 96 点起受同一 32B 块超过 4 条分支（MBTB 4-way）影响而陡升，跨平台对比以 **16B** 为主。

---

## 2. 方向预测（TAGE）：长序列学习速度与预热收敛

![方向预测主扫描三方对比（96 圈统一预算）](results/round4/comparison-3way/pattern.svg)

主扫描（每点至少预热 96 圈）显示，第三轮出现的 `16 PC × 1,024` 拐点已消失（额外误预测降至 0.061%）。为区分“容量上限”与“训练未收敛”，对 7 个代表点做了独立进程的加倍预热实验：

![独立加倍预热收敛曲线（kmhv3 / Zen 4 / M4）](results/round4/warmup.svg)

| 测点（静态 PC × 每 PC 周期） | kmhv3 12 圈 | kmhv3 96 圈 | kmhv3 384 圈 | kmhv3 1,536 圈 | Zen 4 独立加倍末档（停档圈数） |
| --- | ---: | ---: | ---: | ---: | --- |
| `4 PC × 2,048` | 2.351% | 0.143% | —（192 圈平稳 0.148%） | — | 1.639%（1,536 圈） |
| `16 PC × 1,024` | 7.992% | **0.017%** | —（192 圈平稳 0.017%） | — | 4.379%（1,536 圈，未收敛） |
| `16 PC × 2,048` | 23.463% | 10.491% | **0.033%** | **0.026%** | 7.429%（1,536 圈，未收敛） |
| `1 PC × 8,192` | 14.369% | 13.120% | 11.064% | **9.300%**（仍在降） | **0.017%**（96 圈平稳，12 圈即 0.012%） |
| `4 PC × 4,096` | 14.020% | 9.711% | 8.022% | **6.358%**（仍在降） | **0.017%**（192 圈平稳，48 圈即 0.038%） |
| `16 PC × 4,096` | — | 26.210% | —（192 圈 23.522%） | — | 主扫描 31 次复核 P10–P90 为 0.27%–29.04% |

![Zen 4 31 次独立复核的 pattern 误预测分布](results/round4/pattern-spread.svg)

**差异解读**：
- **“容量小 4 倍”不成立**：`16 PC × 1,024` 在 48 圈即降到 0.031%，`16 PC × 2,048` 在 384 圈降到 0.033%（1,536 圈 0.026%），说明中等规模只是训练预算不足，并未到容量顶。
- **长序列学习收敛显著慢于 Zen 4**：在 `1 PC × 8,192` 与 `4 PC × 4,096` 上，Zen 4 在 12–48 圈就几乎学会、96–192 圈稳在 0.017%，而 kmhv3 跑满 1,536 圈仍有 **9.30% / 6.36%** 误预测且仍在缓慢下降。结合第三轮消融（同历史长度 397 的 `UpperBound` 仅 0.01%、主 TAGE 组数 ×4 后错误率大幅下降），可确认瓶颈不在历史长度上限，而在**有限表冲突与学习/替换收敛效率**。
- **Zen 4 多 PC 点存在显著波动**：空闲核 31 次复核显示，Zen 4 在 `16 PC × 4,096` 上 P10–P90 横跨 0.27%–29.04%，且独立启动的 `16 PC × 1,024 / 2,048` 跑满 1,536 圈仍留有 4.4%–7.4% 误预测（此时 kmhv3 反而更稳）。因此不能用 Zen 4 的单个多 PC 点去算固定倍数差。

---

## 3. 误预测恢复成本

![误预测恢复成本三方对比：上排为打乱相对交替的额外周期，下排为单次额外误预测代价](results/round4/comparison-3way/recovery.svg)

**差异解读**：
- 在共同高误预测点 `16 PC × 8,192`（额外误预测率 kmhv3 43.14% vs Zen 4 44.37%），单位误预测代价分别为 **kmhv3 25.27 拍** 与 **Zen 4 26.75 拍**，两者基本持平，**后端恢复延迟不是 kmhv3 的短板**。
- 该指标由配对的 `shuffled − alternating` 周期差除以额外误预测数得到（额外误预测 ≥ 10% 才计算），包含了该负载暴露的访存和流水线排空成本，口径不同于硬件手册中的最小重定向延迟。M4 仅参与上排额外周期对比。

---

## 4. RAS：函数调用返回栈

![RAS 返回栈三方对比：不同嵌套深度下的 cycles/(call+ret) 与返回误预测率](results/round4/comparison-3way/ras.svg)

| 嵌套深度 D（cycles/call+ret） | 1 | 8 | 16 | 17 | 18 | 24 | 32 | 36 | 48 | 64 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **kmhv3** | 3.00 | 2.13 | **2.07** | **3.71** | **5.06** | 10.09 | 13.63 | 14.75 | 17.09 | 18.83 |
| **Zen 4** | 5.01 | 4.13 | 4.07 | 4.06 | 4.06 | 4.05 | **4.04** | **5.90** | 9.68 | 12.51 |
| **Apple M4** | 3.00 | 2.12 | 2.06 | 2.06 | **2.27** | 2.76 | 3.47 | 3.44 | **3.65** | **20.60** |

**差异解读**：
- **深层明显偏小**：kmhv3 深度 16 时仅 1/32,769 次返回错（2.07 拍），但深度 17 立刻升到 **1,929/32,777 次错**（每圈约错 1 次，3.71 拍），深度 18 升到 5.06 拍。相比之下，Zen 4 稳撑到 **32 层**（36 层才升到 5.90 拍），M4 在 18 层仅轻微变慢、直到 **48→64 层**才大幅掉速。
- **结构原因**：kmhv3 的 `BTBRAS` 由 **16 项 committed stack** 和 **32 项 speculative inflight 队列**组成。inflight 队列只保存尚未提交的在途 call，无法把稳态深度扩成 16+32；一旦外层 call 提交并被回收，回落查 committed stack 就会触碰 16 项硬上限（这同时也解释了为什么深度 17 的触发对代码布局/提交节拍敏感）。
- **浅层基线差异**：16 层以内 kmhv3（2.07 拍）和 M4（2.06 拍）低于 Zen 4（4.07 拍），是因为 RV64/AArch64 非叶函数显式保存链接寄存器，而 x86 `call/ret` 隐式压栈/弹栈，并非 RAS 预测本身更快。

---

## 5. 间接分支（ITTAGE）：多站点容量与单站历史

![多站点固定轮换三方对比（每站 2 / 4 / 8 / 16 目标）](results/round4/comparison-3way/indirect-cyclic.svg)

![单站随机历史三方对比（2 目标与 4 目标）](results/round4/comparison-3way/indirect-history.svg)

| 场景（cycles/jump） | 测点 | kmhv3（间接错率） | Zen 4 | Apple M4 |
| --- | --- | ---: | ---: | ---: |
| **多站轮换** | 2 目标 × 1,024 站 | **13.96**（46.15%） | 4.28 | 3.90 |
| **多站轮换** | 4 目标 × 256 站 | **10.60**（29.69%） | 8.98 | 2.74 |
| **多站轮换** | 8 目标 × 128 站 | **13.28**（42.61%） | 7.75 | 3.62 |
| **多站轮换** | 16 目标 × 64 站 | **12.23**（36.88%） | **4.64** | **4.45** |
| **单站随机** | 4 目标，长度 8 | **4.64**（0.01%） | 15.01 | 3.05 |
| **单站随机** | 4 目标，长度 64 | **6.29**（7.86%） | 21.52 | 4.27 |
| **单站随机** | 4 目标，长度 512 | **16.86**（54.08%） | 20.06 | **4.49** |
| **单站随机** | 4 目标，长度 8,192 | 21.48（75.28%） | 20.28 | 18.91 |

**差异解读**：
- **多站多目标明显落后**：固定轮换时，kmhv3 每站 2/4/8/16 目标首次超过 10% 误预测的站点数分别是 **1,024 / 256 / 128 / 64**（总状态数均落在 **1,024~2,048** 区间）。对应源码 `BTBITTAGE` 为 5 张 **1-way 直接映射**表（`[256, 256, 512, 512, 512]` = **2,048 项**，9-bit tag），在总目标状态接近 1,024 时直接映射冲突迅速爆发。
- **单站短历史快于 Zen 4，但最长历史受限**：单站 4 目标长度 8/64 时 kmhv3 显著快于 Zen 4；但由于 `BTBITTAGE` 历史长度仅 `[4, 8, 13, 16, 32]`（最长 **32**），到长度 512 时已全面失准（54.1% 错），而 M4 在长度 512 仍仅 4.49 拍。

---

## 6. Two-taken 专题（第四轮 B）：双取指块配对能力

![Two-taken 不同分支类型组合三方对比](results/two-taken/comparison-3way/types.png)

![Two-taken 取指间距、容量、随机方向与训练曲线](results/two-taken/comparison-3way/range-accuracy.png)

| A → B 组合（16 对，cycles/测试分支） | kmhv3 默认 | kmhv3 双开（PairTAGE + two-fetch） | kmhv3 双开 + 双 `IntJp` 口 | Zen 4 | Apple M4 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 条件 → 条件 | 1.033 | **0.565**（64 对达 **0.522**） | 0.565 | 1.039 | 0.842 |
| 条件 → `jal` / `jal` → 条件 | 1.033 | **0.565** | 0.565 | 1.039 | **0.532** |
| `jal` → `jal` | 1.033 | 1.032 | **0.565** | 1.039 | **0.533** |
| 条件 ↔ 间接跳转 | 1.033 | 1.032 | **0.533** | 1.039–1.072 | 0.962–0.965 |
| `call` → `ret` | 1.533 | 1.532 | — | 2.039 | **1.033** |

**差异解读**：
- **前端两端必须同时打开**：仅开 `PairTAGE + enableTwoTaken` 会被 FTQ 超前上限（4 块）限流，必须配合 `enableTwoFetch` 才能把条件/直接混合链降到 **0.52–0.57 拍**（明显快于 Zen 4 的 1.04 拍，接近 M4 的 0.53 拍）。
- **后端端口与取指窗约束**：纯 `jal` 与间接跳转组合即使前端已配对，仍卡在后端只有 1 个 `IntJp` 执行口（将 1 个 `IntBr` 换为 `IntJp` 后即降到 0.53–0.57 拍）；跨块要求 B 在前方且 `B.predEndPC − A.startPC ≤ 64`（实测前向 16B 跨块 100%，≥32B 或后向为 0）。

---

## 附录：指标口径、复现命令与目录索引

### 指标与分母

| 套件 | 横轴 | 纵轴与分母说明 |
| --- | --- | --- |
| **BTB** | 静态分支点数（4B / 16B / 64B 间距） | 每圈 N−1 个前向 taken 加 1 个回边，周期除以 `N × 圈数`；平台倒数即有效 taken 吞吐 |
| **Pattern** | 每个静态 PC 的重复序列长度（1 / 4 / 16 PC） | 打乱 50% taken 序列的 `cycles / 测试分支`，含数组寻址与下标回绕开销 |
| **Recovery** | 同 Pattern | `(shuffled − alternating)` 的周期差除以额外误预测数（额外误预测 ≥ 10% 才计算） |
| **RAS** | 嵌套深度 D | 每圈 D 次嵌套 call/ret，周期除以 `D × 圈数`（含链接寄存器保存/栈操作与外层循环） |
| **Indirect** | 站点数（固定轮换）或周期长度（单站随机） | 每站 1 次间接跳转 + 16B 落点槽，周期除以跳转次数 |

<details>
<summary>点击展开：第四轮复现与重画命令（kmhv3 / Linux Zen 4 / macOS M4）</summary>

#### 1. 依赖与构建
依赖 .NET 8 SDK、Python 3、GNU Make、`riscv64-linux-gnu-` 工具链和 Matplotlib；默认 `Microbenchmarks`、`gem5`、`nexus-am` 为三个并列目录。

```sh
# 编译 XS GEM5（在 gem5 worktree 中）
scons build/RISCV/gem5.fast --gold-linker -j16
```

#### 2. 第四轮 A 主扫描与独立预热（在 Microbenchmarks 根目录执行）
```sh
# kmhv3 主扫描（261 点）与独立预热
python3 XSGem5/run.py --profile XSGem5/round4.json --jobs 8 --out XSGem5/work/round4-full
python3 XSGem5/warmup.py --gem5 ../gem5 --jobs 8 --out XSGem5/work/round4-warm
# 对仍在学习的点追加 384/768 圈，或手动指定圈数
python3 XSGem5/warmup.py --gem5 ../gem5 --jobs 8 --extended --out XSGem5/work/round4-warm-ext
python3 XSGem5/warmup.py --gem5 ../gem5 --jobs 8 --points 1x8192 4x4096 --laps 768 1536 --out XSGem5/work/round4-warm-1536

# Linux 真机（先用 mpstat -P ALL 1 12 选空闲物理核与 SMT 同胞）
python3 XSGem5/run_native.py --profile XSGem5/round4.json --cpu 71 --quiet-log XSGem5/work/round4-zen4/quiet.log --out XSGem5/work/round4-zen4

# Apple M4（空闲状态、原生 arm64 Python + Xcode CLT；若遇 Unstable calibration 可加 --repeats 43）
python3 XSGem5/run_native.py --profile XSGem5/round4.json --out XSGem5/work/round4-m4
python3 XSGem5/warmup.py --until-stable --out XSGem5/work/round4-m4-warm

# 重画三方 / 两机叠图
python3 XSGem5/compare.py XSGem5/results/round4/kmhv3 XSGem5/results/round4/zen4 XSGem5/results/round4/m4 --out XSGem5/results/round4/comparison-3way
python3 XSGem5/compare.py XSGem5/results/round4/kmhv3 XSGem5/results/round4/zen4 --out XSGem5/results/round4/comparison
```

#### 3. 第四轮 B：Two-taken 专题
```sh
# 真机 M4 / Linux 采数与重画三方图
python3 XSGem5/two_taken/native.py --out XSGem5/results/two-taken/m4
python3 XSGem5/two_taken/plot.py --m4 XSGem5/results/two-taken/m4 --out XSGem5/results/two-taken/comparison-3way
```

</details>

### 结果与报告目录索引
- **第四轮 A 完整分析与原始数据**：[analysis-round4.md](results/analysis-round4.md) · [kmhv3](results/round4/kmhv3/) · [Zen 4](results/round4/zen4/) · [M4](results/round4/m4/) · [独立预热](results/round4/warm/) · [Zen 4 31 次复核](results/round4/zen4-pattern31/)
- **第四轮 B Two-taken 专题**：[analysis-two-taken.md](results/analysis-two-taken.md) · [数据与口径](results/two-taken/README.md)
- **历史轮次归档**：[第三轮归因分析](results/analysis-round3.md) · [历史 M4 参照图](results/round4/archived-m4/)
- **外部参照读物**：[Zen 6 (C&C)](https://chipsandcheese.com/p/amds-zen-6-family-feeding-the-beast) · [Oryon 3 (C&C)](https://chipsandcheese.com/p/qualcomms-oryon-3-reaches-the-top) · [SiFive P550 (C&C)](https://old.chipsandcheese.com/2025/01/26/inside-sifives-p550-microarchitecture/)
