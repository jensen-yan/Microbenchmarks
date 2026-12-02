# AsmGen 前端微基准：XS GEM5 与真机

这里用 AsmGen 生成 RISC-V 热循环，把它们链接成 nexus-am 裸机镜像，用 `configs/example/kmhv3.py --raw-cpt` 启动。每种 BTB 间距和分支类型、每种 pattern 的静态分支数、整组 RAS 深度各用一个镜像。每个测点先执行同一个内核预热，再用 `rdcycle` 读周期差。UART 输出、输入生成和预热都在计时区间外。

## 第四轮 A · 默认配置和 M4 复测

第四轮主扫描用 `round4.json`，一次覆盖 pattern、BTB、RAS 和 indirect 共 261 点。方向预测每点至少预热 96 个完整周期。独立预热从 12 圈开始，在五个测点逐点加倍，每档从新进程开始并固定测量圈数和输入。[第四轮分析](results/analysis-round4.md) · [第四轮三方叠图](results/round4/comparison-3way/) · [M4 采集记录](results/round4/m4/NOTES.md)

在 M4 上复测时，从 fork 的 `xs-kmhv3-frontend` 仓库根目录运行。运行前关闭重负载应用，使用原生 arm64 Python、Xcode Command Line Tools 和尚不存在的输出目录。两次采集默认每点七次。若出现 `Unstable calibration`，保留失败档的 `samples.csv`，换用新的输出目录，并在对应采集命令加 `--repeats 43` 重试。独立预热失败档的原始样本在 `p<PC数>-l<周期长度>-w<预热圈数>/native/` 下。保留完整的 `m4` 和 `m4-warm` 目录。

```sh
git pull --rebase origin xs-kmhv3-frontend
python3 XSGem5/run_native.py --profile XSGem5/round4.json --out XSGem5/work/round4-rerun/m4
python3 XSGem5/warmup.py --until-stable --out XSGem5/work/round4-rerun/m4-warm
```

安装 Matplotlib 后，可用已提交的 CSV 重画三方叠图。如果要画刚复测的曲线，把第三个输入目录换成 `XSGem5/work/round4-rerun/m4`，并指定新的 `--out` 路径。

```sh
python3 XSGem5/compare.py XSGem5/results/round4/kmhv3 XSGem5/results/round4/zen4 XSGem5/results/round4/m4 --out XSGem5/results/round4/comparison-3way
```

以下命令重画只含 kmhv3 与 Zen 4 的六张叠图。历史 M4 的 BTB 与 RAS 叠图单列在 [archived-m4](results/round4/archived-m4/)。

```sh
python3 XSGem5/compare.py XSGem5/results/round4/kmhv3 XSGem5/results/round4/zen4 --out XSGem5/results/round4/comparison
```

Linux 采数时先用 `mpstat -P ALL 1 12` 选物理核及 SMT 同胞，使用 `run_native.py --cpu N --quiet-log 新日志路径` 记录每次独立进程窗口的两个逻辑核占用。kmhv3 使用 `python3 XSGem5/run.py --profile XSGem5/round4.json --jobs 8 --out XSGem5/work/round4-full`。独立预热对照使用 `python3 XSGem5/warmup.py --gem5 ../gem5 --jobs 8 --out XSGem5/work/round4-warm`。对仍在学习的三个点，在同一条预热命令中加 `--extended`、指定新目录，可加测 384、768 圈。独立实验生成 `convergence.csv`。比较最后两档相差一倍的预热量：每分支周期变化和两档的原生采样 MAD 均须小于等于 0.10 拍或末档周期的 2%（取较大值），有 PMU 时还要求错误率变化不超过 0.5 个百分点。Mac 命令中的 `--until-stable` 会逐点加倍，到至少 96 圈且连续两次加倍都平稳后停止，默认最多 1,536 圈，并保留上限处的判定。未通过的点可用 `--points 1x8192 4x4096 --laps 768 1536` 单独复测。对同机相同布局、不同预热档的汇总 CSV，使用 `python3 XSGem5/check_warmup.py 文件1 文件2 --out convergence.csv` 可合并判定；输入中各档应互不重复。主扫描的 96 圈提供统一预算，表中尚在学习的点用独立实验判读。以下早期轮次的目录与预算用于复现历史结果。

## 真机与跨平台叠图

