# 第四轮 B 实验记录

[结论与叠图](../analysis-two-taken.md)。每个 kmhv3 测点独立启动。同一裸机镜像分别跑默认、仅预测、仅 two-fetch、全开。预测侧同时开启 `pairtage.enabled` 和 `enableTwoTaken`。三个 ISA 使用同一 Python 布局生成器及 `AsmGen/DataFiles/two-taken-*.inc` 中的指令模板。

| 文件 | 内容 |
|---|---|
| [kmhv3.csv](kmhv3.csv) | 44 × 4 个 ROI。guest 周期、模拟周期、提交分支分类、置信度 0–10 直方图、入队、Fetch 跨块、run-ahead 跳过次数及 I-cache 请求。 |
| [edges.csv](edges.csv) | 小足迹 ROI 内每个实际提交的 B 测试分支、方向及误预测，指定 A→B 同拍入队、跨块和两者交集。 |
| [laps.csv](laps.csv) | 冷启动、保持目标、切换目标三组的逐圈记录，每圈 16 对。 |
| [controls.csv](controls.csv) | 8 个单项对照，用全开配置和原镜像，仅调整表容量或执行端口。 |
| [run.json](run.json) | gem5、AM 版本，二进制与每个镜像 SHA-256，所有布局、输入类型、圈数与配置覆盖项。 |
| [Zen 4 中位样本](zen4/measurements.csv) | 同布局、同圈数的 PMU user cycles，另存全部 [203 个有效样本](zen4/samples.csv)、[采前](zen4/cpu-idle.csv)及[每次运行期间](zen4/cpu-during.csv)的核占用和重试。 |
| [aarch64.csv](aarch64.csv) | 44 个内核的 arm64 Darwin 交叉汇编、Linux AArch64/QEMU 执行和校验和。M4 采用主 README 中的实机计时命令。 |

**分母。** `operations = 2 × pairs × laps`，即执行到的 A、B 测试分支总数。随机方向时也计执行后的 not-taken。计时包括循环控制、构造 call/ret 配对的辅助跳转、输入遍历及间接目标地址生成。布局用 `.org` 固定入口地址，RV64 内核关闭压缩与松弛，x86 条件分支附带 test。大足迹的 `pairs` 是静态对数；方向扫描使用 15 对，连续读周期为 1024 的共享数组，15 和 1024 互素，每个 B 都见到整个周期。两种平衡输入的 B taken 数相同。B 走 fall-through 就递增校验和并跳至下一组。切换目标的两个合法落点相距 4 B，校验和区分落点。

**指定边的计数。** 用链接后 `siteA*`、`siteB*` 和各指令宽度定位 A、B 的出口。在 stats reset/dump 的模拟 tick 区间选取提交的 BPTRACE，逐个核对 A 的实际目标及 B 访问数。再以 fsqId 连接含提交指令的 FETCHBLOCKTRACE。A、B 出口所在 FTQ 项必须相邻，且后者起点为 B。前者与后者的 enqTick 相同且后者有 isTwoTakenBlock 时计 `ab_enqueued`；后者有 isTwoFetchBlock 时计 `ab_crossed`。两者同时成立计 `ab_both`。若 B 体跨两个 FTQ 项，这一定义要求一次配对一直覆盖到 B 的出口。全局 `enqueued` 和 `crossed` 包含其他相邻块和推测路径。大足迹只记录全局 stats。所有点核对输出、窗口数、周期与校验和，以及提交的条件、间接跳转、call 和 return 数。

**复现。** 从 Microbenchmarks 根目录运行。工作目录保存 ELF、反汇编、各配置的 stats、config.ini 与小足迹 BP 数据库，预留约 2 GiB。脚本从 `--binary` 推导 gem5 源码根，也可以另传 `--gem5`。AM 必须使用本会话自己的 clone。

```sh
work=XSGem5/work/tt-repro
data=XSGem5/work/tt-export
python3 XSGem5/two_taken/sim.py --binary ~/codex-tasks/cnc-ubench-gem5/gem5/build/RISCV/gem5.fast --am ../nexus-am --out "$work" --jobs 8
python3 XSGem5/two_taken/collect.py "$work" --out "$data"
python3 XSGem5/two_taken/controls.py "$work" --out "$data/controls.csv"
python3 XSGem5/two_taken/check_arm.py --out "$data/aarch64.csv"
python3 XSGem5/two_taken/plot.py
```

Linux 真机先用 `mpstat -P ALL 1 10` 和 sysfs 的 `thread_siblings_list` 选择空闲物理核，然后用 `python3 XSGem5/two_taken/native.py --cpu N --out XSGem5/work/tt-zen4`。每轮先连续检查一秒占用，任一线程超过 2% 就等下一轮。每个绑核子进程再用 schedstat 和子进程 CPU 时间检查干扰。M4 使用相同预热、圈数和校验规则，周期由单调时钟与前后依赖加法链标定估算。两端叠图逐点核对预热、圈数、分母与校验和。[Mac 命令](../../README.md#第四轮-b--两个-taken-块的类型范围和准确度)
