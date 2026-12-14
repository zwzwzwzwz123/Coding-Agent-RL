# SWE-MILE 小模型复现交接

**更新时间 2026-12-15 03:04（北京时间）｜22872 扩展首遍运行中。前 12 组已独立复测。实例持续计费。**

同一台 RTX 6000D 的授权最晚到 2026-12-15 14:51。当前控制器和传输设到 14:44，模型进程由 timeout 保护到 14:45。用户自行关机，不代关机。GPU 长时间不需要立即通知用户。不能未经确认增加费用、换服务器或调用额外 API。未提供单价。仓库内不保存凭据。

## 最新进度

- 2026-12-15 03:04 前 12 题 72 条中有 19 次解决，3 道独立更新题、8 个全败组、1 个同奖全过组。实际训练 9,148 个 token，三个检查点均已取回，72 个终局和 77 个中间判分全部一致。53 条失败轨迹中 16 条从未编辑、35 条编辑后无任一目标测试进展，2 条曾部分修复或丢失成果。每组含更新约 112 秒，继续首遍，重试按冻结规则。

- 2026-12-15 02:44 scale-full 首两组 9/12 通过，两个独立更新题，共 4 个优化步。3,288 个实际训练 token 有 1,547 个收到非零回传，616 个受至少 5 步之后事件影响，最远 12 步。首轮损失复核误差小于 4.5e−9。step-001 全部 4 个文件已取回并验签。guided 开发侧 36 个终局及 472 轮分词复核一致，470 轮公开反馈逐字一致。其余 2 次为 more-itertools-892 的公开测试输出差异，退出码均为 0，保留首次重建摘要。

- 2026-12-15 02:41 02:40:38 在 fed56a2 启动 bash scripts/scale.sh first，日志 logs/scale-first.log。开发集 original、focused、guided 分别通过 4/36、2/36、6/36，按原定规则选 guided。训练种子 314159，学习率 5e−5，每臂 60 题、K=6、15 轮、768 输出、10,240 上下文，λ=0.2 与 0。每组两次优化，统一隐藏公开测试时间和对象地址。用 python3 scripts/scale_health.py 复核进度，首遍结束后根据耗时冻结共同重试数。

- 2026-12-15 02:36 已在正式训练前为主集 30/32 题和补充集 6/9 题分别验证了额外行为，36 项均通过原代码失败、参考通过、还原再失败。见 [测试摘要](results/scale-behavior/battery.json) 和 [协议](docs/scale-study.md)。结果只用于离线复核。

- 2026-12-15 02:32 focused 通过 2/36，公开测试 32/32 次成功启动，截断从原接口的 21 次降至 2 次。所有 36 个终局、466 轮分词已核验。公开反馈一次地址漂移已定位和复核，正式训练与评估统一屏蔽对象地址，见 [技术复盘](docs/engineering.md)。扩展环境 28 项测试通过。

- 2026-12-15 02:26 原接口 9 题结束，4/36 通过、19/36 留有编辑，59 次非法格式、21 次截断。36 个终局、494 轮分词及公开反馈已复核。focused 正在运行，随后自动运行 guided，日志 logs/dev-queue.log。等待按开发集指标选择工具，之后启动两臂首遍。在正式评估前独立编写额外行为测试，禁用于开发、选参或更新。

- 原研究在本地版本 `b111e26` 完成核验。1,072 条训练轨迹、880 条评估轨迹、697 个训练探测、17,211 轮分词、49 个检查点和 98 个优化步均已复核。22 题两种子最终策略相对基线 +2.84 个百分点，相对关闭回传 −0.57 个百分点，均不能证明稳定提升。见 [原研究结果](docs/original-results.md) 与 [完整核验](results/evidence/)。
- 扩展训练 60 题、开发 9 题、主留出 32 题、补充留出 9 题均基于独立三态验收，留出与训练、开发仓库隔离。单卡实测 10,240 上下文、768 单步输出、6 条并行时生成峰值 16.686 GiB，反向峰值 65.188 GiB，余量 17.861 GiB。见 [压力测试](results/scale-dev/memory-10240-768-6.json)。

## 接手操作

在本机 WSL Ubuntu 22.04 的项目根目录检查日志和锁。云端模型位于同一台已授权服务器的 `/root/autodl-tmp/mile`。运行时通过授权环境变量传入连接与截止时间，详见 [复现操作](docs/reproduce.md) 第 3、7、8 节。不要改写正在执行的 shell 文件。先确认旧进程退出、已确认的更新与远端策略一致，再使用原运行名恢复。不要覆盖历史记录。

```bash
export MILE_CACHE="$HOME/.local/share/swe-mile-scale"
export PYTHONPATH="$MILE_CACHE/tools-deps:$PWD/SWE-MILE"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
tail -n 2 logs/dev-queue.log logs/scale-*.log
flock -n runs/.paired.lock true && echo free || echo active
flock -n runs/.guided.lock true && echo free || echo active
git log -3 --oneline
```

扩展流程依次是 `bash scripts/dev_scale.sh`、`python3 scripts/scale_plan.py freeze`、本地提交配置、`bash scripts/scale.sh first`。用训练和开发侧证据确定共同重试预算。然后冻结重试顺序、训练重试、正式评估、步数对齐、可选补充评估。持续取回检查点、独立 PEFT 加载、分词与回放。最终执行 `bash scripts/verify_scale.sh`。不要把旧环境的依赖用于扩展实验。

## 证据与技术索引

| 文档 | 交接重点 |
|---|---|
| [原研究时间线](docs/legacy-log.md) | 原始设置、代码提交、运行时间和故障恢复 |
| [算法与实现](docs/method.md) | 官方复用边界、损失掩码、信用回传、真实编辑回归 |
| [技术复盘](docs/engineering.md) | 沙箱限制、随机漂移、计时噪声、格式失败、行号编辑、有效 LoRA 增量 |
| [原研究设计](docs/study.md) 与 [扩展设计](docs/scale-study.md) | 数据隔离、评估口径、同预算和更新数对齐 |
| [案例](docs/cases.md) | 指定测试与实际行为的差距，真实修复及退步 |
| [复现操作](docs/reproduce.md) | 环境、启动、恢复、导出和独立重测 |
| [面试备忘](docs/interview.md) | 从真实更新、信用翻转和故障恢复讲到消融结论的边界 |
