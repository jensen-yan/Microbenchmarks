# 间接分支 · kmhv3 与 Zen 4

**固定轮换时，kmhv3 在约 1,024 个站点与落点组合附近出现明显的容量压力。单站点重复随机序列时，kmhv3 在短周期上优于本次 Zen 4；序列拉长后，两者都难以预测下一个目标。** 共测 45 个站点数 × 目标数的组合，以及 22 个历史测点。纵轴均为整段内核周期除以实际间接跳转次数。[kmhv3 测量](kmhv3/measurements.csv) · [Zen 4 中位样本](zen4/measurements.csv)

### 静态站点数 × 每站点目标数

下表取 kmhv3 提交的间接跳转误预测率首次超过 10% 的**已测点**。固定目标对照在 1 到 1,024 个站点均为零误预测。每站点 4、8、16 目标时，三个拐点处的函数分别约 24、20、18 KiB，都小于模拟的 64 KiB L1I，三个 ROI 的 L1I demand misses 也均为零。

| 每站点目标数 | 首个过线站点数 | kmhv3 间接误预测率 | kmhv3 cycles/跳转 | 同点 Zen 4 cycles/跳转 |
| ---: | ---: | ---: | ---: | ---: |
| 2 | 1,024 | 37.55% | 12.32 | 4.31 |
| 4 | 256 | 22.54% | 9.27 | 9.09 |
| 8 | 128 | 41.50% | 13.06 | 9.04 |
| 16 | 64 | 38.13% | 12.47 | 4.77 |

Zen 4 的变化取决于站点布局。例如 2 目标时，128、256、512 个站点分别为 **11.37、2.16、15.07** cycles/跳转，曲线在这段来回变化。16 目标时则逐步上升，64 个站点为 4.77，到 512 个站点为 29.12。大足迹还会增加取指开销，本扫描不能单独反推 Zen 4 的 BTB 表项数。

![不同目标数下的静态间接站点扫描](indirect-cyclic.svg)

### 单站点重复随机序列

4 目标时，kmhv3 从长度 8 到 32 都约为 **5.28 cycles/跳转**，长度 64 升至 **9.07**，提交间接误预测率从长度 32 的 0.012% 升至 17.17%。Zen 4 在最短的长度 8 已达 **15.01**，长度 64 为 **21.62**。2 目标时，两台机器从长度 8 到 16 都变慢，kmhv3 从 **5.28 到 8.00**，Zen 4 从 **4.52 到 18.92**。这些边界对应这条确定的随机序列和这组机器码。

到长度 8,192，2 目标的周期为 **16.13 / 15.12**，4 目标为 **21.65 / 20.31**（kmhv3 / Zen 4）。这时错误数相对间接跳转数分别接近 50% 和 75%。kmhv3 使用提交的 `branchClassMisses::indirect_jump`；Zen 4 的 PMU `branch-misses` 包括循环等其他退休分支。

![同一间接站点重复随机序列的周期](indirect-history.svg)

### 与 kmhv3 配置对照