[打开 kmhv3 与 Zen 4 的四张叠图](results/comparison/README.md) · [Zen 4 测量记录](results/zen4/)

**Mac mini M4** 用原生 arm64 Python 3 和 Xcode Command Line Tools 中的 `cc` 就能采数。汇编模板已在仓库中，AsmGen 和原生脚本使用相同模板。编译、计时和导出 CSV 均可离线进行。将机器置于空闲状态，从 fork 的 `xs-kmhv3-frontend` 分支根目录执行：

```sh
python3 XSGem5/run_native.py --profile XSGem5/first-pass.json --out XSGem5/work/m4-first-pass
```

**Linux x86-64 / AArch64** 需要 C 编译器、`taskset`，以及读取本线程用户态 `cycles`、`branch-misses` 的 perf 权限。选择空闲的物理核及 SMT 同胞。以下命令复用 node037 本轮的逻辑 CPU 22，结果写入新目录：

```sh
python3 XSGem5/run_native.py --profile XSGem5/first-pass.json --cpu 22 --out XSGem5/work/zen4-rerun
```

上面两条历史复现命令均指定第一轮的 JSON 配置，同一套代码计算预热和测量圈数、生成各 PC 的输入。每组编译一次，每次重复启动一个新进程，组内每点从一次预热进入一次测量，共重复 7 次。每个新输出目录里，`samples.csv` 保留逐次周期、校验和及计时字段，`measurements.csv` 选择周期排序居中的实测样本，同时保留其误预测数、有效重复数和离散度（MAD）。偶数个有效样本时取中间两个中周期较小的一次。`run.json` 记录机器、编译器、绑核方式、配置和源文件/二进制摘要。可用 `--profile`、`--only` 和 `--repeats` 调整实验。

在 Linux，两个 PMU 事件属于同一个 pinned group，只计当前线程用户态。程序预热后清零、启用事件组，内核返回时立即停计数，要求事件实际运行时间等于启用时间。周期包含计时边界内少量调用和返回开销。`elapsed_ns` 还包括控制计数器的系统调用。x86 每次进程启动时另外用长依赖加法链同时读 TSC、PMU 和单调时钟，三个原始读数在 `clock-check.csv` 中。

**M4 的 cycles 为估算值。** 程序为测量线程请求 `QOS_CLASS_USER_INTERACTIVE`，让系统优先安排性能核；macOS 仍负责调度。线程先执行长加法链升频，每个测点在内核预热前、计时后各做一次标定。每次标定执行 16,384 组、每组 128 条串行依赖的寄存器 `add`，按每条延迟 1 cycle，用加法数除以单调时钟的纳秒差估算 GHz。测量段耗时乘以前后两次 GHz 的均值即为曲线使用的周期。原始表保留 `elapsed_ns`、`ghz_before` 和 `ghz_after`。前后频率相差超过 5%，或任一低于整轮频率第 95 百分位的 90%，该次样本仅保留在原始表。每点须有过半样本通过才生成汇总。此筛选可发现明显降频，无法验证测量期间一直驻留 P 核。

**重画曲线** 需要 Matplotlib，可在任一机器执行。从 Mac 带回整个 `m4/` 结果目录，再把第三个目录追加到同一条命令。省略它即可复现本轮两机叠图：

```sh
python3 XSGem5/compare.py XSGem5/results/kmhv3 XSGem5/results/zen4 XSGem5/results/m4 --out XSGem5/work/three-way
```

叠图检查各机的扫点、分母、预热和计时圈数、pattern 校验和。BTB 两条前向短跳在 x86/RV64 上可相距 4 B 并跳过 2 B；AArch64 每条指令宽 4 B，同样间距时目标恰好是下一条指令。kmhv3 的 4 B 条件链还会受同一取指块内多个分支互相干扰，已在 BTB 图中标明。对读 taken 吞吐时可先看 16 B 一栏。RAS 比较每对 call/return 的周期，各 ISA 的返回地址保存开销也包含在内。

恢复图上排给出打乱输入相对交替输入每个测试分支多用的周期，三台机器都能测。下排按实测的额外误预测数归一化，沿用第一轮的 10% 门槛。kmhv3 记录提交的条件误预测；Linux 的通用 `branch-misses` 覆盖所有分支，pattern 热循环里是测试分支和回边，边界也有少量调用/返回。Mac 采数路径仅计时，因此只参与上排对比，下排及 CSV 的每次误预测成本留空。

