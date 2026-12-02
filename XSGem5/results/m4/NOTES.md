# Mac mini M4 原生前端微基准

2026-12-02 UTC，Mac mini（Mac16,10，Apple M4），原生 AArch64、Apple Clang 21。使用仓库的 `first-pass.json` 和 interactive QoS。两轮默认 7 次重复、随后 21 次重复均有测点未通过校准门槛，最后用 `--repeats 43` 跑完一轮完整扫点。启动前连续三秒的全机 CPU 空闲率为 82.3%、81.0%、77.9%，采数期间未并行启动其他负载。沙箱限制了 CPU 型号查询，`run.json` 的型号取自本机 `system_profiler`。

## 标定与异常

- 有效样本的前后标定均值中位数为 **4.404 GHz**，全轮标定 P95 为 **4.416 GHz**，与约 4.4 GHz 的快频簇一致。筛选下限为 3.975 GHz，单样本前后频差上限为 5%。
- 共筛掉 **1,640 / 8,342（19.7%）**。其中 300 条仅低于频率下限，503 条仅前后频差超限，837 条同时触发两项。194 个测点各保留 24–40 / 43 条有效样本。
- 首次重复筛掉 166 / 194 条。后续各次的标定均值中位数在 4.348–4.410 GHz，未见持续下滑。零星低值由原始表保留，最低为 RAS 36 层第 21 次的后标定 0.398 GHz。计数依赖墙钟与加法链，低值可由调度中断、迁核或变频造成，无法单独归因。16 PC、长度 4,096 的 shuffled 点 MAD 约为中位数的 23%，该点波动偏大。

## 三方对比

- **BTB**。16 B 无条件链上，M4 从 192 点的 0.51 升至 256 点的 1.27 cycles/branch；kmhv3 在 128→192 点从 1.01 升至 2.00，Zen 4 在 2,048→4,096 点从 1.04 升至 1.61。M4 在 4 B 和 64 B 无条件链上的首个明显拐点分别落在 1,024→2,048 与 32→64 点。间距、取指布局和 I-cache 均会影响拐点，且 AArch64 的 4 B 跳转目标为下一条指令。
- **RAS**。M4 在 17→18 层从 2.06 小幅升至 2.27 cycles/pair，48→64 层从 3.63 跳至 20.74；kmhv3 在 16→18 层从 2.07 升至 3.84，Zen 4 在 32→36 层从 4.04 升至 5.90。这些深度反映该调用链的计时拐点，M4 未采集 return miss 计数。
- **Pattern**。16 个静态 PC 时，M4 的 shuffled − alternating 差值在每 PC 长度 2,048→4,096 从 0.62 跳至 4.13 cycles/branch，Zen 4 同区间从 0.20 升至 4.57，kmhv3 在 512→1,024 已从 0.47 升至 2.93。M4 的拐点来自计时，实际误预测率未知。
- **恢复代价**。16 PC × 8,192 时，shuffled 相对 alternating 每测试分支多用 8.39（M4）、12.22（Zen 4）、10.76（kmhv3）cycles。按额外误预测计数归一化，Zen 4 为 26.44、kmhv3 为 25.14 cycles/miss，M4 只有计时数据。

[逐次采样](samples.csv) · [有效样本中位点](measurements.csv) · [运行元数据](run.json)

[BTB](../comparison-3way/btb.svg) · [RAS](../comparison-3way/ras.svg) · [Pattern](../comparison-3way/pattern.svg) · [恢复代价](../comparison-3way/recovery.svg) · [恢复差值 CSV](../comparison-3way/recovery.csv)