`kmhv3.py` 启用 UBTB、AheadBTB、MBTB 和 ITTAGE，并将 MBTB 与 ITTAGE 设为 Resolve 训练。七个镜像的 `config.ini` 中，所列预测器和 L1I 配置一致。MBTB 为 8,192 项、4 路，ITTAGE 的五张表分别有 **256、256、512、512、512 项**，tag 均为 9 位，历史长度为 **4、8、13、16、32**。索引使用取指块 PC 与折叠路径历史。同一站点访问多个目标时，不同历史上下文会竞争这些表项；序列长度 L 则以该站点的目标个数计量，和配置中的历史长度单位不同。[实跑配置摘录](kmhv3/config-extract.json) · [kmhv3.py](https://github.com/OpenXiangShan/GEM5/blob/87f1bc59026ce74191116d75b963b80ba7d8bec1/configs/example/kmhv3.py#L147-L166)

4 目标从 128 增至 256 个站点时，ITTAGE 成功分配次数从 **4 到 6,549**，分配失败从 **0 到 835**，两点都测了 32,768 次间接跳转。这给容量压力提供了独立于周期的证据。五表合计 2,048 项，站点数乘以目标数仍只是测试的工作集大小；索引冲突、历史上下文复用和替换都会改变可用容量。[各 ROI 的 ITTAGE 与 I-cache 计数](kmhv3/diagnostics.csv)

### Zen 4 的复测条件

node037 的 EPYC 9684X 固定 CPU 22，每轮每点取七个独立进程实测周期的中位样本。图使用第三轮，带同时采集的 CPU 占用记录。采前连续 120 秒 CPU 22 的 idle 比例均为零，采集中 SMT 同胞 CPU 214 的七个一秒窗口均为 100% idle。PMU 只计本线程用户态周期。以图中数据为分母，第二轮和第三轮的逐点绝对相对差中位数为 **0.13%**，首轮和第三轮为 **28.95%**。因此这组 Zen 4 绝对周期应连同节点负载和复测差异一起使用。[三轮对照](zen4-repeats.csv) · [第三轮全部 469 个样本](zen4/samples.csv) · [CPU 采样](zen4/cpu-idle.csv) · [时钟对照](zen4/clock-check.csv)

## 测的是什么

容量扫描每圈顺序访问 S 个静态跳转站点。每个站点拥有 T 个独立落点，第 i 圈的站点 s 选择 `(i+s) % T`，经过 T 圈回到原相位。T=1 是固定目标对照。历史扫描只保留一个静态站点，固定 T=2 或 4，把每个目标恰好出现 L/T 次的字节数组用固定种子 124871 打乱，然后重复同一段 L 项序列。相邻落点均相距 16 B。一次目标选择执行一条 `jalr x0`、`jmp *reg` 或 `br`，落点记录自身编号后直接跳向下一个站点。

分母只计执行的间接跳转，周期包括读取输入、计算目标地址、写落点编号、直接跳转和循环控制。每点的预热和测量均覆盖完整周期，预算沿用第一轮的 16,384 / 32,768 次操作和至少 12 / 8 个完整周期。长序列或大足迹会超过操作数下限。[扫描配置](../../indirect.json)

计时后按执行顺序逐项核对实际落点，再检查每个站点的目标直方图。每个落点的次数须等于 `iters / targets`。结果保留实际跳转数、各桶的最小值与最大值，以及首个完整周期的顺序指纹。kmhv3 另核对提交计数 `branchClassCounts::indirect_jump`。RV64 与 amd64 链接后的每个函数也核过静态间接跳转数，表内给出从入口到返回的实际代码字节数。7 个 AArch64 系列均交叉汇编为 Mach-O，Linux ELF 在 QEMU 下按完整预算运行并核验 67 个点。[静态布局](layout.csv) · [AArch64 功能结果](aarch64-checks.csv)

## 复现

在仓库根目录执行，所有 `--out` 采数目录使用新路径。Linux 采数使用线程用户态 PMU。Mac 使用原生 arm64 Python 与 Xcode Command Line Tools，周期由单调时钟及测点前后的依赖加法链标定得到。

```sh
GEM5_DIR="$HOME/codex-tasks/cnc-ubench-gem5/gem5"
python3 XSGem5/run.py --gem5 "$GEM5_DIR" --binary "$GEM5_DIR/build/RISCV/gem5.fast" --am ../nexus-am --profile XSGem5/indirect.json --jobs 7 --out XSGem5/work/indirect-rv
python3 XSGem5/run_native.py --cpu 22 --profile XSGem5/indirect.json --out XSGem5/work/indirect-zen4

# Mac M4
python3 XSGem5/run_native.py --profile XSGem5/indirect.json --out XSGem5/results/indirect/m4

# 将完整 m4 目录带回后绘制三方叠图
python3 XSGem5/compare.py XSGem5/results/indirect/kmhv3 XSGem5/results/indirect/zen4 XSGem5/results/indirect/m4 --out XSGem5/work/indirect-three-way

# 交叉功能检查，需要 clang、Linux AArch64 静态交叉工具链和 qemu-aarch64
python3 XSGem5/verify_indirect_arm.py --out XSGem5/work/indirect-arm-checks.csv
```

删除绘图命令中的 M4 输入即可重画两机叠图。比较器核对参数、训练预算、操作数及周期指纹。QEMU 只用于验证 AArch64 执行路径，M4 曲线待实机采集。