## 复现

依赖 .NET 8 SDK、Python 3、GNU Make、`riscv64-linux-gnu-` 工具链和 Matplotlib。默认把 `Microbenchmarks`、`gem5`、`nexus-am` 作为三个并列目录。AM 的 make 会更新自己的构建缓存，请指定这个任务的独立 clone。运行器默认使用 `gem5/build/RISCV/gem5.fast`。已有同版本的二进制可用 `--binary` 指定。

在已配置 DRAMsim3 的 XS GEM5 worktree 中可用以下命令编译模拟器。

```sh
scons build/RISCV/gem5.fast --gold-linker -j16
```

从 Microbenchmarks 根目录运行。每次指定一个新的输出目录。编译镜像串行进行，`--jobs` 只控制并行模拟器数量，默认 1。

```sh
python3 XSGem5/run.py --profile XSGem5/smoke.json --out XSGem5/work/smoke
python3 XSGem5/run.py --profile XSGem5/first-pass.json --out XSGem5/work/round1 --jobs 2
python3 XSGem5/verify_layout.py XSGem5/work/round1
python3 XSGem5/plot.py XSGem5/work/round1/measurements.csv --out XSGem5/work/round1/figures
```

每个子目录保留 `kernels.S`、AM 的 ELF、反汇编 `build/frontend-riscv64-xs.txt`、`gem5.log` 和 `m5out/{stats.txt,config.ini}`。调整间距、足迹或调用深度之后，`verify_layout.py` 可逐条核对链接后 BTB 分支的指令、落点与回跳路径，并检查 RAS 的入口对齐和镜像与 AM 栈的位置。每个测点用 gem5 的 reset/dump stats 指令括住 `rdcycle` 区间。运行器使用 `--disable-difftest` 运行这些 gem5 专用指令，并通过 `--warmup-insts-no-switch=0 --maxinsts=0` 把预热边界和终止条件交给 guest。读取结果时逐一检查测点序号、guest 完成标记与统计区间数。BTB 条件链的动态条件分支数应等于总操作数，无条件链只应每圈执行一次条件分支。运行器逐点核对两条计数。退出时的最后一次统计 dump 单独跳过。`roi_cpu_cycles` 来自模拟器，可与 guest 的 `cycles` 交叉核对。

## 指标和分母

| 曲线 | 横轴 | 纵轴与读法 |
| --- | --- | --- |
| BTB | 静态分支点数，多条线表示 PC 间距（字节） | 每圈 N−1 个前向 taken 加一处循环控制。周期除以 N × 圈数。平台的倒数给出有效 taken 吞吐。尺寸增加时，BTB、取指块边界和 I-cache 都可能改变曲线。 |
| Pattern | 每个分支 PC 的重复序列长度，不同曲线使用不同数量的静态 PC | 每个 PC 读取自己的 32 位数组。画打乱序列的 cycles / 测试分支，以及相对全零输入的差值。分母只计测试分支。数组寻址、循环分支和下标回绕的执行时间也在周期内。 |
| 误预测恢复 | 同一组 pattern 长度和静态 PC 数 | 把独立打乱的 50% taken 序列与可预测的交替序列配对，两者执行同样多的条件自增。用周期差除以提交的条件误预测数之差，得到该负载下的有效 cycles / 额外误预测。 |
| RAS | 嵌套深度 D | 每圈进入 D 个不同的 callee 再逐层返回。周期除以 D × 圈数，覆盖 call、ret、非叶函数的栈存取和外层循环。并列给出 ROI 内实际 return miss 比例。 |

BTB 内核显式发出压缩的 `c.j` 或 `c.bnez a1`，`a1` 固定为 1。即使间距为 4 B，目标与顺序下一条指令也相隔 2 B。小足迹用条件分支直接回头，超出条件分支范围时用局部退出加直接 `jal zero`。超出 JAL 范围的链在跳过的填充区中每约 512 KiB 放一个直接回跳接力点。接力开销包含在每圈总周期里，分母仍取 N。4 B 间距没有放置长接力指令的空间，生成器会拒绝这种超长组合。RAS 每个 callee 入口按 128 B 对齐，填充位于前一函数返回之后。RV64 非叶函数显式保存和恢复 `ra`。

Pattern 使用固定种子，把每个 PC 的平衡 0/1 序列分别打乱，按完整周期重复。guest 同时核对内核返回的 1 的个数。恢复曲线使用 `system.cpu.branchPred.condMiss`，其中也包含循环分支。两组比较共用同一个热循环和数组地址，循环次数一致。只有额外误预测达到测试分支数的 10% 才画除法结果，所有差值都在 `pattern-pairs.csv` 中。这个指标包含错误预测被发现时仍暴露的访存、执行和重新取指开销。和硬件报告中的最短重定向延迟对读时需要保留这个区别。

## 加测

复制 JSON 配置即可调整间距、分支点数、PC 数、pattern 长度、RAS 深度、种子与预算。每点至少执行 `min_warm_laps` / `min_measure_laps` 个完整周期，小点自动增加圈数以达到 `warm_ops` / `measure_ops`。例如只测方向预测和恢复，可在运行命令中加 `--only pattern`。新内核在 `AsmGen/Program.cs` 的 `rv-kernels` 入口注册，复用 `XSGem5/run.py` 的串行构建、统计窗口和 CSV 采集。新增图形从同一份 CSV 派生。

## 和已发表结果对读

先匹配横轴（静态 PC 数、每 PC 的长度、字节间距或嵌套深度），再匹配纵轴（每分支、每次误预测或每对 call/ret）。硬件图若给出 ns，换算 cycles 需要该次测量的实际 GHz。保留原图与测试条件，避免把读图估计当作原始数据。

- Zen 6 的测试在 L1I 内可达 2 taken/cycle（0.5 cycles/branch），超出 L1I 后多数间距降到 1 taken/cycle。长随机 pattern 的平台约为 3–3.5 ns 额外时间/分支，对应本项目 pattern 右图的分母。[AMD’s Zen 6 Family: Feeding the Beast](https://chipsandcheese.com/p/amds-zen-6-family-feeding-the-beast)
- Oryon 3 的 P 核在约 2,048 个静态分支以内可维持 1 taken/cycle，文章所测间距都观察到了这个平台。其 RAS 到 50 层仍保持低开销。文中另报 13 个周期的误预测代价，与本项目配对负载的计时口径不同。[Qualcomm’s Oryon 3 Reaches the Top](https://chipsandcheese.com/p/qualcomms-oryon-3-reaches-the-top)
- P550 的快速 taken 区间约为 32 个静态分支，超过后只要代码仍在 32 KiB 内，约为 3 cycles/branch。它的 RAS 在超过 16 层后出现明显的 call/return 代价上升，可直接对照两张图的拐点。[Inside SiFive’s P550 Microarchitecture](https://old.chipsandcheese.com/2025/01/26/inside-sifives-p550-microarchitecture/)

[本轮 kmhv3 数据与曲线](results/kmhv3/README.md)

## 第三轮 B · 间接分支与 ITTAGE

[两组扫描、kmhv3 与 Zen 4 叠图及逐点校验](results/indirect/README.md)。在 Mac M4 上用原生 arm64 Python 和 Xcode Command Line Tools，从仓库根目录运行。脚本沿用上面的标定、QoS 和七次采样规则，输出目录须为新目录。

```sh
python3 XSGem5/run_native.py --profile XSGem5/indirect.json --out XSGem5/results/indirect/m4
python3 XSGem5/compare.py XSGem5/results/indirect/kmhv3 XSGem5/results/indirect/zen4 XSGem5/results/indirect/m4 --out XSGem5/work/indirect-three-way
```

## 第四轮 B · 两个 taken 块的类型、范围和准确度

[中文分析](results/analysis-two-taken.md) · [逐点数据、计数器和复现命令](results/two-taken/README.md)

在空闲的 **Mac M4** 上，从仓库根目录用原生 arm64 Python 3 和 Xcode Command Line Tools 执行第一条命令。第二条命令需要 Matplotlib，可带回结果后在 Linux 上执行。真机部分有 29 个测点，默认七次重复，输出目录须为新目录。

```sh
python3 XSGem5/two_taken/native.py --out XSGem5/results/two-taken/m4
python3 XSGem5/two_taken/plot.py --m4 XSGem5/results/two-taken/m4 --out XSGem5/work/two-taken-three-way
```
