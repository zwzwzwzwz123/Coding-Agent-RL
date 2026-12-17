# SWE-MILE 单卡项目交接

## 2026-12-17 北京时间 · 第一阶段结项

正式版本 `pool-v2-1-verified-v1` 的数据筛选、双臂训练、冻结主评估及储备复评、回收和离线复核均已结束。读者可从 [README](README.md) 和[实验报告](docs/phase1-report.md)查看方法及证据。下方保留各时间点的进度和失败记录。涉及连接和个人路径的文字在公开版已脱敏，原样存档位于 `artifacts/phase1-closeout/HANDOFF.pre-release.md`。

| 事项 | 最终状态 |
| --- | --- |
| 数据与协议 | v2 父池 221 题 / 65 仓，v2.1 严格池 208 题 / 64 仓，正式共同清单 200 题，训练储备 8 题。[v2.1 锁](results/pool-v2/v2.1/lock.json)、[协议](results/pretrain-audit/v1/protocol.json)、[共同 split](configs/split-pool-v2-1.json)、[评估计划公开版](results/pool-v2-1-verified-v1/evaluation-plan.public.json) |
| 模型与消融 | `Qwen/Qwen3.5-4B`，revision `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a`。[Full](configs/pool-v2-1-full.json) λ=0.2，[Zero](configs/pool-v2-1-zero.json) λ=0，保留两者的即时过程奖励 |
| 正式训练 | 每臂 200 组 / 1,200 条，均为 39 个接受更新组、39 个独立更新题和 78 个优化器步。Full / Zero 分别使用 140,104 / 141,725 个更新响应 token，跨轮信用覆盖 53,435 / 0 个。[训练证据](results/pool-v2-1-verified-v1/training-report-final-20261217t1125/summary.json) |
| 主评估 | 基座 17/128，Full 29/128，Zero 25/128。Full − 基座 +9.38 个百分点，Full − Zero +3.13 个百分点，后者的任务配对 95% 区间为 [−4.69, +11.72]。[主评证据](results/pool-v2-1-verified-v1/main/summary.json) |
| 储备复评 | 基座 1/36，Full 3/36，Zero 5/36。Full − Zero −5.56 个百分点，区间 [−25.00, +11.11]。[储备证据](results/pool-v2-1-verified-v1/reserve/summary.json) |
| 结论 | 观察到两个训练臂在主评估的成功率提升。回传已作用到预定 token，独立修复收益仍待验证。每臂仅 19.5% 的训练题产生更新，成功探索和有效覆盖仍是瓶颈 |

**统计勘误。** 主评估 Full 的成功次数高于 Zero 的有 7 题，Zero 高于 Full 的有 5 题，20 题相同。旧条目将胜负数写反，原 JSON 的方向为 `zero_minus_full`，逐题表和冻结结果无需改动。

[数据工程](docs/data-engineering.md)记录了依赖挽回、双轮三态、题意与测试身份复核。[轨迹有效性](docs/rollout-validity.md)记录了异常隔离、可信子集 RLOO、token 分母及历史回放。正式留出评估的历史基座复用条件见[基座审计](docs/verified-baseline-audit.md)。A pilot 8 题中 7 题完成采样，2 题出现组成败差异。云端 8 题在原批仅做静态检查，6 题通过静态项，当时严格合格和采样均为 0。B 批早期停止时为 137/227 道有记录、4 道严格，后续本地复测使 B 批累计严格升至 15 道。以上是不同时间的统计，见[数据漏斗](docs/data-engineering.md#v21-data-funnel)。

**恢复与发布边界。** Git 跟踪代码、测试、依赖描述、题单与哈希、轻量证据和文档。[本地归档索引](results/pool-v2-1-verified-v1/archive-index.public.json)对应已有的 14,325 项全量清单。原始数据、筛选与证据原件、失败日志、`runs/` 轨迹、`artifacts/pool-v2-1-verified-v1-{full,zero}/step-001..039/` 两臂检查点及优化器、`models/Qwen3.5-4B/` 中五个元数据文件留在本地。基座完整分片按计划重新下载，预期哈希在 `scripts/model.py`。既有全量清单属于结项文档更新前快照，用于找回原材料。 早期 pilot CSV 中的本机路径已在[公开表](results/next-pilot-a/task-features.public.csv)脱敏，原件仍保留，哈希由父版数据锁核对。

恢复从 Ubuntu 22.04 或 WSL2 的项目根目录开始。挂载原始归档和冻结评估计划，检出固定上游，随后按[复现说明](docs/reproduce.md#v21-resume)执行模型元数据、控制器和检查点的离线检查。从前次结果继续分析时，先读本节链接的统计文件。GPU 实验已经结束，离线归档可独立读写。

下一阶段优先预先设计训练／开发／留出仓库隔离，考虑用获得授权的 DeepSeek 等教师收集可验证的修复轨迹，建立 SFT 数据并检查 Qwen3.5-4B 的初始能力、全失败率和独立更新覆盖。随后再在新版本中研究动态或非对称采样、可信部分修复信号，并重跑公平的长程消融。训练控制、沙箱和推理统一部署到云端的可行性也可独立评估。这些是后续研究方向。



## 2026-12-17 12:05 北京时间 · v2.1 verified-v1 正式训练与冻结评估完成

以下是本轮最终核验值。更早的记录保留当时的进度和判断，不再代表最终汇总。

### 冻结输入与隔离

- 使用 `results/pool-v2/v2.1/` 中的 v2.1 严格清单，共 200 道共同训练题、64 个仓库。任务 ID 去重为 200，开发、主评估和储备评估仓库与训练仓库无交集。冻结的敏感性与排除任务未加入训练。
- 数据锁 `results/pool-v2/v2.1/lock.json` SHA-256 为 `202a988f26f02bf9ec1572480d10497f46816fe3306e16b3b052174539340a1c`。协议 `results/pretrain-audit/v1/protocol.json` SHA-256 为 `b2ee788bfb968392219367c4cf160a7b1baf56644113902b2a30f6507d5977b2`。正式评估计划 SHA-256 为 `9f91a4eaa4a47ed9d2fc65ca7e6961c55c1608a77d96823e2f7a643d6f205147`。
- 模型为 `Qwen/Qwen3.5-4B`，revision `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a`，不是 Base 变体。启动前模型七个文件在云端按 `scripts/model.py` 的固定 SHA-256 核对通过。本地只保留五个元数据文件，原始权重按用户选择留待将来需要时重新下载。
- 两臂共用 split `configs/split-pool-v2-1.json`，SHA-256 为 `994474e9825c22e098604803a3650f69d12fd1c7c2b72e23725eda72f975756a`。各臂完整配置哈希见数据锁和训练报告。唯一研究变量为 λ，full 为 0.2，zero 为 0，zero 仍使用即时过程奖励。

### 正式训练

两臂各按固定任务顺序完成 200 组、每组 6 条，共 1,200 个 rollout 槽。seed 为 314159，每组按冻结配置执行 15 轮，输出上限 768 token，上下文 10,240 token，采样温度 1，学习率 5e-5，每个接受组进行两个优化器 epoch。训练入口为 `scripts/verified_controller.py`，未绕过控制器。

| 指标 | full，λ=0.2 | zero，λ=0 |
| --- | ---: | ---: |
| 完成组数 | 200 | 200 |
| rollout 槽 | 1,200 | 1,200 |
| 资格门通过轨迹 | 1,171 | 1,153 |
| 被隔离轨迹 | 29 | 47 |
| 审计接受更新组 | 39 | 39 |
| 产生接受更新的独立题 | 39 | 39 |
| 更新题覆盖仓库 | 23 | 26 |
| 接受更新组内的合格轨迹 | 232 | 231 |
| 优化器 epoch | 78 | 78 |
| 进入优化器的响应 token | 140,104 | 141,725 |

两臂逐题更新交集为 25 题，full 独有 14 题，zero 独有 14 题，均未更新 147 题。这里的“独立更新题”按有审计且接受的 checkpoint 组计数。每个接受组的梯度范数非零且权重改变为正，检查点重载误差为零。它不把静态验收、rollout 数或被采样当作更新。

更正本文件较早的 zero 09:24 中途条目，其中“23 个更新仓库”和“1,725 条合格 rollout 进入优化”是错误临时统计。最终审计确认 zero 更新覆盖 26 个仓库，实际进入优化的是 231 条合格 rollout。后续报告应只引用本节及最终审计文件中的数字，旧条目原文保留用于追溯。

full 有 39 组资格合格奖励不全相同，其中 37 组同时含成功和失败，2 组全成功但奖励因完成时点有别。zero 有 40 组奖励有差异，其中 39 组同时含成功和失败，最终接受更新的 39 组中有 38 组混合成败。保持 P2P 通过时观测到部分 F2P 进展的任务分别为 8 和 10。逐组、逐 rollout 口径见 `results/pool-v2-1-verified-v1/signals-final-paired-20261217T1157/`。

优化器轨迹审计确认 full 的 53,435 / 140,104 个更新 token 收到非零跨轮信用，约 38.1%；zero 为 0 / 141,725。两臂首轮损失复算最大误差分别约为 1.81e-8 和 1.88e-8。该结果证实预定的跨轮信用路径实际生效，不能单独证明它提高了修复效果。

### 冻结评估结果

三个模型使用相同任务、seed 824321、每题 4 次、15 轮、上下文 10,240、输出上限 768、温度 0.6。基座结果由历史运行复用，复用前已验证初始策略、轨迹、题单和配置一致。测试成绩没有用于题目、超参数或检查点选择。主评估有 32 题、15 个仓库，储备复评有 9 题、7 个仓库，开发集有 9 题、5 个仓库，均与训练的 64 个仓库隔离。主评估和储备复评均为既有留出集的复评，不是新基准。

| 面板和指标 | 基座 | full，λ=0.2 | zero，λ=0 |
| --- | ---: | ---: | ---: |
| 主面板全部尝试成功 | 17 / 128，13.28% | 29 / 128，22.66% | 25 / 128，19.53% |
| 主面板首条尝试成功的题 | 5 / 32 | 7 / 32 | 4 / 32 |
| 主面板至少有一条成功的题 | 11 / 32 | 12 / 32 | 12 / 32 |
| 储备复评全部尝试成功 | 1 / 36，2.78% | 3 / 36，8.33% | 5 / 36，13.89% |

主面板 full 相对基座提升 9.38 个百分点，zero 相对基座提升 6.25 个百分点。full 相对 zero 提升 3.13 个百分点，按任务配对、20,000 次 bootstrap 得到的 95% 区间为 -4.69 至 +11.72 个百分点，跨过零。full 在 5 题上更好，zero 在 7 题上更好，20 题打平。储备复评中 full 相对 zero 为 -5.56 个百分点，区间为 -25.00 至 +11.11 个百分点，样本只有 9 题。当前证据不足以认定长程信用回传带来独立的留出修复收益。

两面板没有 group-level 环境错误。两组比较均通过离线重算，输出与冻结的逐题及逐尝试文件逐字节一致，检查日志见 `logs/pool-v2-1-verified-v1-offline-compare-20261217.log`。

### 故障、恢复与资源

- 训练和评估期间发生 SSH 中断。训练中各次现场、孤儿进程、重启间隔和恢复检查点均在本文件较早的时间条目及原始日志中保留。主评估 zero 在完成 22 / 32 题后断线，之后在独立目录沿用 step-039、原 seed 和剩余题单恢复，并逐文件哈希核对已完成轨迹。full 储备评估在完成 7 / 9 题后断线，恢复目录复用 28 条已完成轨迹并逐文件核验。旧目录与失败日志均保留，未覆盖原结果。
- 未发生 OOM 或检查点损坏。worker 记录过 FLA 快速路径依赖不可用的提示，随后使用 PyTorch 路径正常完成。训练有效性门隔离的轨迹、无更新组和异常记录仍在原始逐题文件及日志中。
- 首个 GPU worker 时间为 2026-12-16 17:29:24 北京时间。训练报告中的 full worker 窗口合计 27,753 秒，zero 窗口 26,677 秒，总计 54,430 秒，即 15 小时 7 分 10 秒。这个数包含报告定义内的工具等待与已观测断连驻留，不代表纯计算时间或平台计费时间。
- 评估 worker 于 2026-12-17 09:29:23 北京时间启动。最后一组储备推理于 11:41:55 落盘。GPU 锁和 compute 进程在 11:45:30 的先前收尾检查中已确认释放。11:59:19 的再次只读检查记录 RTX 6000D 利用率 0%、显存 0 / 85,651 MiB、无匹配进程、无 GPU 锁持有者，项目盘可用 33,734,381,568 字节。该记录追加在 `results/pool-v2-1-verified-v1/evaluation-resource-samples.jsonl`。费用和平台账单不可见。
- 本轮首个 worker 启动到 11:59:19 空闲确认的跨日跨度为 18 小时 29 分 55 秒。这包括训练、评估、SSH 恢复及模型间空档，不能当作连续 GPU 计算时长。GPU 不再需要，请用户决定是否关机。

### 产物、完整性和恢复

- 原始训练轨迹、逐组事件和训练检查点位于 `runs/pool-v2-1-verified-v1-full/` 与 `runs/pool-v2-1-verified-v1-zero/`。本地归档的 39 步 LoRA、optimizer、audit 和配置副本分别位于 `artifacts/pool-v2-1-verified-v1-full/` 与 `artifacts/pool-v2-1-verified-v1-zero/`。
- 主面板逐题结果在 `results/pool-v2-1-verified-v1/main/`，储备复评在 `results/pool-v2-1-verified-v1/reserve/`，训练汇总及更新表在 `results/pool-v2-1-verified-v1/training-report-final-20261217t1125/`。跨轮信用审计为 `results/pool-v2-1-verified-v1-full/optimization.json` 与 `results/pool-v2-1-verified-v1-zero/optimization.json`。
- 最终逐题和逐 rollout 更新审计为 `results/pool-v2-1-verified-v1/signals-final-paired-20261217T1157/`。生成日志在 `logs/pool-v2-1-verified-v1-final-evidence-20261217T1157.log`。78 个本地检查点通过离线 SHA-256、audit 和 adapter 身份复核，日志为 `logs/pool-v2-1-verified-v1-final-checkpoints-20261217T1157.log`。恢复核对命令为 `python3 -B scripts/checkpoints.py --offline pool-v2-1-verified-v1-full pool-v2-1-verified-v1-zero`。
- 本机恢复入口只读核验通过，确认 221 项筛选池、200 项共同训练清单、60 组环境 / adapter 配对及两臂 400 条路由，没有策略调用或评估。命令需先设置 `MILE_CACHE="$HOME/.local/share/swe-mile-next"` 和 `PYTHONPATH="$MILE_CACHE/tools-deps:$PWD:$PWD/SWE-MILE:$PWD/scripts"`，再运行 `python3 -B scripts/verified_controller.py verify`。日志为 `logs/pool-v2-1-verified-v1-final-controller-verify-20261217T1226.log`。三个冻结评估 shell 脚本通过 `bash -n` 语法检查。
- 该核验初次曾因启动脚本时未把项目根目录和锁定的 WSL 依赖目录加入 `PYTHONPATH`，分别遇到 `mile` 与 `tomli` 导入错误。错误发生在核验逻辑和锁运行之前，没有启动 worker 或改写数据。恢复命令补上两个路径后通过。失败现场保存在 `logs/pool-v2-1-verified-v1-final-controller-verify-20261217.log` 与 `logs/pool-v2-1-verified-v1-final-controller-verify-20261217T1225-retry.log`。
- 新增归档清单为 `results/pool-v2-1-verified-v1/final-archive-manifest-20261217-v2.json`，旁边的 `.sha256` 文件记录清单自身哈希。清单记录归档范围内文件的相对路径、字节数、SHA-256 和状态，权重、数据和检查点仍是独立文件，没有打包进清单。
- 当前实验已完成。后续若启动新训练，应建立新的数据版本、协议和输出目录，并另行冻结评估条件。不得在已完成的 full 或 zero 目录内续写不同实验。
- 本轮训练产物目前在本地 Git 工作区归档，未在本次训练完成后新建提交或推送。此前项目提交和工作区历史继续保留。

### 2026-12-17 10:46 北京时间 · zero 主面板 SSH 断线恢复

10:39:52 zero 主面板第 23 题 `textualize__rich-3067`、seed 826521 开始时，SSH 返回 `Connection reset`，随后本机控制器报 `BrokenPipeError` 并以退出码 1 结束。原目录保留前 22/32 题、88 次尝试、16 次成功，没有第 23 题 rollout 文件，也没有 group-level environment_error。两把本机锁随后释放。

断线后远端唯一残留 PID 38526 在 `pipe_read` 等待，GPU 利用率 0%，仅保留 14,713 MiB 模型显存。10:44:24 检查时该进程已自行退出，远端 `.gpu.lock` 空闲、GPU 显存为 0。只读状态足以确认没有活动采样或文件写入；带 PID、进程命令和状态的安全终止保护因此拒绝了终止操作。原始 worker.log 和失败队列日志完整保留。

在独立 run `pool-v2-1-verified-v1-zero-main-resume-20261217t1045` 中，复制并 SHA256 核验原目录的配置、split、事件、worker 日志、22 条 rollout 及评分 JSON。沿用 step-039 检查点和原 seed，下一条重新生成的任务是 `textualize__rich-3067`、seed 826521。`scripts/verified_eval_resume_20261217t1045.sh` 复用原冻结预检与主/储备比较顺序，跳过已完成的 full 主评，不更改原失败 run 或任何实验条件。续跑材料索引见 `results/pool-v2-1-verified-v1/eval-resume-20261217t1045.json`。

### 2026-12-17 10:34 北京时间 · zero 主面板中点

zero 主面板截至 10:34 已完成 18/32 题、72 次尝试，累计 15 次成功，尚无 group-level environment_error。10:34:37 的只读快照为 RTX 6000D 利用率 100%、显存 14,713/85,651 MiB、348.2 W、52°C；唯一 GPU compute-app 为评估 worker PID 38526。CPU 负载为 7.84/12.17/11.37，可用内存约 636.3 GiB，项目盘余 31.4 GiB。结构化快照已追加至 `results/pool-v2-1-verified-v1/evaluation-resource-samples.jsonl`。评估继续按冻结顺序独占运行。

本机 `models/Qwen3.5-4B/` 保留配置、tokenizer、chat template 与 safetensors 索引等 5 个元数据文件，没有复制完整基础权重。此前用户已选择需要时重新下载固定 revision 的 Qwen3.5-4B 权重。权重分片的预期大小与 SHA256 留在 `scripts/model.py`，本轮启动前已在授权实例完成校验。

### 2026-12-17 10:30 北京时间 · 冻结评估进度

冻结评估队列继续按原计划串行运行，输入、题单、seed、预算、检查点和基座复用审计均未改变。full 主面板已完成 32/32 题、128 次尝试，成功 29 次。zero 主面板截至 10:30 已完成 15/32 题、60 次尝试，成功 12 次，暂未出现 group-level environment_error。此前曾把单题内的第 13 轮日志误读为第 13 道任务，现已用逐题 `zero.json` 和任务日志纠正。中途成功数不用于调参或改变冻结实验。之后还有主面板配对比较、full 与 zero 各自的 9 题储备复评、训练报告和优化器分析。

10:18:51 的只读资源检查显示唯一 GPU 计算进程 PID 38526，RTX 6000D 利用率 53%、显存 14,333/85,651 MiB、功耗 186.59 W、温度 49°C。10:26:23 同一进程仍独占卡，利用率瞬时为 0%、显存 14,613 MiB、功耗 147.26 W、温度 47°C；CPU 负载 9.62/9.33/9.30，可用内存约 636.7 GiB，项目盘可用 31.4 GiB。快照索引为 `results/pool-v2-1-verified-v1/evaluation-resource-samples.jsonl`。WSL 中评估控制器和两把冻结锁均处于活动状态，无第二个实验占用 GPU。储备评估和离线报告结束前继续保留当前实例。北京时间 16:50 为授权记录截止，GPU 不再需要时立即通知用户。平台单价和账单当前不可见。

### full 主面板中点｜2026-12-17 09:48 北京时间

full 主面板已完成 16/32 题，保持 seed 824321、每题 4 次、15 轮、768 输出 token、10,240 上下文及 0.6 温度。已完成任务均有逐次轨迹和最终测试结果，未见 group-level environment_error 或模型进程退出；任务内工具错误保留为逐题结果。数据写入 runs/pool-v2-1-verified-v1-full-main/main.json，活动日志 logs/pool-v2-1-verified-v1-full-main-full.log。

09:45:28 的只读资源样本为 RTX 6000D 单 worker PID 37271，GPU 利用率 55%、显存 15,593 MiB、功耗 158.87 W、温度 47°C，可用内存约 644.6 GiB，磁盘余 31.4 GiB。没有启动并行 GPU 工作或调整配置。

### 冻结评估启动｜2026-12-17 09:30 北京时间

训练双臂证据和 78 个检查点离线校验均通过后，09:29 启动 scripts/verified_eval_queue.sh。启动时再次核对 frozen plan、数据锁、评估协议、Qwen/Qwen3.5-4B revision、两臂配置、split 哈希与仓库隔离；32 道主评估仓库为 15 个，9 道储备评估为 7 个，开发集仓库为 5 个，均与 64 个训练仓库不重叠。两臂最新 step-039 检查点均再次校验通过。

当前按冻结顺序串行执行完整回传 full 的主面板，日志 logs/pool-v2-1-verified-v1-eval-queue-20261217T092918.log；使用 seed 824321、每题 4 次、15 轮、10,240 上下文、768 新 token、温度 0.6。之后执行 zero 主面板、full/zero 储备面板和脚本规定的比较及优化器分析。基座仅复用已通过 baseline-reuse-validation.json 的历史匹配结果。评估时不调参、不选检查点；GPU 无其他任务。

### 双臂最终训练证据核验｜2026-12-17 09:28 北京时间

zero step-039 已回收，完整离线检查点审计确认 full 与 zero 两臂共 78 个接受更新步的四文件均在本地，文件哈希、每步 audit 和 PEFT 身份检查通过。最终逐轨迹审计在 results/pool-v2-1-verified-v1/signals-final-paired-20261217T0927/ 完成，退出码 0。

审计确认两臂均完成相同的 200 组、1,200 个 rollout 槽。full 有 1,171 条资格合格轨迹、39 个接受更新组、39 道独立更新任务、23 个更新仓库、232 条合格轨迹进入优化及 140,104 个更新 token；zero 有 1,153 条资格合格轨迹、39 个接受更新组、39 道独立更新任务、26 个更新仓库、231 条合格轨迹进入优化及 141,725 个更新 token。任务索引逐题配对完全通过，更新重叠为 both 25、full_only 14、zero_only 14、neither 147。full 39 个更新组有奖励差异，其中 37 个成功与失败混合、2 个全成功但奖励不同；zero 40 个合格组有奖励差异，其中 39 个成功与失败混合，39 个更新中 38 个含成败混合。稳定 P2P 下部分 F2P 进展的任务为 full 8、zero 10。此为训练轨迹指标，不代表留出代码修复提升。

### zero 训练完成｜2026-12-17 09:24 北京时间

zero 臂在 09:23:20 以控制器正常返回码 0 完成 200/200 个顺序任务组，completed 事件在 train.json 与 events.jsonl 一致。固定清单 200 题、64 仓库、6 条/组，总采样槽 1,200，1,153 条通过 verified-v1 资格门，47 条隔离或无效。39 个审计接受更新覆盖 39 道独立任务和 23 个仓库，1,725 条合格 rollout 进入优化，39 个更新组、141,725 个更新响应 token。每个 step 均有非零梯度范数和权重变化，重载误差满足阈值。step-001–038 四文件已核验，step-039 末次检查点正在回收。

末组 automl__configspace-388 为 hard，5/6 合格，其中 1 条模型语法失败、1 条被 ambiguous_targets 隔离，终奖均为 0，未更新。训练中断组 pytest-dev__pyfakefs-991 已原任务与原 seed 重试且轨迹完整，仅首次不完整现场保留在事件和 worker 日志中。下一步完成 step-039 回收和两臂最终逐轨迹审计，再启动冻结评估队列。

### zero 接近完成与 step-039 更新｜2026-12-17 09:21 北京时间

09:20 的训练历史为 198/200 组，1,188 rollout 槽、1,142 条合格、46 条隔离，38 个接受更新组覆盖 38 道独立任务，累计 139,398 更新 token。第 198 顺序组 d0c-s4vage__pfp-116 为奖励差异组，step-039 于 09:19 通过审计并推进策略至 c93f80b3bcc5，权重变化 L2 0.08585、重载误差 0。第 199 顺序组正在生成。step-038 已完整回收并核验；step-039 optimizer 核验回收正在进行。GPU 单进程正常，评估尚未开始。

### 第 194 组轨迹异常归因｜2026-12-17 09:10 北京时间

任务 hypothesisworks__hypothesis-3536（零起始 index 194，seed 333559）已于 09:07:24 写入 train.json，类别 insufficient_valid。6 条 rollout 中 3 条合格、3 条 unknown，unknown 在第 4、9、12 轮的目标测试复核均以 pytest rc=4 退出，目标测试未收集，因此仅 3/6 可用，不接受更新。该题基线检查完整并按预期失败（rc=1、missing 为空）；检查原始轨迹确认三条 unknown 均由模型编辑 hypothesis-python/src/hypothesis/internal/compat.py 造成真实语法错误，分别为 SyntaxError、IndentationError 与 return outside function。这是模型提出的无效补丁，不是缺依赖或共享环境故障。冻结 validity 实现将此类错误记录为 unexplained_missing，未把它们当作有效模型失败或训练信号。原轨迹和隔离证据保留，不更改标签、奖励或训练协议。后续协议可考虑在不降低门槛的前提下，让语法失败归因覆盖 pytest warning-filter 导入阶段；该方向仅记为离线改进项，不影响本轮。

### zero 第 194 组与 step-037 回收｜2026-12-17 09:05 北京时间

09:03 的冻结训练历史为 194/200 组、1,164 个 rollout 槽、1,122 条合格、42 条隔离，37 个接受更新组累计 136,782 个更新 token。第 193 顺序组 s-knibbs__dataclasses-jsonschema-101 有组内奖励差异，step-037 审计通过，策略  fb65055935a4，权重变化 L2 0.08038、重载误差 0。当前正在执行第 195 顺序组（index 194）。step-001–037 的 adapter、optimizer、audit 均已回收并通过远端/本地 SHA256、audit 与 PEFT identity 核验，最近日志 logs/pool-v2-1-verified-v1-recovery-zero-20261217T090326.log 退出码 0。没有改变训练设置。

### zero 恢复后续训更新｜2026-12-17 08:52 北京时间

冻结控制器完成 400 条配对环境路线检查后，于 08:46:32 从已核验的 step-036（策略 83f29fed2e16）加载模型。原 index 187、任务 pytest-dev__pyfakefs-991、seed 332859 已从头按原设置重试并在 08:49:10 完整落盘为 hard，6/6 rollout 合格、终奖全零，无更新。随后继续原顺序，index 188 的 neogeny__tatsu-35 于 08:50:51 落盘，同样 hard、6/6 合格、无更新。当前 history 189/200 组，36 个接受更新、36 道独立更新题、132,798 个更新 token；step-036 仍是最近检查点。本记录中的训练和重试来自同一冻结题单、原 seed、协议和 λ=0 配置。远端 worker PID 35691 正常持锁运行，日志为 logs/pool-v2-1-verified-v1-zero-resume-20261217T084132.log。

### zero SSH 断线恢复记录｜2026-12-17 08:42 北京时间

08:34:21 在零臂第 188 顺序组（零起始 index 187，pytest-dev__pyfakefs-991，seed 332859）生成过程中，SSH 返回 connection reset。controller 依照冻结逻辑写入 group_stopped 事件，未将部分组写入 train.json 或计作 rollout/更新。断线前已完整落盘 187/200 组、1,122 个 rollout 槽、1,080 条合格、42 条隔离；36 个有 audit 的接受更新组、36 道不同任务，累计 132,798 个更新 token。step-036 策略为 83f29fed2e16。

调查发现远端 PID 21549 的 mile.worker 在 stdin pipe 等待，GPU 为 0%、显存仍被进程占用 63,909 MiB，远端 .gpu.lock 仍被锁定。现场日志保存在 runs/pool-v2-1-verified-v1-zero/worker.log、原始训练日志 logs/pool-v2-1-verified-v1-zero-20261217T014137.log 和其 group_stopped 事件中。确认没有活动采样、优化或检查点写入后，于 08:40:15 仅向该孤儿 worker PID 21549 发送 SIGTERM。随后远端训练锁释放、GPU 显存降至 0 MiB，已保存完整 step-034–036。恢复回收通过 SHA256、audit 和 PEFT adapter identity，日志 logs/pool-v2-1-verified-v1-recovery-zero-20261217T083416.log。

08:41:32 按原启动入口重新运行 python3 -B scripts/verified_controller.py train --arm zero，使用同一配置、manifest、协议和 step-036。已确认 index 187 没有遗留 rollout 文件，训练历史为 187 组，controller 复核与路线检查正在运行，当前恢复日志为 logs/pool-v2-1-verified-v1-zero-resume-20261217T084132.log。如果预检通过，原 seed 332859 的同一任务会重试并从 step-036 开始。未修改训练或评估条件，评估队列未启动。

### zero 166 组与 step-033 回收｜2026-12-17 07:40 北京时间

当前 166/200 组、996 rollout 槽、957 条合格、39 条隔离；33 个更新组覆盖 33 道独立题，117,950 更新 token。step-001 至 step-033 本地四类文件均通过校验，日志 logs/pool-v2-1-verified-v1-recovery-zero-20261217T073400.log 退出码 0。

### zero 162 组与 step-031 检查点回收｜2026-12-17 07:28 北京时间

zero 已落盘 162/200 组、972 rollout，933 条合格、39 条隔离。32 个更新组、32 道独立任务、115,940 更新 token。step-027–031 的 adapter、optimizer 和审计均已通过远端/本地哈希及身份校验，恢复日志 logs/pool-v2-1-verified-v1-recovery-zero-20261217T072202.log 退出码 0。step-032 已在远端生成，将在下一批回收。

### zero 157 组里程碑｜2026-12-17 07:16 北京时间

157/200 组已落盘，942 rollout 槽中 905 条合格，37 条隔离。30 个更新组覆盖 30 道独立任务，108,302 更新 token。最近更新仍为 step-030，当前组号 157，约 43 组待完成。

### zero 129 组进度｜2026-12-17 06:17 北京时间

zero 现完成 129/200 组、774 rollout 槽、741 条合格，33 条隔离。27 次更新覆盖 27 道独立题，93,118 更新 token。step-001 至 step-026 的四类 checkpoint 文件本地已全部通过 SHA256、audit 和 LoRA identity 核验。本轮 recovery 日志 logs/pool-v2-1-verified-v1-recovery-zero-20261217T061033.log 退出码 0。

### zero 113 组进度与 step-024 回收完成｜2026-12-17 05:46 北京时间

113/200 组已落盘，678 rollout 槽中 646 条合格、32 条隔离。25 个更新组覆盖 25 道独立题，87,217 更新 token。step-022–024 已与之前 step-001–021 一起重新核验，完整回收日志 logs/pool-v2-1-verified-v1-recovery-zero-20261217T054030.log 退出码 0。

### zero 106 组阶段审计｜2026-12-17 05:34 北京时间

独立审计快照覆盖 106 组、636 个 rollout 槽、607 条合格和 29 条 unknown 隔离。22 个已接受更新组覆盖 22 道独立题和 16 个仓库，131 条合格 rollout 进入优化，78,421 更新 token。21 个更新组有终局成败差异，1 组全成功但有不同奖励，5 道题有稳定 P2P 下部分修复记录。审计覆盖计数时活动任务刚好追加完成，历史、事件和所有 22 个更新检查通过。

### zero 92 组里程碑｜2026-12-17 05:09 北京时间

zero 当前落盘 92/200 组，552 个 rollout 槽中 532 条合格、20 条 unknown 隔离。22 个接受更新组覆盖 22 道独立题，74,361 更新 token。step-021 的回收与完整性核验于 `logs/pool-v2-1-verified-v1-recovery-zero-20261217T050257.log` 以退出码 0 完成，所有本地 step-001–021 均有 adapter、optimizer 与 audit。训练现已生成远端 step-022，后续批次再回收。

### zero 第 91 组落盘与 21 步更新｜2026-12-17 05:03 北京时间

训练已落盘 91/200 组。21 组通过并接受更新，覆盖 21 道独立题和 15 个仓库，74,361 更新 token；共 546 个 rollout 槽、526 条合格、20 条 unknown 隔离。更新组中 20 题有成败差异，1 组全成功但不同终局奖励，5 题有稳定 P2P 部分修复证据。初次生成的 `signals-preliminary-zero-0501` 在活动末组写入前读取到 90 组。随后在历史与事件同步后重跑的 [91 组审计](results/pool-v2-1-verified-v1/signals-preliminary-zero-0502/)通过全 21 步链核验。本次增量检查点回收进程正在运行。

### zero 87 组进度与 step-019 回收｜2026-12-17 04:56 北京时间

已完成 87/200 组，522 条 rollout、502 条合格、20 条隔离。19 个接受更新组覆盖 19 道任务，69,080 更新 token。step-001 至 step-019 的 adapter、optimizer、audit 已通过远端/本地哈希和身份核验。本轮 recovery 于 `logs/pool-v2-1-verified-v1-recovery-zero-20261217T044922.log` 以退出码 0 完成。

### zero 62–78 组无更新段归因｜2026-12-17 04:30 北京时间

只读逐轨迹审计显示，第 62–78 顺序组中 16 组没有接受更新，14 组通过资格门但终局奖励全相同，2 组合格轨迹不足；90/96 条已采样轨迹合格，奖励变化与成败混合数均为 0。14 个仓库中观察到 1 个稳定 P2P 下部分 F2P 进展。约 61,788 生成响应 token 不能视为训练 token，因为这段没有接受更新。该现象由本实验的奖励差异门槛直接解释，不构成环境故障。训练不调整。详见 [04:28 中期信号审计](results/pool-v2-1-verified-v1/signals-preliminary-zero-0428/)。

### zero 65 组与第二批回收完成｜2026-12-17 04:05 北京时间

zero 已完成 65/200 组，390 个 rollout 槽位中 378 条合格、12 条 unknown 隔离。17 个接受更新覆盖 17 道任务、11 个仓库，101 条合格 rollout 进入更新、60,053 更新 token。16 个更新组有成败差异，1 组全成功但奖励不同；4 题观察到稳定 P2P 的部分修复。65 组轨迹与更新审计通过，快照为 [signals-preliminary-zero-0404](results/pool-v2-1-verified-v1/signals-preliminary-zero-0404/)。
检查点回收进程以退出码 0 校验 step-001 至 step-017 所有 LoRA、optimizer 与 audit 文件。

### zero 59 组进度｜2026-12-17 03:52 北京时间

已完成 59/200 组、354 rollout、346 条合格、8 条隔离。16 个接受更新组覆盖 16 道不同任务，57,549 更新 token。最新 step-016 hash 摘要 `48ee91fec8d9)，等待下一批检查点回收。显存 63.1 GiB，GPU 利用率抽样 57%，磁盘余 32.7 GiB。

### zero 53 组进度与检查点回收｜2026-12-17 03:39 北京时间

当前完成 53/200 组、318 rollout、310 条合格、8 条 unknown 隔离、13 个已接受更新组和 48,991 更新 token。更新覆盖 13 道独立任务。受控回收进程以退出码 0 完成，step-001–012 四个文件均通过远端/本地 SHA256、audit 和 PEFT identity 检查，详情见 `logs/pool-v2-1-verified-v1-recovery-zero-20261217T033241.log`。RTX 6000D 当前约 61% 利用率、63.1 GiB 显存，项目盘余 32.9 GiB。

### full 完成态逐轨迹审计｜2026-12-17 03:26 北京时间

正式 full 200 组完整审计结果位于 [signals-final-full](results/pool-v2-1-verified-v1/signals-final-full/)。1,200 个 rollout 槽中 1,171 条合格，29 条隔离（28 unknown、1 infrastructure）；39 个接受更新、39 道独立任务、23 个仓库、232 条合格 rollout 进入优化，140,104 更新 token。全体 39 个更新组均有奖励差异，其中 37 个组有成败混合，另 2 组全成功但奖励不同。审计观察到 8 道任务有稳定 P2P 下的部分 F2P 修复。配对题/种子、prompt、数据锁、gzip 哈希、检查点策略链及 RLOO/PPO 首轮损失复核均通过。

### zero 42 组里程碑｜2026-12-17 03:14 北京时间

当前落盘 42/200 组、252 rollout，246 条合格、6 条 unknown 隔离。已接受更新仍为 10 组、10 道独立题、41,445 更新 token，最新 step-010 策略 `acdd638a68b8`。遥测显示训练进程 PID 21549 连续运行，无 GPU 竞争。

### zero 33 组复核｜2026-12-17 02:56 北京时间

- 已落盘 33/200 组、198 rollout，192 条合格、6 条因 unknown 轨迹隔离。7 次接受更新来自 7 道独立任务和 4 个仓库，42 条合格 rollout 进入更新、27,584 更新 token。6 个更新组出现终局成败差异，1 组全成功但不同终局奖励；2 道任务有稳定 P2P 下的部分修复证据。33 组逐 rollout 哈希、prompt、配置、更新链和首轮损失核验通过，详见 [审计快照](results/pool-v2-1-verified-v1/signals-preliminary-zero-0255/)。
- step-001 至 step-007 的 LoRA、optimizer 和 audit 已核验回收，远端/本地 SHA256 及 adapter identity 一致，恢复日志 `logs/pool-v2-1-verified-v1-recovery-zero-20261217T025009.log` 退出码 0。

### zero 前 20 组离线信号复核｜2026-12-17 02:33 北京时间

[中期逐轨迹审计](results/pool-v2-1-verified-v1/signals-preliminary-zero-0032/)已复核 20 组、120 条 rollout、36 条合格 rollout 送入 6 个更新组。6 次更新覆盖 6 道独立题、3 个仓库，26,367 更新 token。5 个更新组存在终局成败差异，另 1 个全成功但终局奖励不同；恰当区分终局成败与奖励差异。全组资格审计、轨迹哈希、数据锁和初始提示一致性核验通过。

### zero 11/200 组进度｜2026-12-17 02:14 北京时间

已完成 11 组、66/66 rollout 合格，4 个已接受更新组、19,447 更新 token。step-003 于第 11 组提交，策略摘要 `f29358f59927`，现正运行第 12 组。早期综合均值约 144 秒/组。GPU 利用率约 70%，显存 63.1 GiB，磁盘余 33.3 GiB。

### zero 开始后初步更新与回收｜2026-12-17 02:03 北京时间

- 已落盘 5/200 组，30/30 rollout 合格，3 个接受更新组覆盖 3 道独立任务，15,520 更新 token；step-001 与 step-002 的 LoRA、optimizer、audit 已远端/本地 SHA256 和身份校验通过。第 3、5 组分别全合格但奖励没有差异，依照冻结规则不更新。早期组耗时均值 137 秒，和 full 全程约 138 秒/组相近。
- GPU 峰值/抽样显存约 63 GiB，当前利用率 100%，磁盘余 33.4 GiB。

### zero 臂启动与首组监控｜2026-12-17 01:50 北京时间

- 控制器环境复核耗时约 5 分钟后，01:46:33 启动远端 worker PID 21549，01:46:42 模型就绪，开始相同第 0 题 `alteryx__woodwork-1184`，seed 314159，初始模型策略 hash 与 full 相同。zero 遵循 λ=0，其他配置与训练任务顺序保持一致。
- 01:49:49 采样时 GPU 利用率 74%、显存 15.9 GiB、进程唯一。第 0 组已到第 11 轮。

## 2026-12-17 01:43 北京时间 · full 臂完成，zero 启动

- full 训练由控制器以退出码 0 完成。200/200 个不同任务、1,200 条 rollout、1,171 条通过资格门、29 条隔离（27 unattributed_abort、1 infrastructure、1 unexplained_missing）。39 个接受更新覆盖 39 道独立题和 22 个仓库，78 optimizer epochs，232 条合格 rollout 进入更新，140,104 更新 token。其他分辨率为 150 hard、5 easy、6 insufficient_valid。组级训练与测试耗时合计 23,974.587 秒，audit.seconds 优化合计 3,544.764 秒。全体完成事件时间 01:32:14。
- 39 个检查点均已从 RTX 6000D 回收，`scripts/checkpoints.py` 远端/本地 SHA256、每个 audit 及 PEFT 身份检查通过。路径 `artifacts/pool-v2-1-verified-v1-full/step-001..039/`，每步保留 adapter_config、adapter_model、audit 与 optim。
- zero 通过同一个项目控制器启动，时间 01:41:37，独占训练锁为空、full step-039 optimizer 存在、zero 输出目录此前不存在；冻结数据锁、协议与评估计划哈希通过。日志 `logs/pool-v2-1-verified-v1-zero-20261217T014137.log`。完整配置除 λ=0 外与 full 相同，保持即时过程奖励。

### 2026-12-17 01:14 full 194/200

- 01:14:13 记录为 194/200 组、1,164 rollout、1,136 合格、38 个接受更新组、137,460 更新 token。step-038 策略摘要 `e33c9e357b44`，更新来自第 193 组；末尾第 195 组正在执行。
- 当前单进程 GPU 利用率 60%，显存约 67.3 GiB，余量约 17.8 GiB。磁盘余 33.6 GiB。训练保持冻结参数。

## 2026-12-17 00:43 北京时间 · full 连续无更新排查

[前 179 组独立审计](results/pool-v2-1-verified-v1/signals-preliminary-full-0042/)核对 1,074 条采样、1,047 条合格、203 条进入更新、121,522 更新 token。34 个接受更新来自 34 题、22 仓，32 题有成败差异，2 题全成功但终局奖励不同。第 163–179 组跨 16 仓，共 15 组 hard、1 组 easy、1 组合格不足，99/102 条合格，2 条 unattributed_abort 和 1 条 unexplained_missing 被隔离。未见资格门大面积失效，梯度与策略链审计通过，继续按原顺序训练。保留旧版中期报告副本 [pre-queue-original](results/pool-v2-1-verified-v1/training-report-snapshots/pre-queue-original/)。

### 00:24 北京时间｜遥测修正与 full 进度

- 训练报告计时审查发现恢复段的 controller start（23:35:41）比远端 Python worker 真实启动（23:35:42）早 1 秒。已在遥测新增 `worker_start_ps` 与 `model_ready`，并更新离线报告优先采用真实进程启动记录。对第二次断线使用 `worker_stopped_upper_bound`，报告保留其观测来源；真实停止时间区间为 23:25:53–23:26:47，最多 54 秒不确定度。
- 用现有中期历史只读计算的时间窗为 17:29:24–20:08:26、20:19:48–23:26:47（保守上界）、23:35:42–当前最后遥测。离线脚本当前可解析这些记录。
- 00:24:28 的 full 历史为 170/200 组，1,020 rollout，995 合格，34 次已接受更新，121,522 更新 token。step-034 为末次策略。该组数包含已落盘组，不包含活动中的第 171 个组。

### full 159/200 组进度与检查点回收｜2026-12-17 00:04 北京时间

- 23:59:17 的落盘状态为 159/200 组、954 条 rollout、931 条合格、33 个已接受更新组、118,064 更新 token。step-033 策略摘要 `e7be0263aba7`。本摘要不将更新组数额外推断成更多独立任务，最终由逐题更新审计确认。
- 单一回收进程 `scripts/checkpoints.py pool-v2-1-verified-v1-full` 于 23:51 至 23:59 运行并以退出码 0 完成。step-001 至 step-032 的每步 `adapter_config.json`、LoRA 权重、audit 与 optimizer 均与远端 SHA256、audit 和 PEFT 身份一致，文件在 `artifacts/pool-v2-1-verified-v1-full/step-001..032/`。step-033 在该回收快照后生成，待 full 完成后补回收。训练未中断。
- 补录第二次中断遥测：SSH 断开时间 23:24:26，23:25:53 仍观测到 PID 10386 占用 63,529 MiB，23:26:47 已观测到该 PID 消失。实际进程退出只可确定在 23:25:53 至 23:26:47 之间，54 秒区间。遥测中以 `worker_stopped_upper_bound` 记录首次观测到消失的上界，并在 `resource-samples.jsonl` 留存区间，不伪称精确退出时刻。离线报告脚本现会保留此上界来源标签。
- 恢复 worker PID 16847 的实际起始时间 23:35:41 已补入遥测。full 第三段的 GPU 采样持续正常。

### full 恢复后进度核对｜23:45 北京时间

- 恢复后顺序执行并完整落盘到第 152/200 组。共 912 条已采样 rollout、890 条合格；32 组已接受更新、32 道独立更新任务、113,868 更新 token。恢复组 147 六条均合格但未更新，之后组 148–151 完成，均尚未增加更新数。此处组号采用控制器日志中的零起始 index，因此第 152 个顺序组显示为 `train-00-151`。
- 本阶段运行时间内 GPU 采样实测利用率约 55%–87%，显存约 18–19 GiB，RTX 6000D 进程稳定。磁盘可用约 34 GiB，内存可用约 634 GiB。无并行 GPU 工作，训练条件未调整。
- 训练仍使用原任务顺序、seed 314159、6 条/组、15 轮、768 输出 token、10,240 上下文和冻结超参数。短期更新率不高仅记录为观察，不以中途信号修改实验。

## 2026-12-16 23:36 北京时间｜full 第二次断线恢复中

- 23:24:26 SSH 连接重置，控制器退出码 1，组 148 首次采样未完成。断线前完整落盘 147/200 组、882 条 rollout、860 合格、22 隔离、32 次接受更新、32 道独立更新任务、113,868 更新 token。最后已接受策略为 `step-032`，SHA256 `08751c0aed3495b223b304ebbb9cb4eba88b9e29f8d0b29337dc5635a6cfe3e6`。
- 23:25:53 旧 worker 仍驻留，23:26:47 已退出，23:28:38 再次确认 GPU 0 MiB、无计算进程、远端独占锁空闲，无 step-033 或临时检查点。保留故障日志 `logs/pool-v2-1-verified-v1-full-resume-20261216T201401.log`、`runs/pool-v2-1-verified-v1-full/worker.log` 与 `group_stopped` 事件。
- 23:29:43 使用原有双锁、原协议、数据锁与评估计划重新通过 `python3 -B scripts/verified_controller.py train --arm full` 启动。23:35:42 新 worker 启动，23:35:50 模型 ready，23:35:51 在原 index 147、`joshuadavidthomas__django-bird-165`、seed 328859、相同 step-032 策略上继续。恢复日志 `logs/pool-v2-1-verified-v1-full-resume-20261216T232943.log`。未更换任务、预算、精度或超参数。
- 更正前次信号解释：两组全通过但奖励不同来自冻结终局评分对提交状态和首次通过轮次的区分，不能解释为成败混合或 λ 的过程奖励差异。后续以逐轨迹审计区分这两类。

## 2026-12-16 23:10 北京时间 · full 140 组更新复核

23:09 的[训练报告](results/pool-v2-1-verified-v1/training-report-snapshots/full-20261216T2309/)和[逐轨迹审计](results/pool-v2-1-verified-v1/signals-preliminary-full-2309/)覆盖 140/200 组、840 个采样槽位、818 条合格 rollout 与 22 条隔离。31 个 checkpoint/audit 更新组覆盖 31 道独立题、21 个仓库、62 个 optimizer epoch 和 111,148 个训练响应 token。185 条合格 rollout 实际送入这 31 个更新组，1 组有 5 条合格成员，其余为 6 条。31 个组都出现奖励差异，29 组有终局成败差异，另 2 组为全成功轨迹的过程奖励差异。稳定 P2P 下观察到部分 F2P 进展的任务仍为 5 道。

23:05:35 的 GPU 样本为 RTX 6000D 利用率 100%，显存 62,029/85,651 MiB、余量 23,014 MiB、功率 337.72 W、52°C。GPU 计算进程唯一为 PID 10386，可用内存约 638.7 GiB，项目盘余 34.0 GiB。按约 141 秒/组估算，full 剩余约 2.4 小时、zero 约 7.8 小时、计划内评估约 1.7 小时，总计约 11.9 小时，距授权截止约 17 小时 40 分。

## 2026-12-16 22:59 北京时间 · 奖励差异来源已区分

[22:59 逐轨迹快照](results/pool-v2-1-verified-v1/signals-preliminary-full-2259/)覆盖 full 前 135 组和 810 个 rollout 槽位，790 个通过资格门、20 个隔离。仍为 30 个审计更新组、30 道独立更新题、20 个仓库、60 个 optimizer epoch、108,908 个更新 token。30 个更新组全部有组内奖励差异，其中 28 组同时有成功与失败，2 组全体成功但因完成时点不同而奖励不同。例子是 `pytest-dev__pyfakefs-978` 和 `pytest-dev__pyfakefs-1052`。冻结奖励函数对显式 submit 记 1，对未提交但探测到通过的修复按首次通过轮次除以轨迹轮数记分，因此这些是可核验的过程/效率差异，不应描述为终局成功率差异。

逐 rollout 表记录资格类别、隔离原因、终局奖励、编辑/截断/工具动作、部分 F2P 与 P2P 稳定情况、环境指纹及原始 gzip 路径。更新覆盖率当前为 30/135，按现有比例对 200 组线性外推约 44 道独立更新题；此数只用于资源预估，最终必须根据已接受 checkpoint 和更新 audit 核实。

## 2026-12-16 22:56 北京时间 · full 131 组离线轨迹审计

22:55:04 的 full 历史已有 131/200 组、786 条 rollout，其中 766 条通过资格门，20 条隔离（19 条 unknown、1 条 infrastructure）。30 个 checkpoint/audit 已接纳更新覆盖 30 道独立题、20 个仓库、60 个 optimizer epoch 和 108,908 个响应 token。所有 30 组都有组内奖励差异，其中 28 组出现终局成败差异，另 2 组仅有长程过程奖励差异。更新题中 25 道此前没有可用模型观测，4 道已有历史更新，1 道先前只有奖励差异。离线逐轨迹复核观察到 5 道任务曾有通过 P2P 稳定性条件的部分 F2P 进展。以上按历史记录中的接受更新判定，未把采样或静态资格视作梯度更新。

新增 [离线轨迹审计脚本](scripts/verified_evidence.py)，单独输出 gzip 轨迹索引的逐 rollout、逐任务奖励与更新信号表，并重算 PPO 首轮损失一致性及检查点链。当前 partial 审计结果在 [signals-preliminary-full-2255](results/pool-v2-1-verified-v1/signals-preliminary-full-2255/)，仅覆盖 full 前 131 组；原始轨迹 gzip、sha256、事件、更新和检查点均保留原位，final 审计待两臂结束后重跑。筛选结果显示 30/131 的更新任务覆盖率，线性外推到 200 组约 46 题，属于阶段性估算，最终数以两臂落盘和审计为准。

22:56:20 只读采样显示 RTX 6000D 利用率 83%，显存 62,029/85,651 MiB，功率 295.51 W、53°C。GPU 计算进程 PID 10386。可用内存约 607.6 GiB，项目盘余 34.1 GiB。训练保持冻结配置并按原队列运行。

## 2026-12-16 22:46 北京时间 · full 第 30 次更新通过审计

22:44:34 的训练记录已有 126/200 组，756 条 rollout 中 737 条合格、19 条隔离。30 个审计更新组涉及 30 道独立题、20 个仓库、60 个 optimizer epoch 和 108,908 个更新 token。第 30 步适配器审计通过，权重变化 L2 为 0.07629，重载误差为 0，峰值显存 57.931 GiB。快照在 [full 22:44 报告](results/pool-v2-1-verified-v1/training-report-snapshots/full-20261216T2244/)。第 127 个顺序组 `cuthbertlab__music21-1475` 已启动，尚不计入完成组。

22:45:22 远端 RTX 6000D 利用率 73%，显存 62,029/85,651 MiB、余量 23,014 MiB、功率 254.91 W、51°C。GPU 计算进程仍为 PID 10386，可用内存约 640.1 GiB，项目盘余 34.1 GiB。按当前每组含更新约 142 秒估算，full 剩余约 2.9 小时、zero 约 7.9 小时、评估约 1.7 小时，预计总计约 12.5 小时。距授权截止约 18 小时 04 分，继续留有约 5.5 小时调度余量。

## 2026-12-16 22:35 北京时间 · 逐题成本异常已归因

22:35:23 的本地历史为 119/200 组、714 条采样 rollout、696 条合格、18 条隔离，29 个通过审计的更新组覆盖 29 道独立题和 19 个仓库。更新 token 仍为 104,822，第 29 步策略摘要为 `ed30181dace7`。第 120 个顺序组 `sdv-dev__rdt-609` 在 22:35:22 到第 14/15 轮，尚未落盘。

第 118 组 `pybamm-team__pybamm-544` 用时 284.355 秒，6/6 轨迹通过资格门，全部终奖为 0，生成 13,927 token，因此按冻结规则分类为 `hard`，不更新梯度。日志无环境异常或 worker 退出。该长耗时来自完整 15 轮交互和长输出，不构成调整训练参数或隔离任务的依据；原轨迹和记录均保留。

22:35:22 只读采样为 RTX 6000D 利用率 100%，显存 62,029/85,651 MiB、余量 23,014 MiB、功率 141.05 W、57°C，唯一 GPU 计算进程 PID 10386。CPU 可用内存约 591.9 GiB，项目盘余 34.1 GiB。

## 2026-12-16 22:28 北京时间 · full 臂 116 组，step-029 已接受

22:27:24 的落盘历史已有 116/200 组、696 条采样 rollout、678 条合格、18 条隔离。29 个已审计更新覆盖 29 道独立题、19 个仓库、58 个 optimizer epoch 和 104,822 个更新 token。step-029 策略摘要为 `ed30181dace7`。22:26 的[校正口径快照](results/pool-v2-1-verified-v1/training-report-snapshots/full-20261216T2225/)包含此前 115 组的逐题与逐更新表，当前实时报告应以 `runs/pool-v2-1-verified-v1-full/train.json` 和活动日志为准。本地完整回收目前到 step-026，后续再按单下载器约束回收新检查点。

22:27:35 GPU 样本为 RTX 6000D 利用率 62%，显存 62,029/85,651 MiB、余量 23,014 MiB、功率 181.85 W、60°C。唯一 GPU 计算进程 PID 10386，可用内存约 640.3 GiB，项目盘余 34.1 GiB。按 145.7 秒/完整组估计，full 剩余约 3.4 小时、zero 约 8.1 小时、评估约 1.7 小时。授权还剩约 18 小时 22 分，估算留有约 5 小时缓冲。

## 2026-12-16 22:25 北京时间 · 修正离线耗时和更新效率口径

[新口径快照](results/pool-v2-1-verified-v1/training-report-snapshots/full-intervals-v2/) 前 112 组有 28 次审计更新，涉及 28 题、19 仓和 101,774 个更新 token。到 22:24:55 已推进至 114 组、29 次更新。旧报告把有更新组的采样时间当作优化耗时，并把两次启动间的空档也计入 GPU 小时。现改用 audit.seconds，按臂从启动至完成事件分段计时。112 组采样含测试 14,163.211 秒，另有优化 2,347.0601 秒，进程驻留 16,811 秒，含掉线后 400 秒，排除重启间 682 秒。新报告另列全部生成、合格与进入更新三种 token 口径。未改训练输入、运行代码或权重。22:09 样本可用内存为 657,031 MiB，折合约 642 GiB，更正上条单位。22:22 起新增 `resource-samples.jsonl`，与遥测 CSV 同步记录 CPU、内存、显存和磁盘。

## 2026-12-16 22:12 北京时间 · full 臂过半，已回收 26 份检查点

截至 22:08:29，λ=0.2 完成 105/200 组，630 条 rollout 中 612 条通过资格门，18 条隔离。26 组进入更新，覆盖 26 道独立题、17 个仓库、52 个 optimizer epoch 和 93,865 个响应 token。第 26 次更新于 22:01:29 通过审计。更正下方 22:02 记录中的一处序号错误，step-025 是第 25 次更新，step-026 是第 26 次更新。22:11:08 的活动日志显示第 106 个顺序组 `xknx__xknx-1502` 正在第 14/15 轮，尚未计入完成组。见 [逐题快照](results/pool-v2-1-verified-v1/training-report-snapshots/full-20261216T2208/)。该快照的任务数来自 22:08，GPU 时长字段取自 21:52 旧采样，时间效率分母跨越 SSH 中断且与组数不同步，不用于结论。更新 token 数不受此影响。

step-001 至 026 的 LoRA、optimizer、配置与 audit 共 104 个文件已核对 SHA256 和适配器身份。日志为 `logs/pool-v2-1-verified-v1-recovery-full-20261216T220626.log`，清单见 [checksums](results/pool-v2-1-verified-v1-full/checksums.json)。使用原有项目身份查询远端，22:09:54 仅 PID 10386 占用 GPU，利用率 87%，显存 62,029/85,651 MiB、余量 23,014 MiB、功率 277.53 W、61°C。CPU 可用内存约 657 GiB，项目盘余 35 GiB。两段 worker 驻留至该时刻共 4 小时 29 分 08 秒，含掉线后到旧 worker 退出的 400 秒，平台计费未知。后续仍按 full → zero → 两个冻结评估面板串行执行。

## 2026-12-16 22:02 北京时间 · 依赖缓存指纹复核，step-026 更新进行中

进一步核对缓存快照的时间范围后，发现归档清单记录早于后续筛选工具运行。针对本次评估实际使用的 `swe-mile-next` 做了增量核对：归档时间之后 `deps/` 没有新增或改动文件，`tools-deps/` 没有新增或改动非 `.pyc` 文件。沿项目 fingerprint 遍历顺序重算的依赖树摘要为 `33a08b4283ac27100b3d48caa8d7108566e7ac26c6b3725a1fb629e2cfd497e8`，与 v2 锁定指纹相同。历史 `swe-mile-scale/deps` 树摘要为 `8c5baa1475869f4caaec6a4dafd831c9fcd61d609b763e71782bb3a71f266f91`，与当前树的唯一差别为前节记录的 `typing_extensions` 编译缓存文件。该检查巩固了基座复用决定，没有额外启动 GPU 工作。

22:00:30 的离线训练报告含 99 个已落盘组、594 条 rollout、576 条通过资格门、18 条隔离。25 个更新组已通过 audit，覆盖 25 道独立任务和 17 个仓库、50 个 optimizer epoch、91,630 个更新 token。第 100 个顺序组 `s-knibbs__dataclasses-jsonschema-88` 的 step-026 正在 worker 更新与审计，尚不计入已接受更新。step-025 是第 24 个已接受更新，策略哈希从 `819555ef…` 变为 `a8a7e583…`，训练 token 2,353，权重变化 L2 0.08830、重载误差 0、峰值显存 34.774 GiB。

静态评估预检核对了锁定数据、协议 10 个源码文件、SWE-MILE revision、λ 双臂配置与评估仓库隔离，200 题/64 仓训练集对主评 15 仓、储备 7 仓、开发 5 仓均无交集。评估队列语法有效，仍等待 full、zero 两臂完成。检查点回收保持单进程，step-009 刚完成核验，随后继续更早步骤。

## 2026-12-16 21:54 北京时间 · 更正基座复用审计，确认 full 臂进度

**本节更正并取代下方 21:32 和 21:36 两条基座审计结论。** 我把 `results/scale-evidence/launches.csv` 的 `matching_mile_commit=4fe33bcf…` 误读成 SWE-MILE 上游提交。该字段实际匹配主项目 `mile/*.py` 源码快照；从主项目 commit `4fe33bcf72cd7151edad9ff708e9e09861476456` 读取 `mile/upstream.py` 可确认它与本轮协议同样固定 SWE-MILE `346d85233c698227d320e3d14e9fe9df65e223ee`。旧基座 13 个 Python 源码哈希与当前代码一致。先前在单独的 SWE-MILE 仓库查找主项目 commit 因仓库不同而未找到，不能据此认定上游版本不一致。

补充核对也通过了冻结计划的基座复用条件。历史 32 题主面板为 17/128，9 题储备面板为 1/36，两者轨迹、任务顺序、prompt、seed、预算与初始策略已在 `baseline-reuse-validation.json` 记录为通过。旧 `swe-mile-scale` 与当前 `swe-mile-next` 的 WSL 测试依赖树有 21,362 个文件逐项相同，另一个差异是 next 多出的单个 `.pyc`；`bwrap` 和系统 Python 条目相同。工具层差异限于 `.pyc` 与 `tomli` 的分发元数据。存档 worker 环境与当前远端 Python/torch/transformers/peft/safetensors 版本相符。逐项数据见 [基座复用审计](docs/verified-baseline-audit.md) 和 [结构化审计](results/pool-v2-1-verified-v1/evaluation-plan.addendum.json)。旧轨迹没有内嵌环境指纹，这项局限已保留记录。

因此继续使用冻结计划所列 `runs/scale-full/base.json` 与 `runs/scale-reserve/base.json`，不额外重跑基座，也未启动新 GPU 评估。`scripts/verified_eval_queue.sh` 已恢复对这两份历史基座结果的配对比较，并在启动时检查上游 revision、protocol 文件哈希、数据锁及仓库隔离。训练 200 题/64 仓库与开发集、主评估、储备集仓库交集均为零，评估计划和数据版本没有变更。

截至 21:51:33，full 臂已完成 96/200 组、576 条 rollout，559 条通过资格门、17 条隔离。23 个更新组经 checkpoint/audit 确认，涉及 23 道独立题、15 个仓库、46 个 optimizer epoch 和 86,313 个更新 token。group 96 当时正在第 7/15 轮。报告在 `results/pool-v2-1-verified-v1/training-report/`。检查点单一回收会话已验证 step-010 并继续向更早步骤回收。

21:52:04 远端 RTX 6000D 利用率 78%，显存 60,633/85,651 MiB、230.38 W、51°C，唯一 worker PID 10386。CPU load average 11.96/10.96/11.17，可用内存约 624 GiB，项目盘余 35 GiB。该资源记录已追加到 `gpu-telemetry.csv`。截至采样时已记录 GPU worker 活跃窗口合计 4 小时 11 分 18 秒，其中 17:29:24–20:08:26 和 20:19:48–21:52:04。平台账单和单价不可见。

训练与评估预算按保守值估算为 full 剩余约 5.3 小时、zero 约 9.1 小时、两臂后评估约 1.6 小时，共约 16 小时；21:54 至授权截止尚有 18 小时 56 分。需继续按实际组耗时复核。用户授权仍仅覆盖当前 RTX 6000D 实例至 **2026-12-17 16:50 北京时间**，不新增机器、服务或 API。

## 2026-12-16 21:36 北京时间 · full step-023 审计通过，进入 group 89

更正并更新前两条现场快照。group 87 `pyomo__pyomo-3017` 的 step-023 已在 21:33:17 接受并通过完整审计，训练 token 3,636，梯度范数 0.17765/0.15629，权重变化 L2 0.07269，重载误差 0，峰值显存 47.346 GiB。group 88 `neogeny__tatsu-32` 于 21:34:07 以 6/6 合格、终局全零结束，没有更新。group 89 `narwhals-dev__narwhals-1715` 在 21:35:36 已到第 14/15 轮，当前组尚未写入完成历史。

离线刷新后，训练报告与稳定历史同为 89 组、534 条 rollout、520 条 eligible、14 条隔离、23 个审计更新组、46 个 optimizer epoch、23 道独立更新任务、15 个仓库和 86,313 个更新 token。组耗时合计 11,655.843 秒，均值 130.965 秒/组，更新耗时合计 2,819.953 秒。活动中的 group 89 不含在这些数字内。统计口径按控制器中已接受 checkpoint 与 audit 判定。

21:33:59 远端资源样本已追加至 `gpu-telemetry.csv`。RTX 6000D 利用率瞬时为 0%，显存 60,633/85,651 MiB、功率 90.12 W、59°C，唯一 Python 进程 PID 10386 使用 60,624 MiB。CPU load average 为 9.84/9.98/10.31，可用内存约 623 GiB，项目盘余 35 GiB。与 21:26 的 84% GPU 样本对照，此单点不足以判定 GPU 空闲或更改调度；未启动并行任务。检查点回收器仍为唯一下载进程，当前处理 step-011 optimizer，之前 step-012 至 step-019 已通过本地 SHA256 和 LoRA identity 核验。

从已记录的 GPU worker 窗口计算，截至 21:33:59 累计活跃 3 小时 53 分 13 秒，包含 17:29:24–20:08:26 与 20:19:48 至本次采样两个区间。云平台账单和单价不可查询。当前冻结估算继续采用保守值：full 余下约 5.3 小时、zero 全臂约 9.1 小时，主面板和储备面板三个模型约 2.4 小时，总计约 16.8 小时；21:36 时距离授权截止 19 小时 14 分，预算尚有约 2.4 小时余量。每次更新后继续按实测修正。

## 2026-12-16 21:32 北京时间 · full 臂运行状态与基座评估审计更正

当前活动仍是冻结的 `pool-v2-1-verified-v1` full 臂。21:31:35 完成 group 87 `pyomo__pyomo-3017` 的 6 条 rollout，资格门 6/6 通过，已向 worker 请求 step-023 更新；该次 optimizer 审计尚待返回。训练报告文件仍刷新到 group 83，498 条 rollout、22 个已审计更新组、22 道独立更新题和 82,677 个更新 token，因此该报告是一个较早快照，不能代表实时进度。训练现场以活动日志和 `runs/pool-v2-1-verified-v1-full/` 为准。21:26:29 只读采样为 RTX 6000D 利用率 84%、显存 60,607/85,651 MiB、268.36 W、55°C；项目盘余 35 GiB。唯一 compute 进程为 PID 10386。未启动并行 GPU 工作。

检查点接收器已完成 step-012 至 step-019 的已记录传输与验证，当前单一回收会话仍在向更早步骤推进。不得另开回收器。远端 worker 首次运行 17:29:24–20:08:26，北京时间，因 SSH 中断后于 20:19:48 恢复。累计实际 worker 活跃时间以当前日志窗口计，不等同云平台计费；平台账单与单价不可见。

基座复用审计补充见 [技术记录](docs/verified-baseline-audit.md) 和 [评估计划增补](results/pool-v2-1-verified-v1/evaluation-plan.addendum.json)。旧基座轨迹满足既定任务、seed、预算、初始策略及轨迹复核，结果继续保留。启动清单记录它运行于 SWE-MILE commit `4fe33bcf72cd7151edad9ff708e9e09861476456`，本轮 verified-v1 锁定 `346d85233c698227d320e3d14e9fe9df65e223ee`；旧提交对象不在当前上游 checkout，旧轨迹没有环境指纹。13 个历史 Python 源文件哈希与当前文件一致，但这不能核实上游测试和奖励执行环境。为完成同环境配对比较，评估队列现会在独立目录重跑冻结的 32 题主面板和 9 题储备面板基座，再运行两个训练臂。原计划、旧基座和已完成记录保持原样。队列 shell 语法检查通过，GPU 评估尚未启动。

## 2026-12-16 21:11 北京时间 · full 臂达到 80 组，评估用时已按实测校准

截至 21:10:00，group 79 `openwisp__netjsonconfig-343` 仍在 rollout。group 78 `3yourmind__django-migration-linter-186` 完成后被记为 `insufficient_valid`，因为 6 条中仅 4 条通过 validity gate；没有更新。刷新报告截至 80 组，480 条 rollout 中 466 条 eligible、14 条隔离（13 条 `unattributed_abort`、1 条 `infrastructure`），21 个经审计更新组覆盖 21 道独立任务和 14 个仓库，42 个 optimizer epoch、78,144 个更新 token。更新占已完成任务的 26.25%；若线性外推到 200 题约 53 道独立更新任务，此值只用于预算观察，不作为训练结果或调参依据。平均耗时 129.714 秒/组，余下 full 训练约 4.32 小时。

21:10:09 GPU 快照显示利用率 86%、显存 54,801 MiB、265.65 W、59°C，唯一 worker PID 10386。远端盘可用 35 GiB，负载均值 12.65/11.19/10.27。该采样已写入 GPU 时间线。

step-016 四文件校验成功，接收器继续恢复 step-015；旧 step-012 optimizer partial 仍保留且未验收。冻结评估计划的 base 轨迹复核仍有效。由既有基座日志测得 32 题主面板 2,233.9 秒、9 题储备面板 656.9 秒。两个后训练臂的 41 题各评一次，按 base 耗时估计约 1.61 GPU 小时总计；这只是调度估计，实际仍记录各模型逐题耗时。full 余下约 4.32 小时，zero 约按完整 200 组估算 7.20 小时，训练与两臂评估合计约 13.13 小时，低于当前授权截止的剩余时间，仍留有恢复与回收余量。评估条件未变更。

## 2026-12-16 21:02 北京时间 · full 臂推进至 77 组，step-017 已核验

full 臂截至 21:00:35 完成 76/200 组，第 77 组 `laspy__laspy-200` 在 21:00:40 已开始。刷新后的逐题报告截至 group 76，含 462 条 rollout、450 条 eligible、12 条隔离（11 条 `unattributed_abort`、1 条 `infrastructure`）；21 组有已接受更新，覆盖 21 道独立任务与 14 个仓库，42 个 optimizer epoch、78,144 个更新 token。总组耗时 9,903.411 秒，平均 128.616 秒/组。按平均时长，余 123 组约 4.40 小时，实际耗时仍以每组日志为准。

21:00:42 只读快照为 RTX 6000D 利用率 100%、显存 54,801 MiB、功率 167.54 W、61°C，唯一计算进程 PID 10386。远端盘可用 35 GiB，负载 5.87/6.58/9.27。GPU 时间线已追加到 `results/pool-v2-1-verified-v1/gpu-telemetry.csv`。此前报告的瞬时 0% 样本仍保留，未据此调参或并行。

回收器已完成 step-017 的四文件与 LoRA identity 核验，当前转至 step-016。step-012 的 393,216 字节旧部分文件仍未验证、未删除。失败的旧 SSH 中断和训练 group 62 重试记录均保留。当前没有 OOM、训练锁冲突或额外 GPU 任务。

## 2026-12-16 20:54 北京时间 · step-021 审计通过，full 臂 74 组

group 73 `researchobject__ro-crate-py-193` 组内奖励有差异，step-021 更新于 20:52:26 完成审计。训练 token 9,203，梯度范数 0.06002/0.05908，权重变化 L2 0.06997，峰值显存 51.139 GiB，checkpoint 重载误差 0；策略哈希从 `8dfa0dc3…` 更新为 `ea51285d…`。group 74 `elastic__curator-1221` 正按冻结设置继续采样。

逐题报告刷新为 74/200 组、444 条 rollout、432 条 eligible、12 条隔离（11 条 `unattributed_abort`、1 条 `infrastructure`）；21 个接受更新的组对应 21 道独立任务、14 个仓库、42 个 optimizer epoch 和 78,144 个更新 token。group 73 是第 21 个接受更新的任务。组耗时均值 127.169 秒，更新耗时 2,532.822 秒。采样与资格数量仍不替代控制器 checkpoint/audit 更新定义。

20:53:29 资源采样为 GPU 利用率瞬时 0%、显存占用 54,801 MiB、功率 93.73 W、53°C。唯一 compute-app 仍是训练 PID 10386。该样本与 20:49 的 79% 样本同属运行中的训练时间线，未据一次 0% 读数改变并发或配置。记录见 `results/pool-v2-1-verified-v1/gpu-telemetry.csv`。step-018 已完成四文件校验，step-017 optimizer 接收继续进行。

## 2026-12-16 20:50 北京时间 · full 臂到 73 组，step-018 完整核验

group 72 `mpmath__mpmath-854` 已完成，为 hard、6/6 条 rollout 合格且奖励全零；group 73 `researchobject__ro-crate-py-193` 在 20:49:03 进行到第 10/15 轮。已刷新报告显示 73/200 组、438 条 rollout、426 条 eligible、12 条隔离（11 条 `unattributed_abort`、1 条 `infrastructure`）。有 20 个经 checkpoint/audit 验证的更新组，涉及 20 道独立任务和 14 个仓库，40 个 optimizer epoch、68,941 个更新 token。总组耗时 9,200.205 秒，均值 126.03 秒/组；按此均值，余下 127 组约需 4.45 小时，实际时间会随任务而变。

20:49:03 GPU 只读快照为 RTX 6000D、利用率 79%、显存 43,229/85,651 MiB、235.76 W、53°C。唯一 compute-app PID 10386，远端项目盘可用 35 GiB；当时负载 6.97/8.79/12.36，可用内存约 639 GiB。该点已追加到 `results/pool-v2-1-verified-v1/gpu-telemetry.csv`。

step-018 的四个文件（adapter 19,682,584 B、optimizer 39,436,211 B、config 1,080 B、audit 1,070 B）均已通过 `scripts/checkpoints.py` 的 SHA256 与 LoRA identity 复核。回收器保持单进程并继续更早检查点。零臂和评估保持待办，训练冻结条件未更改。

## 2026-12-16 20:45 北京时间 · 训练进度 71/200，step-018 回收继续

full 臂 group 71 `getmoto__moto-6701` 于 20:44:16 完成，eligible rollout 为 5/6，组内终局奖励全零，没有更新；group 72 `mpmath__mpmath-854` 随即开始。刷新报告现为 71/200 组、426 条 rollout、415 条 eligible、11 条隔离（10 条 `unattributed_abort`、1 条 `infrastructure`），仍有 20 个经过审计的更新组，覆盖 20 个 task ID 与 14 个仓库，累计 68,941 个更新 token。未用部分修复或被采样数量替代有效更新定义。

20:44:26 资源样本为唯一 GPU worker PID 10386，RTX 6000D 利用率 100%、显存 43,229 MiB、余量 41,814 MiB、344.07 W、52°C。远端盘余 35 GiB，可用内存约 639 GiB。样本已加到 GPU 时间线。检查点接收器仍通过现有单一 SSH 流续传 step-018 的 optimizer，临时文件为 22,282,240 字节，远端目标大小 39,436,211 字节；step-019 的四文件已通过完整校验，step-012 的旧部分文件继续保留。

按最近约 122.6 秒/组估算，full 余下约 129 组需要 4.4 小时。训练参数和题序保持冻结，zero 臂待 full 完成后串行开始，正式评估仍等两臂完成。

## 2026-12-16 20:38 北京时间 · full 臂持续训练，恢复检查点回收

当前仅有已冻结实验的 full 臂在 RTX 6000D 上训练，zero 臂与正式评估均未启动。full 已将 group 62 断线中止记录原样保留，并按原 seed 成功重试；截至 20:37:19，group 68 已落盘、group 69 正在生成。最新已刷新报告为 68/200 组、408 条 rollout、399 条通过 verified-v1、9 条隔离（8 条 `unattributed_abort`、1 条 `infrastructure`）；20 组更新通过 checkpoint 与审计，涉及 20 道独立训练题、14 个仓库、40 个 optimizer epoch 和 68,941 个更新 token。采样/资格通过只作 rollout 统计，未计作更新。逐题、逐更新报告在 `results/pool-v2-1-verified-v1/training-report/`。

20:36:20 的只读资源样本显示唯一 worker PID 10386，RTX 6000D 利用率 100%、显存 43,229/85,651 MiB、功率 353.39 W、63°C。远端项目盘余 35 GiB、可用内存约 639 GiB，负载均值约 13.22/15.10/16.97。该采样逐行记入 `results/pool-v2-1-verified-v1/gpu-telemetry.csv`。当前 worker 于 20:19:48 恢复；GPU 使用时间线自 17:29:24 开始，20:01:46–20:19:48 发生连接中断与安全重启。远端平台未提供账单或单价，worker 墙钟时间不等于可核验费用。

检查点回收会话 `17710` 正常运行，且没有第二个下载器。step-019 的 adapter、optimizer、配置和 audit 均已传输并通过 SHA256 / LoRA identity 复核。回收器已转向 step-018，当前 `adapter_model.safetensors.downloading` 约 10.8 MB，未验收前保留为部分文件。此前 step-012 的 `optim.pt.downloading` 393,216 字节仍未验证并继续保留。已验证清单仍是 `results/pool-v2-1-verified-v1-full/checksums.json`；完整文件位于 `artifacts/pool-v2-1-verified-v1-full/`。

训练继续沿用数据 v2.1 / verified-v1 的 200 题、64 仓锁定清单、seed 314159、每组 6 条、15 轮、768 输出 token、10,240 上下文与已冻结的 λ=0.2 配置。full 完成且检查点回收核对后，才会用相同任务顺序、环境、采样预算和种子的 λ=0 对照顺序训练；之后运行冻结的 32 题主评与 9 题储备评估。基座结果只复用此前已逐条核验的 17/128 与 1/36 通过次数。现有训练吞吐约 122.6 秒/组，剩余 full 组粗略预计 4.5 小时，两臂剩余训练与评估共需约 14 小时量级，实际视任务耗时调整。只做只读监控、报告刷新和单一检查点回收，不更改冻结实验参数。

## 2026-12-16 20:23 北京时间 · full 臂恢复并继续，group 62 已归档

第三次启动前的完整协议、数据清单与 400 个成对路由检查通过，未调用策略或评估。20:20:00 重新加载 Qwen/Qwen3.5-4B 基座与已有 step-019；恢复后 group 62 的运行策略哈希仍是 641babdea6d6，任务和 seed 仍为 facebookresearch__hydra-269 / 320359。该组于 20:22:22 完整写入 train.json，6 条 rollout 全部通过有效性门，组内奖励全为 0，分类 hard，无 optimizer update。事件历史保留先前断线的 group_stopped，之后的成功重试另存为正式组记录。当前报告为 63/200 组，19 个更新组、19 道独立更新任务，报告及逐题明细在 results/pool-v2-1-verified-v1/training-report/。

20:22:52 RTX 6000D 利用率 57%、显存 15,771/85,651 MiB、159.77 W、48°C；唯一 compute-app 为恢复后的训练 PID 10386。CPU load average 13.17/22.12/20.35，可用内存约 609 GiB，项目盘余量 35 GiB。采样已追加至 GPU telemetry。worker 持有 .gpu.lock，没有新的 OOM 或错误。

DNS/SSH 恢复后，当前 full 控制器与 worker 已连续完成 63 组中的最后一次重试，运行配置及训练顺序没有变化。zero 臂仍未开始。中断期间 step-012 optimizer 的 393,216 字节部分文件继续保留，检查点下载器尚未重启；step-013、014 完整核验状态保持有效。待确认当前 SSH 与训练稳定后再按原 SHA256 校验脚本续传。

## 2026-12-16 20:16 北京时间 · SSH 断线后的安全恢复

20:01:46 训练控制器在采样 group 62（`facebookresearch__hydra-269`，seed 320359）时遇到 SSH connection reset，worker 退出码 255。本地 `train.json` 保留至已完成 group 61 的 62 条记录，包含 19 个已审计 optimizer update；未生成 group 62 的 gzip 轨迹，也没有 step-020。事件日志仅增加一条 `group_stopped`。因此没有把未保存的采样算作训练结果，恢复后由控制器按原任务位置和 seed 重试。

远端旧 worker PID 4302 在 SSH 断开后残留，但现场为 `pipe_read` 等待、GPU 利用率 0%，远端完整检查点仍为 step-019，且没有 step-020 或临时写入目录。20:08:26 对该空闲 worker 发送 TERM，随后确认进程退出且 `.gpu.lock` 已释放。step-019 optimizer 和 adapter SHA256 已在远端复查；重启控制器将通过项目的 history、protocol、adapter 与 optimizer 恢复检查，不重做已保存组。

检查点回收也因同一网络故障终止，失败日志为 `logs/pool-v2-1-verified-v1-recovery-20261216T192632.log`。step-012 optimizer 的 `.downloading` 文件保留 393,216 字节以便续传，未记为已验证；step-013、step-014 仍通过四文件 SHA256 和 adapter/audit 复核。远端 DNS/SSH 在 20:05 后恢复。没有删除或覆盖部分文件。

两次临时恢复启动脚本均在启动控制器前退出，没有新建训练 worker 或改动训练历史。检查确认本地 paired/guided 锁可用，改用与原入口相同的独占锁和控制器启动。20:14:01 开始第三次 `python3 -B scripts/verified_controller.py train --arm full`，截至 20:15:43 仍在 CPU 侧深度协议和任务路由验证，远端 GPU 锁为空闲，尚未恢复 rollout。核对值仍是数据 lock `202a988f26f02bf9ec1572480d10497f46816fe3306e16b3b052174539340a1c`、protocol `b2ee788bfb968392219367c4cf160a7b1baf56644113902b2a30f6507d5977b2`、评估计划 `9f91a4eaa4a47ed9d2fc65ca7e6961c55c1608a77d96823e2f7a643d6f205147`。后续仍先恢复 full 臂，再运行 zero 和冻结评估。

## 2026-12-16 19:56 北京时间 · full 臂完成 60/200 组，19 个更新组

最新报告记录 60 组完成，360 条 rollout 中 353 条通过资格门，7 条隔离（6 条 unattributed_abort、1 条 infrastructure）。19 个审计更新组覆盖 19 道独立任务、13 个仓库，38 个优化 epoch，累计 65,645 个更新 token；平均每组耗时 123.254 秒。最新完整组为 `sdv-dev__rdt-832`，后续组继续运行。逐题和逐更新 CSV 在 `results/pool-v2-1-verified-v1/training-report/`。

19:56:20 资源快照为 RTX 6000D 利用率 100%、62,553/85,651 MiB 显存、201.36 W、57°C。唯一 GPU compute-app 为 PID 4302。CPU load average 8.91/10.58/11.32，可用内存约 635 GiB，项目盘剩余 35 GiB。样本已写入 `results/pool-v2-1-verified-v1/gpu-telemetry.csv`。未见 OOM、额外 GPU 进程或锁冲突。

检查点回收仍由单一脚本串行执行。step-001 至 step-006、step-013 和 step-014 的四文件包均已完整核验，step-013 于 19:57:31 通过 SHA256 与 adapter/audit 复核。当前批次正按倒序继续回收 step-012 至 step-007；checksum 清单已固定记录 step-001 至 step-014，未完成的下载仍不计为已核验。

冻结条件保持不变：数据 v2.1 / verified-v1，200 题/64 仓，seed 314159，λ=0.2 full 臂当前 60 组，zero 臂尚未开始。零臂将待 full 结束后按相同任务顺序、seed 和其余超参数串行运行。基座结果已按冻结评估计划验证复用资格；正式主面板 32 题与单独报告的 9 题储备面板，等两臂完成后才运行。服务器授权截止 2026-12-17 16:50 北京时间，平台账单不可见。

## 2026-12-16 19:41 北京时间 · full 臂推进至 55/200 组，step-014 已核验

19:40:16 刷新逐题报告显示 full 臂完成 55 组、330 条 rollout，其中 324 条通过资格门，6 条因 `unattributed_abort` 隔离。17 个经审计更新组覆盖 17 道独立任务、12 个仓库，34 个 optimizer epoch，共 61,295 个更新 token。平均每组记录耗时 120.9 秒，最新完整组为 `boto__botocore-985`。指标定义及明细在 `results/pool-v2-1-verified-v1/training-report/summary.json`、`full-tasks.csv` 和 `full-updates.csv`。未根据中途结果更改配置或题序。

19:40:16 的 GPU 采样为 RTX 6000D 利用率 95%、59,033/85,651 MiB、181.35 W、55°C，唯一 compute-app 是训练 worker PID 4302。CPU load average 为 14.28/12.18/11.96，可用内存约 633 GiB，项目盘余量 35 GiB。该样本已追加至 `results/pool-v2-1-verified-v1/gpu-telemetry.csv`。GPU 计时起点为 17:29:24，实例截止 2026-12-17 16:50 北京时间，平台账单仍不可见。

检查点脚本按远端 SHA256 manifest 已记录 step-001 至 step-014。step-001 至 step-006 及 step-014 的四文件包已完整核验。新一批正从 step-013 向较早步骤传输，step-013 adapter 文件暂为 0 字节等待接收，未计作已回收。只有一个检查点回收进程运行，训练 worker 与结果目录未受改动。

本轮仍是 v2.1 / verified-v1 冻结数据与配置。full 为 λ=0.2，已完成 55/200 组；zero 为 λ=0，尚未开始。两臂后续仍须串行训练，再按冻结的 32 题主面板、9 题储备面板和共同 seed / rollout 预算完成评估。

## 2026-12-16 19:24 北京时间 · full 臂推进至 49/200 组，step-001 已回收核验

19:23:51 刷新报告记录 full 臂完成 49 组，共 294 条 rollout、288 条通过有效性门、6 条因 unattributed_abort 被隔离。14 个更新组覆盖 14 道独立任务和 10 个仓库，28 个优化 epoch，累计 52,227 个更新 token。最新完成组为 `pytask-dev__pytask-289`，第 50 组随后开始。训练报告已刷新到 `results/pool-v2-1-verified-v1/training-report/`。

训练仍由远端 PID 4302 单 worker 执行，`.gpu.lock` 持有。19:23:51 RTX 6000D 采样为 GPU 利用率 100%、显存 59,033/85,651 MiB、137.49 W、61°C。未见并行 GPU 进程、OOM 或设置变更。GPU 使用起始时间仍记录为 17:29:24 北京时间。

检查点回收进程已正常结束。step-001 的 adapter config、adapter、audit 和 optimizer 四个文件均已依据远端 SHA256 完成下载及审计核验；step-002 至 step-006 也已核验。现有校验清单覆盖 step-001 至 step-006。后续新生成的 checkpoint 待本批训练结束后按相同脚本续收，未启动第二个下载器。

本轮任务清单仍是 v2.1 / verified-v1 的 200 道、64 仓库冻结数据，lock SHA256 为 `202a988f26f02bf9ec1572480d10497f46816fe3306e16b3b052174539340a1c`。训练任务、顺序、种子 314159、K=6、15 轮、768 输出 token、10,240 上下文和其余超参数保持冻结。当前只运行 λ=0.2 的 full 臂；zero 臂与冻结的 32 题主面板、9 题储备面板评估尚未启动。评估继续等待两臂训练完成。服务器截止时间 2026-12-17 16:50 北京时间，平台账单不可见。

## 2026-12-16 19:09 北京时间 · full 臂进入第 45 组，12 个更新任务

截至 19:08:45，full 臂完成 44/200 组，正在第 45 组 `alteryx__woodwork-1594`。报告显示 264 条 rollout、258 条通过有效性门、6 条隔离；12 个经审计的更新组覆盖 12 道独立任务、9 个仓库，24 个优化 epoch，累计 45,156 个更新 token。最近第 44 组 `researchobject__ro-crate-py-102` 产生 step-012，审计通过，更新 token 3,915、梯度范数 0.1417/0.0885、权重变化 L2 0.07834。

19:08:20 资源快照为 RTX 6000D 利用率 52%、显存 59,033/85,651 MiB、212.21 W、45°C；只有训练 worker PID 4302 使用计算显存，训练锁仍持有。CPU load average 17.68/11.26/10.01，可用内存 639 GiB，磁盘余 36 GiB。没有 OOM、磁盘压力或第二个 GPU 任务。

检查点 step-002 四个文件已经完成远端 SHA256 与 adapter/audit 核验。当前在回收 step-001 adapter，optimizer 尚待续传。下载器当前清单只覆盖启动时已有的 step-001 至 step-006；正常结束后会重新执行同一校验脚本以回收 step-007 至 step-012。

zero 臂和正式评估仍等 full 臂完成。当前训练参数与数据锁保持不变。按实时吞吐估计 full 尚需约 5–6 小时，zero 约 7–8 小时，正式评估约 1.6 小时；服务器授权至 12 月 17 日 16:50 北京时间，账单不可见。

## 2026-12-16 19:06 北京时间 · full 臂推进至 42/200 组

截至 19:05:45，full 臂完成 42/200 组并进入第 43 组 `researchobject__ro-crate-py-102` 的第 5/15 轮。报告记录 252 条 rollout、246 条通过门槛、6 条隔离；11 个经审计更新组覆盖 11 道独立任务和 8 个仓库，累计 22 个优化 epoch、41,241 个更新 token。第 40–42 组依序为全硬失败，均没有形成更新。逐题和逐更新报告路径仍为 `results/pool-v2-1-verified-v1/training-report/`。

19:03:18 的资源样本显示 GPU 利用率瞬时为 0%、显存 59,033 MiB、84.90 W、43°C。唯一 compute-app 和持锁进程仍是训练 worker PID 4302；CPU load average 约 9、可用内存约 641 GiB、远端磁盘余 36 GiB。训练状态正常，未启动并行模型作业。

step-002 的 config、adapter、audit 和 optimizer 已完成四文件包校验。当前 step-001 adapter 正在下载，optimizer 后续处理；step-001 完成后会让当前下载器正常退出，再重新运行同一校验入口回收新生成的 step-007 至 step-011。

zero 臂和冻结评估等待 full 臂完成。用户授权仍覆盖当前实例至 12 月 17 日 16:50 北京时间；费用不可见。按实时吞吐估计，full 剩余约 5.5–6 小时，zero 约 7–8 小时，评估约 1.6 小时。

## 2026-12-16 18:59 北京时间 · full 臂推进至 39/200 组

最新逐组报告统计 full 臂已完成 39/200 组，234 条 rollout 中 228 条通过有效性门、6 条被隔离；11 个更新组均有控制器 checkpoint 与审计，涉及 11 道独立任务、8 个仓库，共 22 个优化 epoch、41,241 个更新 token。第 40 组 `stfc__psyclone-2567` 正在 rollout，尚未计入结果。逐题与逐更新 CSV/JSON 已刷新在 `results/pool-v2-1-verified-v1/training-report/`。

18:58:21 的只读 GPU 快照为 RTX 6000D 利用率 100%、显存 59,033/85,651 MiB、223.40 W、54°C。compute-app 仍仅有训练 PID 4302，`.gpu.lock` 持有。CPU load average 约 8–10、可用内存约 641 GiB、磁盘余 36 GiB。资源余量充足，继续单 worker 和冻结设置。GPU 计时从 17:29:24 开始，平台费用仍不可查。

检查点回收的 step-003 至 step-006 已逐项核验。step-002 的 adapter 与 audit 已回收，optimizer 续传在 18:58:48 到 16,842,752/39,436,211 字节，待完整哈希校验；step-001 尚未处理。当前脚本捕获到 step-006 为止，正常退出后仍需再次运行以回收新增 step-007 至 step-011。

zero 臂和正式评估继续等待 full 臂 200 组完成。按目前速度估计 full 还需约 6 小时，zero 约 7–8 小时，冻结评估约 1.6 小时；当前实例授权截止为 12 月 17 日 16:50 北京时间。此估算尚未计入下载重试或故障排查，费用信息不可见。

## 2026-12-16 18:55 北京时间 · full 臂进入第 37 组，step-010 已核验

截至 18:54:15，full 臂已完成 36/200 组，正在第 37 组 `amaranth-lang__amaranth-1434`。更新报告显示 216 条 rollout、210 条通过有效性门、6 条被隔离；10 个经审计更新组涉及 10 道独立任务、7 个仓库，20 个优化 epoch 和 38,493 个更新 token。第 35 组 `py-pdf__pypdf2-787` 的 6 条轨迹均合格，其中 1 条有见证的模型语法错误、组内有终局奖励差异，step-010 已通过审计。随后 `apiflask__apiflask-322` 是全硬失败组，没有更新。轨迹和审计仍按冻结规则计数。

18:53:03 的 GPU 快照为 RTX 6000D 利用率 56%、显存 59,033/85,651 MiB、165.64 W、46°C；compute-app 只有 PID 4302，训练锁仍持有。CPU load average 约 9，可用内存 637 GiB，远端磁盘余 36 GiB。资源没有显示需要改并发或训练配置的瓶颈。

检查点回收仍在同一进程内串行进行。step-003 至 step-006 已核对完整。当前下载 step-002 adapter；step-001 尚待处理。由于该回收任务开始时训练只写到 step-006，等它正常结束后，再用同一脚本和校验清单补回后来生成的 step-007 至 step-010，避免两个下载器同时写同一路径。

zero 臂与正式评估尚未启动，等待 full 臂完成。模型、题单、随机种子、奖励方案和评估条件保持冻结。按截至当前的吞吐估算，full 约剩 6–7 小时，zero 约 7–8 小时，评估约 1.6 小时；均在用户当前授权截止之前，费用平台仍不可见。

## 2026-12-16 18:46 北京时间 · full 臂新增第 8 个经审计更新

截至 18:45:29，第 33/200 组已完成，第 34 组 `s-knibbs__dataclasses-jsonschema-116` 进行中。逐题和逐更新报告在 `results/pool-v2-1-verified-v1/training-report/`：198 条 rollout，192 条通过资格门，6 条按 `unattributed_abort` 隔离；8 个更新组产生 16 个优化 epoch、31,625 个更新 token，涉及 8 道独立任务、5 个仓库。第 33 组 `sdv-dev__rdt-963` 的 6 条都通过有效性门，奖励有组内差异，产生 step-008；其更新审计记录 4,287 token、梯度范数 0.1122/0.0988、权重变化 L2 0.09398。样本仍早，不据此变更训练配置。

GPU worker 自 17:29:24 持续运行。最近记录的 GPU 快照为 18:43:51，利用率 100%、显存 59,033/85,651 MiB、381.35 W、71°C，compute-app 仍只有 PID 4302。该瞬时功耗和温度未伴随错误或降速，继续按原 worker 运行。远端盘余 36 GiB，上一轮 CPU/内存样本正常。平台费用不可见。

检查点下载没有与训练争用 GPU。step-003、005、006 已完成远端 SHA256 与 LoRA/audit 校验；step-004 adapter 已完整，本轮 optimizer 续传到 22,183,936/39,436,211 字节，尚未完成哈希校验。检查点脚本启动时之后新产生的 step-007 和 step-008 会在当前下载器结束后再按已有清单补取，避免同时写同一归档目录。

评估仍等待两臂完整训练，训练题单、种子、预算和基座复用口径都未改变。授权截止仍为 12 月 17 日 16:50 北京时间。

## 2026-12-16 18:39 北京时间 · full 臂进入第 32 组，更新报告与异常归因

截至 18:39:21，原 full 控制器仍持有训练锁并在远端单 worker 上运行，已完成 31/200 组，第 32 组 `elastic__curator-1019` 进行至第 9/15 轮。最新报告 `results/pool-v2-1-verified-v1/training-report/summary.json` 显示 186 条 rollout、180 条通过 verified-v1 门、6 条隔离；7 个审计通过的更新组、14 个优化 epoch、27,338 个更新 token，涉及 7 道独立任务和 4 个仓库。按已记 GPU worker 墙钟时间折算，接受更新约 6.22 组/小时。有效更新仍以控制器写入的 checkpoint 和 audit 为准。

第 29 个训练组 `xknx__xknx-454` 的 6 条轨迹只有 1 条符合资格门，低于冻结的 5 条门槛，因此没有更新。其余 5 条均记录为 `unattributed_abort`。保留轨迹诊断中可见模型编辑后测试收集 `NameError`，包括 `reset_after` 与 `Optional` 未定义；这是该任务轨迹的代码错误/收集失败，不能归为服务器环境故障或奖励差异。该组结果仍按 verified-v1 排除，未重采、未调整题序或训练参数。原始证据为 `runs/pool-v2-1-verified-v1-full/train-00-028-xknx__xknx-454.json.gz` 和对应 `train.json` 行。

模型 GPU worker 实际开始于 17:29:24。18:36:57 的只读采样为 RTX 6000D 利用率 0%、显存 59,033/85,651 MiB、空闲 26,010 MiB、97.99 W、50°C；唯一 compute-app 为训练 PID 4302，远端 `.gpu.lock` 仍被持有。18:36:20 CPU 负载均值 6.59/8.55/9.82，可用内存约 642 GiB，数据盘可用 36 GiB。采样追加在 `results/pool-v2-1-verified-v1/gpu-telemetry.csv`。单次 GPU 利用率低不改变冻结训练或启动并发。

检查点回收进程仍在运行。step-003、step-005 和 step-006 的四文件包已逐项通过远端 SHA256 及 LoRA/audit 校验；step-004 adapter 从已有 6,914,048 字节片段续传。已有文件不覆盖，脚本会继续按 `results/pool-v2-1-verified-v1-full/checksums.json` 核验。

当前只运行 full 臂；zero 臂和正式模型评估尚未启动。评估计划、数据锁、split、模型 revision、两臂配置及基座轨迹复核结果均沿用已冻结版本。按当前组吞吐粗估，full 仍需约 6–7 小时，zero 约 7–8 小时，评估约 1.6 小时；当前授权至 12 月 17 日 16:50，北京时间，后续按实测速率更新。平台费用仍不可见。

## 2026-12-16 18:26 北京时间 · full 臂进入第 26 组，step-006 回收中

full 臂已将第 24 组 `aws-cloudformation__cfn-lint-3684` 和第 25 组 `collective__icalendar-880` 顺序写入本地记录，两组均为全失败奖励组，没有更新。北京时间 18:26:51 已开始第 26 组 `pycqa__flake8-1631`。此时实际已完成 25/200 组、150 条 rollout 采样、149 条符合门槛、6 个更新组、6 个独立任务、3 个仓库、12 个优化 epoch、25,826 个更新 token。原文 24/200、144 和 143 是快照统计笔误，已更正。全臂历史更新仍集中于早期三个仓库，继续运行冻结队列，不改题或超参数。

GPU worker 自 17:29:24 起已使用约 56 分 29 秒。18:25:53 的资源快照为 RTX 6000D 利用率 100%、59,033 MiB 显存、156.16 W、54°C。服务器只运行本训练 worker，磁盘余量约 36 GiB。最新完整利用率采样和计时在 `results/pool-v2-1-verified-v1/gpu-telemetry.csv`。

step-003 和 step-005 的完整 checkpoint 包已校验。step-006 的 adapter_config、adapter 权重和 audit 已复制，adapter 已按远端 SHA256 校验，audit/optimizer 的整体包校验仍待脚本完成。step-006 optimizer 临时文件传到约 3.7 MB 后继续进行。step-004 adapter 留有约 6.9 MB 可续传片段。所有片段与 SHA 清单均保留，未对远端或已有本地原文件执行覆盖。

## 2026-12-16 18:23 北京时间 · 冻结核验通过，full 臂推进至第 24 组

full 臂控制器和远端 worker 持续运行。截至北京时间 18:23:38，完成 23/200 组，138 条 rollout 中 137 条通过资格门；已审计更新组 6，覆盖 6 个 task ID、3 个仓库，12 个优化 epoch 和 25,826 个更新 token。最新逐题/逐更新快照在 `results/pool-v2-1-verified-v1/training-report/`。当时第 24 组处于第 8/15 轮，尚未落盘，不计入已完成组。

冻结评估计划、v2.1 数据锁、SWE-MILE 训练协议、两臂训练配置、主评及储备配置与 split 共完成 9 项哈希复核。冻结基座的 32 个主评组和 9 个储备组逐轨迹复核均通过，符合计划中的基座复用条件。未启动评估。按截至目前 GPU worker 的墙钟时长预测，full 剩余约 7.0 小时，zero 约 7.9 小时，主评加储备的两模型预算约 1.6 小时，总计约 16.5 小时，不含可能额外的排障，当前授权截止前约有 5.5 小时余量。预算会依实际吞吐更新，不调整冻结参数。

18:23:38 GPU 只读快照为利用率 0%、59,033 MiB 显存、136.60 W、47°C，唯一 compute-app 为训练 worker PID 4302，数据盘余量 36 GiB。该瞬时 GPU 读数不作为停止或增加并行任务的依据。

## 2026-12-16 18:20 北京时间 · full 臂训练与检查点回收并行

截至 18:20:40，北京时间，full 臂已完成 22/200 组，正在第 23 组。132 条 rollout 中 131 条通过 verified-v1；6 组产生经审计的更新，涉及 6 道独立任务、3 个仓库，累计 12 个优化 epoch 和 25,826 个更新 token。最新聚合在 `results/pool-v2-1-verified-v1/training-report/`。GPU worker 自 17:29:24 起运行 51 分 16 秒，按已确认更新组计算约 7.02 组/小时。六个更新集中在 `alteryx/woodwork`、`amaranth-lang/amaranth` 和 `pytest-dev/pyfakefs`，样本仍早，维持冻结题序和配置。

18:20:40 资源快照为 RTX 6000D、利用率 66%、59,033/85,651 MiB 显存、214.09 W、52°C；数据盘尚有 36 GiB。远端只看到训练 worker 执行 GPU 工作和本次检查点读取，无第二个模型任务。平台价格不可见。

检查点增量回收仍在运行。step-003、step-005 已通过远端 SHA256、LoRA 摘要、配置和 audit 校验。step-004 与 step-006 正按同一 `checksums.json` 传输，未完成的临时片段仍保留，不能算作已回收。首次统计发现当前尾流方式约 80–100 KB/s。对 step-003 的 39.4 MB optimizer 做 gzip-1 离线测量，大小缩减约 7.2%；同 SSH 的压缩 SFTP 试传没有显示提速。为保留现有断点续传，仍运行 `scripts/checkpoints.py`。不完整的比较副本留在被 Git 忽略的 `tmp/ssh-transfer-bench-20261216-step003-optim.pt` 与 `tmp/ssh-transfer-bench-compressed-20261216-step003-optim.pt`，不得视作权重档案或哈希已验证。

新增 `scripts/verified_eval_queue.sh` 作为后续冻结评估入口，并通过 `bash -n`。它会先核对数据锁、协议、评估计划、基座轨迹与两臂训练完整性，然后逐臂取回最终检查点，按相同预算串行评估主面板和储备，生成配对对比和更新审计。当前训练未完成，队列的启动前数据断言尚未执行，GPU 评估仍未启动。

## 2026-12-16 18:03 北京时间 · full 臂推进至第 14 组，逐组报告更新

full 臂仍由原控制器与同一远端 worker 运行，未启动第二个实验。截至本地 18:03:03 北京时间，训练历史已写入 13/200 组，正在第 14 组。累计 78 条 rollout，77 条通过 verified-v1，5 个更新组涉及 5 道独立题，10 个优化 epoch、24,666 个更新 token；组耗时合计 1,543.233 秒。最新已完成组 `marketsquare__robotframework-robocop-1374` 奖励全零，无更新。训练记录和可读摘要见 `runs/pool-v2-1-verified-v1-full/train.json` 与 `results/pool-v2-1-verified-v1/training-report/`。本次观察持续保留固定题序与配置。

step-005 是第 12 组 `pytest-dev__pyfakefs-978` 的完整更新，梯度范数为 0.04852/0.04676、权重变化 L2 为 0.09333、训练 token 4,746，峰值分配显存 51.187 GiB、重载误差为 0。其远端文件正通过独立归档清单传输，本地已有 step-001 至 step-003 完整包，等待脚本逐项验证 step-004/005。

18:03:03 只读资源采样为 RTX 6000D 利用率 80%、显存 59,033 MiB、253.19 W、61°C，剩余磁盘 36 GiB。活跃 Python worker PID 4302，唯一已知计算任务。模型使用计时始于 17:29:24 北京时间，累计约 33 分 39 秒，平台费用未提供。

## 2026-12-16 17:58 北京时间 · 冻结基座主评与储备面板离线复核通过

在 GPU 训练继续运行时，用 `scripts/compare.py` 的逐轨迹检查函数只读复核基座历史结果，没有启动模型。32 道主评的 128 条轨迹与冻结任务顺序、seed、15 轮预算、768 输出 token、10,240 上下文、prompt 和策略哈希全部匹配，共 17/128 次成功。9 道独立储备的 36 条轨迹同样通过，1/36 次成功。两组基座策略均为冻结的初始策略 `eb617f2efd700f1474fda3b0ba3951fbffe4553d9bd6a6be0b3b8772a40a68dc`。配置及 split 哈希与评估计划相符。复核明细在 `results/pool-v2-1-verified-v1/baseline-reuse-validation.json`。这两个数据面板是既有留出集的重复评估，储备结果单独报告，不称为新的未见基准。

## 2026-12-16 17:56 北京时间 · full 臂训练继续，更新审计进展

截至北京时间 17:56:21，full 臂已完成 11/200 组，正在第 12 组。11 组包含 66 条采样 rollout，65 条通过 verified-v1 门；4 个更新组已经通过控制器的策略变化与梯度审计，涉及 4 道独立任务，累计 19,920 个训练 token、8 个优化 epoch。其余 7 组没有差异奖励，未更新。逐任务记录刚由 `python -B scripts/verified_training_report.py --arm full` 刷新至 `results/pool-v2-1-verified-v1/training-report/`。这是小样本早期统计，保持预注册顺序和配置，不据此干预。

17:56:21 只读 GPU 采样为 RTX 6000D 利用率 55%、显存 59,033 MiB/85,651 MiB、161.86 W、53°C。唯一 compute-app 仍为本实验 worker，数据盘剩余 36 GiB。完整过程见 `results/pool-v2-1-verified-v1/gpu-telemetry.csv`。

## 2026-12-16 17:50 北京时间 · full 臂训练进行中，首批检查点回收

本轮继续使用冻结的 v2.1 / verified-v1 数据与协议。`results/pool-v2/v2.1/lock.json` 的数据锁、`results/pretrain-audit/v1/protocol.json`、两臂配置、split 和评估计划均已重算 SHA256 并与启动记录一致。full=λ0.2、zero=λ0；共同训练题 200、64 仓，seed 314159，每臂 200 组、每组 6 条、15 轮、768 输出 token、10,240 上下文。模型为固定 revision 的 `Qwen/Qwen3.5-4B`。未启动零臂或模型评估，也未改变实验条件。

- full 控制器和远端 worker 仍在同一训练会话内运行，远端 `.gpu.lock` 仍由 worker 持有。训练日志 `logs/pool-v2-1-verified-v1-full-20261216T172359.log` 与 `runs/pool-v2-1-verified-v1-full/` 为本阶段原始记录。截至北京时间 17:50:41，已完整记录 9/200 组，正在第 10 组；54 条 rollout 已采样，53 条通过有效性门，更新组 3，优化器执行 6 个 epoch，可核实独立更新任务 3 道，累计更新 token 14,821。三道更新题为 `alteryx__woodwork-1184`、`pytest-dev__pyfakefs-916`、`amaranth-lang__amaranth-806`。其余已完成的六组没有组内奖励差异，因此没有梯度更新。该早期比例仅如实记录，不作为换题或调参依据。
- 已完成的三个更新均记录真实梯度范数、非零 LoRA 权重变化和策略哈希，step-001/002/003 的权重变化 L2 分别为 0.16421、0.13950、0.12298，重载 log-prob 误差均为 0。每组完整指标、轨迹和审计均在训练 JSON 与 gzip rollout 中。一个未决 rollout 被隔离而没有计入训练，相关异常原样保留。
- GPU worker 实际使用从 2026-12-16 17:29:24 北京时间起记录。17:50:33 的只读采样为 RTX 6000D、59,033 MiB 显存、81 W、48°C，远端盘可用 36 GiB。采样瞬时利用率为 0%，此前在 rollout 或反向更新期间曾为 77–100%，因此不因单次空闲采样改变并发或训练参数。平台价格和累计费用不可见。
- step-003 的四个 checkpoint 文件均已回收。optimizer 续传于 17:53:18 北京时间完成，`scripts/checkpoints.py` 核对了远端 SHA256、LoRA 张量摘要、audit 与配置并成功退出。明细清单在 `results/pool-v2-1-verified-v1-full/checksums.json`，本地文件位于 `artifacts/pool-v2-1-verified-v1-full/step-003/`。训练目录和权重没有被覆盖。后续在不影响 worker 的情况下分批核验 step-001/002，full 臂结束后回收所有剩余检查点。
- 新增只读报告入口 `scripts/verified_training_report.py`，当前快照在 `results/pool-v2-1-verified-v1/training-report/`。它从控制器 `train.json` 生成逐任务和逐更新 CSV、带统计分母及有效更新定义的 JSON。完整训练后可用 `python -B scripts/verified_training_report.py --arm full --arm zero` 重新生成最终汇总。当前快照说明未完成组尚不会出现在 `train.json`。
- 下一步保持 full 臂原样运行并监控任务组、更新、token、GPU 和磁盘。full 完成后，先回收并校验全部 LoRA/optimizer/audit，再依冻结协议运行 zero 臂。两臂训练结束后才串行完成相同 32 题主评和独立 9 题储备评估。基座结果仅按冻结计划复用。最终按 `scripts/compare.py` 完成逐题配对核验，补齐指标表和 HANDOFF。无需新增服务器、API 或服务。

## 2026-12-16 17:35 北京时间 · 首个 rollout 组完成，首次梯度更新进行中

full 臂完成第 1/200 组 `alteryx__woodwork-1184`。六条 rollout 均通过 verified-v1 收集门，六条可计训练、其中五条完整终局、1 条有已见证的模型语法失败；组内奖励为 mixed 并触发首个更新。组耗时 269.489 秒，采样 11,881 个生成 token、88 个有效交互回合。此处“有效任务”目前只有 1 道刚进入更新，尚无可确认的检查点结果，不能外推全臂贡献率。更新正在远端执行，尚无配置或环境错误。GPU 最新采样约 59 GiB/85.7 GiB，worker 为唯一可见 compute-app，保留约 26 GiB 余量。此长首组仍属单任务观察，不改变冻结参数。见 [实时日志](logs/pool-v2-1-verified-v1-full-20261216T172359.log)、[GPU 采样](results/pool-v2-1-verified-v1/gpu-telemetry.csv)。
## 2026-12-16 17:31 北京时间 · full 臂模型已启动

深度预检于 17:29:32 结束并通过。包括 221 题父池、200 道共同题、60 个训练环境/适配器对、62 份环境指纹、49 个隔离仓库和两臂 400 个任务路由；0 次策略调用、0 次评估。full 臂远端 worker 在同一时刻加载固定 Qwen3.5-4B，初始策略哈希与已复核的基座评估一致，为 `eb617f2efd700f1474fda3b0ba3951fbffe4553d9bd6a6be0b3b8772a40a68dc`。模型报告 trainable 参数 4,915,200，PyTorch 峰值已分配显存 7.922 GiB。首个训练组已进入第 8/15 轮，当前无 OOM、没有配置偏移。17:34 的资源采样为 100% 报告利用率、17,131 MiB 显存、328 W 和 60°C，compute-app 可见唯一进程为本 worker。模型计算 GPU worker PID 4302 的启动时间为 **2026-12-16 17:29:24 北京时间**，模型就绪时间为 17:29:32，训练完整 rollout 与事件落在 `runs/pool-v2-1-verified-v1-full/`，实时总日志见本节前列日志路径。按冻结设置继续运行，不依据早期轨迹改变实验。
## 2026-12-16 17:28 北京时间 · v2.1 / verified-v1 新实例训练启动阶段

用户已授权使用现有 RTX 6000D 实例完成本轮训练、冻结评估和回收，SSH 主机身份通过已存主机指纹核验。实际连接需明确指定本机既有 `<本机已授权密钥>` 私钥；未变更密钥或认证配置。实例为 RTX 6000D、85,651 MiB，Python 3.12.3、PyTorch 2.8.0+cu128、Transformers 5.8.0、PEFT 0.19.1。模型路径指向已存在的 `Qwen/Qwen3.5-4B`，锁定 revision `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a`，绝非 Base 变体。七个模型文件、含 9.32 GB 的两个权重分片均已在服务器逐文件 SHA256 对上 `scripts/model.py`。既有模型、虚拟环境、98 个历史检查点和日志完整保留。

- 新实验使用数据版本 v2.1，200 道共同训练题、64 个仓库，另有 8 道储备题。数据锁 SHA256 `202a988f26f02bf9ec1572480d10497f46816fe3306e16b3b052174539340a1c`，协议 SHA256 `b2ee788bfb968392219367c4cf160a7b1baf56644113902b2a30f6507d5977b2`。训练仍是 seed 314159、200 组/臂、每组 6 条、15 轮、每步 768 token、10,240 上下文。仅 λ 不同，full=0.2、zero=0，zero 保留即时过程奖励。
- 新远端实验目录 `<实验工作目录>/` 与旧项目分开。仅复用既有模型与环境的只读路径链接。新训练名分别为 `pool-v2-1-verified-v1-full` 和 `pool-v2-1-verified-v1-zero`。启动前旧输出为空、训练锁空闲；本地新输出目录也为空。GPU 工作锁为新目录独立 `.gpu.lock`。
- 17:23:59 北京时间启动 `python3 -B scripts/verified_controller.py train --arm full`。截至本更新，控制器仍在深度哈希、环境和任务 smoke 复核阶段，尚无远端 worker、模型加载、rollout、训练 token 或梯度更新。GPU 实际模型使用计时从远端首次启动 worker 时另行记录。
- 17:02 至 17:28 只读检查时 `nvidia-smi` 反复报告 GPU 利用率 100%，但 compute-app 列表为空，显存为 0 MiB；`dmon` 报 SM 约 15–22%、显存带宽约 3–7%。这是实例外部负载或平台计数器异常的未决现象，不能仅凭 GPU 百分比认定竞争任务。启动 worker 后重新记录功耗、温度、显存、实际 PID 和吞吐；若显存已有占用或训练吞吐/错误表明争用，再停在安全请求边界诊断。平台单价和累计费用不可见。按上一轮 60 题 RTX 6000D 实测线性外推，400 个训练组约 14.48 GPU 小时；32 题主评加 9 题储备、三模型同条件预计约 2.63 GPU 小时。含 25% 规划余量约 21.38 小时，不含额外排障；不含条件尚未满足的第二评估种子。
- 预先建立本轮独立评估记录 [evaluation-plan.json](results/pool-v2-1-verified-v1/evaluation-plan.json)，不改旧清单与结果。它把 32 题主留出和 9 题独立储备列开，主评预算为 15 轮、10,240 上下文、768 token、温度 0.6、每题 4 条、seed 824321。旧基座轨迹已逐条按同一问题、顺序、种子和完整工具轨迹核验，分别 32 组和 9 组，均为同一初始策略 `eb617f2efd700f1474fda3b0ba3951fbffe4553d9bd6a6be0b3b8772a40a68dc`。本轮只在新模型训练完成后评估 λ=0.2/0 两个权重，主集和储备集分开报告。储备仍属历史留出，不称为全新基准。不得用成绩改变题单或选检查点。
- 当前阶段日志为 `logs/pool-v2-1-verified-v1-full-20261216T172359.log`。评估计划当前 SHA256 为 `9f91a4eaa4a47ed9d2fc65ca7e6961c55c1608a77d96823e2f7a643d6f205147`；GPU 采样追加至 `results/pool-v2-1-verified-v1/gpu-telemetry.csv`。恢复先检查本地进程、控制器/实验锁、日志末尾及远端 `runs/`，沿用同一版本和远端目录。不得复用旧扩展训练目录或覆盖旧检查点。控制器、训练数据和模型文件均已在启动检查里作哈希锁定。
# SWE-MILE 单卡项目交接

## 2026-12-16 13:08 北京时间 · 最新交接，训练前本地审计已完成

**停在云端启动前。** 本阶段仅使用本地 CPU、历史轨迹和脚本化工具动作，未连接云端、调用模型、开启预采样、训练或正式评估。下文旧日期的“最新”仅表示当时状态。现行版本为 **v2.1 / verified-v1**。

- [数据工程与质量控制](docs/data-engineering.md)包含数据漏斗、真实案例、去重、题意审计和复现方式。旧 v2 的 221 道均通过原工程合同。新增核验隔离 7 道语义错位、6 道 F2P 重名。保留 190 个原训练位置，10 题用原储备原位替换，另排除 3 道原储备。现有 [208 道候选、64 仓](results/pool-v2/v2.1/summary.json)，[共同训练 200 道](configs/split-pool-v2-1.json)，另留 8 道训练储备。单仓最多 9 道训练题。11 题曾更新，2 题只出现历史奖励差异，15 题有观测无差异，172 题没有有效模型记录。详见[替换明细](results/pool-v2/v2.1/candidates.json)、[清单与环境](results/pool-v2/v2.1/manifest.json)及[原始复核材料](data/pretrain-audit/v1/)。
- [异常轨迹与样本利用率](docs/rollout-validity.md)说明官方公式、判定、八种对照、逐条案例和回退。原始 168 组 1,008 条中，严格整组中止会弃 62 组，含实际更新组 30/49。新规则保留可证实的模型语法失败，隔离 19 条未决轨迹，最少 5/6，重新计算动态采样、留一优势与有效响应 token 分母。[离线回放](results/pretrain-audit/v1/replay.json)保留 25 + 24 组、合并 17 个独立 ID、288 条更新轨迹、183,954 个 token。与 v2.1 共同题单相交的旧更新是 29 组、11 题。实际新在线收益、异常选择偏差及每臂 40～60 道更新目标均待验证。
- [数据锁](results/pool-v2/v2.1/lock.json) SHA-256 为 `202a988f26f02bf9ec1572480d10497f46816fe3306e16b3b052174539340a1c`。[双臂协议](results/pretrain-audit/v1/protocol.json) SHA-256 为 `b2ee788bfb968392219367c4cf160a7b1baf56644113902b2a30f6507d5977b2`。原 v1、v2 和上游代码未动。父版 62 份环境指纹、60 组代表基础测试及新版 400 次路由[全部通过](logs/pretrain-release-deep-01.log)。[WSL 测试](logs/pretrain-all-tests-01.log)通过 105 项，缺 torch 跳过的测试与模块在 [Windows CPU](logs/pretrain-windows-cpu-01.log)共通过 4 项。
- **恢复起点**。按[数据文档第八节](docs/data-engineering.md)设置 WSL 环境，运行 `python3 -B scripts/verified_controller.py verify --deep --smoke`。复算用 `python3 -B scripts/rollout_replay.py`，仅打印、不更新记录。正式入口只使用 [verified_controller.py](scripts/verified_controller.py)，两臂分别使用 [full](configs/pool-v2-1-full.json) 与 [zero](configs/pool-v2-1-zero.json)，除 λ=0.2 / 0 外相同。种子 314159，200 组 × 6，单轮，15 轮交互，768 输出，10,240 上下文。λ=0 保留即时过程优势。旧 v2 入口只供历史核验。
- **下一步由用户决定开卡**。旧授权已到期。获得新授权与时长后，按[归档说明](docs/archive-recovery-1215.md)重新取得并校验完整 Qwen/Qwen3.5-4B 权重、依赖和 worker，先验证模型加载与两臂初始状态，再执行冻结协议。不要沿用旧 SSH 授权。旧 [GPU 预算](results/pool-v2/v2/budget.json)约 22 小时含余量，仅供排期，准备、传输和新判定开销需另核。

## 以下为历史进度，原有实验与失败记录保留

## 2026-12-16 12:52 北京时间 · 题意与测试身份复核

原 221 题通过工程检查，另有 [7 道题意与奖励错位](results/pretrain-audit/v1/issue-scope.json)。官方 pytest 摘要按空白拆分，31 题出现截短 ID，按原命令复跑 93 次，另有 6 题的同一 F2P 键对应多条实际用例，列为隔离。其余 215 题通过[完整用例名核验](results/pretrain-audit/v1/target-identities.json)，其中仍包含上述 7 道语义问题。原参考顺序在 APIFlask、pyairtable 触发 7、63 个 ERROR。仅调整动作次序后 15 次编辑通过，保留原失败证据。准备 v2.1 时只从原储备替补，不改变旧题单。日志见 `logs/pretrain-{pytest-probe-01,target-guard-01,target-guard-02,target-guard-03,guarded-paths-01,order-01}.log`。第二次汇总误把二元组当字典，修正后复用单题成功记录，未覆盖旧文件。

## 2026-12-16 12:27 北京时间 · 历史训练回放已定位瓶颈

本地深度锁校验已通过，见 `logs/pretrain-v2-deep-1216.log`。历史全量离线预检复现 49 个更新组中 30 个会被 v2 组级异常中止。单条证据审查后，926 条全程完整，63 条有可独立证实的模型语法错误，19 条原因未充分确定。另在旧 scale 沙箱核验了 [21 条轨迹](results/pretrain-audit/v1/exception-rechecks.json)，38 个异常状态、21 个终局复现，未据此放宽接纳标准。选用最少 5/6 的独立入口，待完成回归和端到端核验。未动冻结文件、未开 GPU。

## 2026-12-16 12:16 北京时间 · 训练前离线审计进行中

本阶段只用本地 CPU，未开云端或模型。保留 v1/v2 锁、题单、训练代码和 49 次历史更新。重新读取两个 scale 臂的 168 个训练组，82 条轨迹曾出现缺测，其中 37 条在终局恢复完整收集。正在核验原因、可用信号和双臂入口。旧版逐次严格检测会提前中断组，审计完成前不启动新训练。

## 2026-12-16 01:53 北京时间 · v2 本地数据已冻结，等待用户决定是否开启 GPU

**本节为最新交接。** 累计复查 746 个去重 ID，293 道通过双轮严格合同。最终 [v2 候选](results/pool-v2/v2/candidates.json) **221 道、65 仓**，共同 [训练清单](configs/split-pool-v2.json) **200 道、65 仓**，单仓至多 10 道，另有 21 道训练储备。v1 全部 105 道原封保留，114 项锁未变。v2 复用原选题 103 道，旧配额储备 4 道，本轮严格新增入选 114 道。v1 的 icontract-236、RDT-661 本轮因奖励错位与题面泄漏分别排除。4 道敏感性不入池。

- v2 独立验收 312 道，452 次尝试，137 道通过。此前失败后挽回 86 道，其中 68 道最早有明确工程故障，60 道最终入池。末轮单位尝试入池率下降，已有充足储备，暂停继续扩张。问题、处理与失败案例、量化对比及恢复命令见 [v2 技术记录](docs/local-pool-v2.md)，另见 [统计](results/pool-v2/v2/summary.json)、[逐题证据](results/pool-v2/v2/manifest.json)、[批次](results/pool-v2/v2/batches.json)、[预算](results/pool-v2/v2/budget.json)。
- 200 道中紧凑 56、中等 124、宽范围 20，多 F2P 88，多文件 59。共同清单历史更新去重 11 道，另 2 道 A pilot 出现终局差异，175 道尚无模型观测，12 道已有观测但无差异。按当前更严格的中途收集要求回看，11 道中 7 道至少有一组完整历史更新。实际每臂 40～60 道独立更新仍待训练确认。旧 60 道各 84 组、各 58 组全败、各 15 道更新，分别 25/24 个更新组、50/48 步。
- 本轮只用本地 CPU。221 道均有 15 轮、768 token、上下文 10240 内的真实工具编辑路径，逐步检查累计 694 次，26 道中途有部分目标进展。仅是已知答案的离线验收。01:53 完成深度复验，1498 个直接哈希、62 份依赖指纹、60 组环境与适配器基础测试、双臂 400 次无模型入口分派全部通过。WSL 74 个测试通过，另 1 个 PyTorch 单元测试在 Windows CPU 单独通过。日志在 `logs/v2-{staging,tests,windows-cpu-test,dispatch,deep-smoke}.log`。[锁](results/pool-v2/v2/lock.json) SHA256 为 `4da7ac458b97f3f8a4c8c02ac56908e2c7d25bbe8d8ec3576d3b7cf98273df2a`。保留 WSL 依赖树、历史原件和 `data/pool-v2/frozen-v2`，不再次发布。
- 恢复时在 WSL 按技术记录设置环境，执行 `python3 -B scripts/v2_controller.py verify --deep --smoke`。训练配置仅 lam 为 0.2 / 0，种子 314159，单轮每臂 200 组，k=6，最多 1200 条/臂，λ=0 保留过程优势。新估算单张 RTX 6000D 训练与消融 14.48 小时，主评和补评共约 3.03 小时，含余量约 22 小时，另计准备和传输。旧服务器时限不沿用。待用户明确开启新 GPU、确认授权并核对 Qwen3.5-4B 完整权重与环境后才可启动。本轮未连接云端、未进行新模型采样、训练或模型评估。

## 2026-12-16 01:09 北京时间 · v2 复核重点转向训练预算

本节优先。首批 223 道均完成真实工具动作重放。追加题面复审、独立用户环境补测、重新执行限仓规则后，试排 220 道、65 仓。保留所有 v1 输入，v2 对原题也可单独排除。初次预算检查 211/220，8 道超编辑轮数、1 道超单步 token。调整纯离线编辑顺序与参考改动范围后已有 7 道恢复。后续只从有合格证据的任务冻结新题单。详见 [v2 日志](docs/local-pool-v2.md)。不连接服务器或调用模型。

## 2026-12-16 00:52 北京时间 · v2 试排 223 题、65 仓，正在离线检查

当前优先本节。候选已越过 220 道，真实 `edit_file` 重放前 128 道通过，仍未正式冻结。两臂拟共用 200 题，其余仅作储备。验证过程不加载模型、不更新参数。保留 v1 及其锁、数据、配置。过程和恢复命令见 [实验记录](docs/local-pool-v2.md)。

## 2026-12-16 00:31 北京时间 · v2 首次试排超过 200

**当前以本节为准。** 00:30 试排 203 题、57 仓，含原 105，最多 10 题/仓。新增任务仍在复核，尚未冻结或启动模型。继续寻找高收益工程挽回点并准备共同 200 道训练入口。参见 [过程与恢复](docs/local-pool-v2.md) 和 `logs/v2-selection.log`。新旧数据、环境和配置分开保存。

## 2026-12-16 00:04 北京时间 · v2 已越过 150 道

以本节优先。试排 170 道、51 仓，含 v1 全部 105 道。单仓上限 10 道，69 道多 F2P、49 道多文件。未冻结，距离 200 仍有缺口。继续在本地复查未完成的归档、旧 Python 和 pandas 兼容性等问题。无新采样和训练。v2 详细进度见 [日志](docs/local-pool-v2.md)，先查 Windows 和 WSL 队列，再查 `logs/v2-selection.log`。

## 2026-12-15 23:45 北京时间 · v2 本地增量复核中

**本节优先。** v1 的 105 道和 114 项锁定输入保持原样，新目标为 200～250 道、50 仓以上，单仓约 5%。仅本地 CPU，无新模型采样、云端连接、训练或正式评估。旧授权不沿用。新增 1174 道可复查库存中 759 道未处理，415 道有旧失败记录。首批 cfn-lint 与 PyBaMM 共 19 道通过双轮三态，仍须验证编辑、题面、重复和仓库上限，不能直接与 105 相加。进度、失败复测及恢复方式见 [v2 日志](docs/local-pool-v2.md)。

---

## 2026-12-15 23:15 北京时间 · 本地准备完成，等待新授权

**以本节为准。已冻结 [共同训练题单](configs/split-pool-local.json) 105 道、34 仓库，每仓最多 9 道。** 本地筛选已停止。未连云端、未做新模型采样、训练或评估。下一步需用户开启 GPU 并确认新授权与时限，旧授权不沿用。此前归档和历史记录保留在下方。

- 本轮及继承的候选去重 540 道，严格 121 道，另 4 道仅敏感性。复查旧训练 60 道，35 道满足本次更严的仓库边界。合计复查 600 道，156 道通过双轮合同，155 道可编辑复核通过。去重、题面和跨度审查及仓库上限后选入 81 道非旧 scale 题与 24 道复用题，含 41 道多目标题。复测挽回 41 道，其中 31 道入选。A/B 原始严格 12/73、10/227，含挽回分别为 24、15。8 道云端静态题已全部在本机执行，0 道严格。
- 旧两臂各 60 题 84 组，λ=0.2 和 λ=0 分别 25/24 个更新组、50/48 步，各 15 道更新，合并 17 道。新清单中 11 道有历史更新、另 2 道 A pilot 有成败差异。新训练有效覆盖仍未知。旧更新组出现编辑后缺测，新入口将整组隔离，可能明显减少有效更新，须单列审计。λ=0 仍保留过程优势。
- [筛选与恢复说明](docs/local-pool.md) 汇总批次、失败诊断、历史复盘及完整命令。[汇总](results/pool-local/v1/summary.json)、[逐题证据](results/pool-local/v1/manifest.json)、[锁文件](results/pool-local/v1/lock.json) 已落盘。按说明在 WSL 设置环境后运行 `python3 scripts/pool_controller.py verify --deep --smoke`。本次 105 道加载、15 环境指纹与各抽 1 道基础测试通过，30 项单测通过。完整训练接入尚未上机验证。两臂单轮共同题单，只变 λ，不能直接绕过控制器启动 mile.run。

---

以下是按时间倒序保留的现场记录。旧状态与操作命令仅供追溯。

## 2026-12-15 23:07 北京时间 · 筛选执行结束

已停止扩展，156 道双轮严格题中 155 道通过可编辑范围核验。16 个涉及的依赖目录已生成内容指纹。正在做最后的质量取舍、共同题单与离线检查。仍无新的模型采样或训练。

## 2026-12-15 22:59 北京时间 · 本地质量复核中

已核实 B 续跑完成。C1/C2/C3 和补测已结束，旧 60 题按更严的历史留出仓库边界仅 35 道可复用。合计 135 个双轮严格 ID，89 个全部改动可编辑，45 个只保留可编辑实现后通过，1 个未通过。仍需排除题面直接含修复方案、重复问题及不适合训练的题目，再冻结共同清单。详见 [本地筛选记录](docs/local-pool.md)。仅本地 CPU，禁止新预采样、连接云端或开训。

## 2026-12-15 22:43 北京时间 · 本地候选准备

用户已解除数据筛选暂停。新要求取代下文旧安排。本阶段只做本地 CPU 数据筛选与训练准备，无新预采样，无正式训练，不连云端。目标为至少 80 道独立高质量候选，实际更新留待后续确认。原归档基点 `6e7a4b9`，历史实验文件保持原样。

已完成 B 批 227/227，严格 10，1 道慢测排除。A 严格 12，独立环境补测另有 2 道，4 道敏感性继续隔离。新增 C1 通过 27/66。共 51 个严格题 ID，仍须统一复查、去重并控制仓库占比。环境修复 light1 和 C2 已启动。步骤和恢复命令见 [本地筛选记录](docs/local-pool.md)。旧归档后的新增文件及本文变化会使原快照整目录核对出现预期差异，请按原快照逐项核对冻结实验。

> **最新状态见[归档收尾](#archive-final)。** 正式实验已结束，筛选已暂停。下方按时间保留历史现场，早期运行命令和时间授权不代表当前安排。

**2026-12-15 15:57 北京时间。** 主面板、等更新组对齐、9 题独立补充和第一轮离线核验完成。按 [冻结协议](docs/scale-study.md) 继续第二评估种子，尚未完成全部条件性检查。未新增训练。代码基点 `cd9eeb1`，上游 `346d852`。旧交接原文保存在 [历史快照](docs/scale-history-1215.md)，时间与状态以本页为准。

**16:22 北京时间续记。** 未触碰正在运行的评估输入、配置或权重。第二种子进程仍在执行 λ=0.2 长预算臂，日志已进入第 3/10 个新增主面板任务。B 批仍在验收，51/227 条已有记录完成首轮与复核流程，其中严格合格 1 条。按缺依赖、导入/收集异常、归档获取失败、三态失败分开归类，快照见 `results/next-pool/b-environment-diagnosis.json`。针对其中缺依赖的只读锁定分析显示若干候选仓库仅声明宽版本范围，尚未把它们判作可补测或任务失败。GPU 后续阶段仍按冻结时间门槛串行执行。

## 资源与现场

- 仅授权原 RTX 6000D，至 **12 月 16 日 00:51**。当前控制端和远端保护时间均为 00:35。15:53 实测原实例可用，平台账单和单价不可见。用户决定关机。不得另租 GPU、增加费用或调用新 API。结束长时间不用即通知。不要启动竞争任务。
- 唯一 GPU 会话 31647 自 15:54 执行 `python3 scripts/scale_repeat.py run`，成功后串行 `python3 scripts/scale_gradient.py run`。第二种子时间门槛 3,773.44 秒，启动时余 31,223.84 秒，见 [预算记录](results/scale-repeat/budget.json)。前序交接把必做面板已完成误写成全部完成，配置和代码复核发现三个条件性阶段未决。已通知用户更正先前关机建议。原检查点、任务与配置不动，第二种子新目录 `runs/scale-repeat/`。无论分数如何，复核梯度后按原顺序和独立时间门槛补两臂短预算，另存新证据。结束后核对所有实际完成面板。
- 本机 WSL 进程 50243 正在按冻结清单验收 B 批，日志 `logs/next-pool-b.log`。截至 15:55 仅 43/227 首检，至少 1 道通过复检，持续更新。瓶颈是网络和环境依赖。不要并发写同一份记录或把清单长度当作合格数。

## 结果及口径

| 32 题各 4 次 | 原始长 | λ=0.2 长 | λ=0 长 | 原始短 |
|---|---:|---:|---:|---:|
| 指定测试成功尝试 | 17/128 | 23/128 | 29/128 | 15/128 |

完整回传相对原始长预算 +4.69 个百分点，任务配对区间 [−2.34, 11.72]。相对 λ=0 为 −4.69 个百分点 [−12.50, 3.91]。未证实回传提高修复率。等 **24 个更新组即 48 个优化步** 后三方 17、24、29 次成功。9 道独立补充为 1、2、1 次成功，各 36 次。详见 [主结果](results/scale-study/summary.json)、[对齐](results/scale-matched/summary.json)、[补充](results/scale-reserve/fresh.json) 和 [离线证据](results/scale-evidence/summary.json)。49 份扩展检查点及优化器存于 `artifacts/scale-{full,zero}/step-*/`，最终为 025 和 024。训练过程中曾有 27,513 个回复 token 收到跨编辑信用，不能把信用覆盖量等同于因果收益。

| 每臂 60 题、17 仓库、84 组 | 更新题 | 更新仓库 | 更新组 | 优化步 | 回复 token | 训练 GPU 小时 | 组/小时 | 独立题/小时 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| λ=0.2 | 15 | 11 | 25 | 50 | 93,247 | 3.161 | 7.91 | 4.75 |
| λ=0 | 15 | 10 | 24 | 48 | 97,122 | 3.240 | 7.41 | 4.63 |

训练 GPU 小时采用两次独占单卡训练启动至正常结束的时间戳之和，含工具等待和加载，不含开发和评估。回复 token 不乘 PPO 轮数。首遍两臂有 10 题共同更新、并集 17，重试后交集增至 13，并集仍 17。旧开发与训练题号不同但重合 5 仓库，两者均与正式评估仓库隔离。新训练池排除这 5 仓库、全部留出仓库及重复内容。

## 数据质量与失败

- A 批冻结 73 题，12 道严格合格来自 8 仓库，4 道敏感性仅独立存档。45 个基础执行排除含 32 个明确缺导入、2 个写权限、11 个其余执行问题。新锁定环境的 PyQuil #383 和 Ecosystem #159 各两轮 1/0/1 通过，保留原失败标签。B 批截至 15:50 首 40 条中 29 条缺模块、3 条下载失败、4 条收集或导入失败、1 条其他执行问题、2 条三态不符、1 条通过。均不能当作模型难度。
- `next-pilot-a` 在 14:39 至 14:49 对 8 道不同仓库严格题做基座预采样。7 道完成，共 28 条轨迹、10 次成功。Loguru #1304 第 6 轮后环境异常，只有截断命令串，未保存完整轨迹，不计零分。2 题组内成败不同，1 题全过，4 题全败。7 题读到相关文件，4 题读且改。全部只有 1 个 F2P，严格部分修复不可观测。7 题均时 63.38 秒。分析修复错误导入、重复字段及异构 CSV，旧分析曾用 scale 环境，须在 next 原锁环境复核。详见 [筛选复盘](docs/next-data.md)、[预采样明细](results/next-pilot-a/task-features.csv) 和 [平行补测](results/next-pool/dependency-repair/)。
- 后续先按冻结顺序完成 GPU 补充检查。训练侧以严格合格为输入，先基座预采样，再做原筛选与难度筛选四格小试，各保留 λ 对照。只有独立有效更新和时间效率改善才扩大。预采样成本单列。禁止使用主评估调参。

## 交接检查

从根目录进入 WSL。先查锁和未完成的阶段。连接参数只通过授权环境传入，见 [复现操作](docs/reproduce.md)。不要覆盖已完成阶段。

```bash
tail -n 2 logs/secondary-*.log logs/next-pool-b.log
flock -n runs/.paired.lock true && echo free || echo active
flock -n runs/.guided.lock true && echo free || echo active
git status --short
python3 scripts/provenance.py --output scale-evidence --check
```

[项目方案](SWE-MILE小模型复现项目方案.md) · [原论文](SWE-MILE.pdf) · [算法](docs/method.md) · [工程难点](docs/engineering.md) · [扩展时间线](docs/scale-log.md) · [早期研究](docs/original-results.md) · [行为案例](docs/cases.md) · [面试备忘](docs/interview.md)

**16:34 北京时间续记。** 已按本次要求重新检查 HANDOFF、运行日志、进程及资格文件。第二种子评估的 base 与 λ=0.2 已各完成 10/10 个新增主面板任务。λ=0 正在第 3/10 题，前两题已完成。GPU 评估仍按原序运行，输入、检查点和种子未改。B 批现为 56/227 道有资格记录，严格双轮合格仍为 1。B 分类快照为 43 缺依赖、6 收集/导入、3 归档获取、2 三态合同不符、1 未决执行、1 严格合格，见同名诊断 JSON。归档预取进程仍在本机下载。

本次只读数据盘点确认，锁定 Python 源有 1,952 道，官方筛选后 887 道。去掉 391 道旧用或封锁任务、254 道测试合同不符及 2 道重叠后，库存为 1,305 道、335 个规范仓库。A、B 两个候选清单共 300 个不同任务 ID、246 个规范仓库，跨批仓库重叠 19 个。A 严格 12 题、8 仓库，另有 4 道敏感性题。平行依赖复测额外产生 2 道严格任务，B 当前另有 1 道严格任务。合并后目前是 15 个严格任务 ID、10 个仓库。对六个既有开发/留出分片逐仓库检查，没有候选仓库与其评估仓库重叠。

现有基座预采样仅覆盖 7 道严格题、28 条轨迹、10 次终局成功。2/7 题出现成败混合，部分 F2P 信号受每题目标数限制。故目前 15 道环境严格题不能都记为有效训练信号候选，80 题/臂门槛尚未接近。实际配置已核实为同一 60 题清单的 λ=0.2 与 λ=0 对照，长设置为 15 轮、10,240 上下文、768 新 token、K=6、训练温度 1、学习率 5e−5、2 个 PPO epoch 和动态筛选。下一轮未启动。

远端 16:27 的单次只读采样显示 RTX 6000D GPU 利用率 0%，Python 进程占用 13,442 MiB，报告显存总量 85,651 MiB，CPU 负载均值为 36.07。该快照不足以判定瓶颈，也不据此调并发。正式评估结束后再取连续资源样本并分析吞吐。

**16:40 北京时间续记。** 第二种子日志已推进至 λ=0 第 3 题，GPU 评估仍正常采样。B 批资格文件暂未超过 56 道。只读资源序列保存于 `logs/scale-eval-telemetry-1215.csv`，6 个样本覆盖 16:36:28–16:39:10。GPU 利用率在 25%–66% 之间，显存占用 12,371–14,191 MiB/85,651 MiB，功耗 136–217 W，温度 41–43°C；CPU load average 为 25–44，内存可用约 684–688 GiB，采样时 I/O wait 为 0。波动反映任务正在使用 GPU，单段样本尚不能识别整体瓶颈。未改资源配置或启动并行计算。

执行新增诊断代码单测时，初次使用系统 Python 得到 `No module named pytest`。按项目 next 依赖环境补上 `tools-deps` 与脚本路径后，`tests/test_next_diagnostics.py` 和 `tests/test_next_requalify.py` 共 5 项通过。该失败仅是测试启动环境错误，没有改变候选记录。

**16:46 北京时间续记。** 数据分类脚本的严格合格数口径已修正。此前它只按首轮 `eligible` 标志计数，把两道重复验证超过 8 秒的 mkosi 任务混入严格合格，因而 A 的旧快照显示 14。已把旧快照单独保留为 `*-environment-diagnosis-pre-precision-fix.*`。新口径使用最终双轮资格表、独立复核文件和慢测门槛，确认 A 严格 12、敏感性 4、慢测排除 2、目标测试合同仍失败 1。B 当前 56 条，严格 1。没有改写任何资格原始记录。新增的分类单测和全部 `tests/test_next_*.py` 共 22 项通过。

**17:59 北京时间续记。** 已重新核对活动任务。`scale_interaction.py run` 的冻结检查通过，配置、题单、种子、策略哈希和检查点均保持原样。单臂启动门槛为 1,964 秒。首次启动只因 WSL 读取 Windows 密钥权限失败，预算决策和错误日志保留，未生成评估轨迹。随后使用 Windows OpenSSH 的 WSL 调用方式，λ=0.2 短预算评估已正常运行。远端 GPU 在 17:55 检查为 45% 利用率、14,311 MiB 显存。B 批筛选仍在运行，17:57 文件复核为首轮 85/227、独立复核 1 道。

云端 `cloud-cpu1` 首批候选已固定为 8 道/8 仓库，与 A/B 选中仓库及既有训练、开发、主评估和补充评估 split 零重叠。筛选池 36 道/32 仓库。静态归档扫描已在远端专用目录以单进程、低优先级开始，首道归档通过固定提交路径与完整性检查。远端缺少 `bwrap` 且内核禁止相关 namespace，故本批没有执行仓库代码、依赖安装或测试，不能计作严格合格或训练信号。明细见 [云端筛选记录](docs/cloud-screening-1215.md)。
**18:25 北京时间续记。** 冻结短预算 2×2 评估已按原配置、种子和模型完成，结果写入 `results/scale-interaction/summary.json`。32 道题、每臂 4 次，环境错误为 0。原始基线成功尝试 15/128，λ=0.2 长训练短预算成功 18/128，λ=0 长训练短预算成功 14/128。长减短的题级交互为完整回传相对基线 +0.0234（配对区间 −0.0469 到 0.0938），无回传相对基线 +0.1016，完整回传相对无回传 −0.0781。全部区间跨零，不能据此声称长程回传带来收益。短预算结果与训练后长预算结果均保留，未据中途成绩修改权重或题单。

云端静态第一批 8 道任务已结束，6 道归档和元数据检查通过，2 道为工程性静态错误。总墙钟 1,632.1 秒、进程 CPU 2.1 秒、静态吞吐 17.65 题/小时。`sappelhoff__pyprep-156` 是传输中断，`pmeal__openpnm-378` 是归档根目录命名差异，均未运行代码或测试。两个任务已建立独立 retry manifest 和输出目录，原始错误不改写。当前严格合格、敏感性候选、有效训练信号和模型采样仍均为 0。
**19:02 北京时间续记。** 云端静态 retry 也已停止。`sappelhoff__pyprep-156` 三次固定归档传输后仍遇 `ChunkedEncodingError`，累计部分下载 16.6 MB、耗时 1,971.0 秒。`pmeal__openpnm-378` 随后下载在约 640 KiB 处超过 30 分钟没有进展，停止时没有生成任务结果。原始部分文件、retry manifest、远端日志和本地汇总均保留在 `results/next-pool/cloud-cpu1-{retry-manifest,retry-summary,static-retry-remote.log}.json/log` 对应位置。两个任务仍属于静态工程失败/未完成，严格合格、敏感性候选和有效训练信号均为 0。

GPU 评估已全部结束，远端 19:00 只读检查为 0% 利用率、0 MiB 显存，没有新的 GPU 工作。已通知用户可以关机，未代关机。后续不再启动新的云端任务，除非用户重新授权并确认继续租用。
**19:09 北京时间现场核验。** 已从远端回收 `cloud-cpu1` 静态逐题结果和 summary。最终 8 道中 6 道归档/元数据静态通过，2 道工程性失败，第一批总墙钟 1,632.1 秒、CPU 2.1 秒、17.646 题/小时。静态通过不等于三态合格，因无隔离环境，严格合格、敏感性候选、有效训练信号和 GPU 采样均为 0。云端无 `mile.worker`、静态脚本或其他模型进程，GPU 0%/0 MiB。B 批原进程已退出，最后现场文件为首轮 111/227、独立复核 2，道具和原始日志均保留。


## 2026-12-15 21:56 北京时间归档交接

### 运行与实验状态

- 新训练、评估和候选筛选均已暂停。本机 WSL 中 27 个实验锁均可获取。云端无项目训练、评估或筛选进程，两把云端筛选锁空闲。没有新开 GPU 工作，也未关机。
- 正式训练、冻结评估、第二评估种子的补充评估和离线复核已完成。扩展长程回传臂用 60 题形成 25 个更新组、50 个优化步，λ=0 对照臂用同一 60 题形成 24 个更新组、48 个优化步。每臂 15 道独立题实际进入更新。只读梯度复测未达到预设梯度范数容差，没有改动任何权重。
- 主面板和短预算交互结论见 `results/scale-study/summary.json`、`results/scale-interaction/summary.json`、`results/scale-repeat/summary.json`。所有阶段沿用冻结题单、种子和评估口径。主评估没有用来调参或选检查点。

### 筛选数据状态

- A 阶段 8 道 pilot 中 7 道完成 28 条基座轨迹，10 次终局成功。2 道出现组内奖励差异，3 道有任意 F2P 进展，严格部分修复为 0。第 8 道环境异常导致轨迹不完整，未按失败计数。严格合格任务仍须与敏感性题分开。
- 云端静态 8 题中 6 道只通过归档与元数据检查，2 道是归档传输或目录命名工程错误。无代码测试、严格合格、敏感性题、模型采样或训练信号。
- B 阶段目标 227 道，停止快照首轮与复核记录 137 道，严格合格 4 道、敏感性 0、待复核 0、未处理 90。分类为缺依赖 109、归档获取失败 7、三态合同不符 5、导入或收集失败 10、未解决的测试执行异常 2。所有 4 道严格题也尚未进行基座采样，因此不计为有效训练信号。见 `results/next-pool/b-stop-snapshot-20261215.json`。
- 主要瓶颈仍是严格环境合格且基座采样能形成有用成败差异的独立任务不足。下一轮训练门槛仍为每臂至少 80 道去重、质量复核通过且具有有效信号的任务。当前数量远低于门槛。

### 云端回收与本地完整性

- 云端项目必要文件映射 513 项全部按远端大小和 SHA256 复核一致。包括 98 个检查点目录的 490 个文件，以及 23 个代码和日志文件。26 个 `cloud-cpu1` 筛选文件也全部复核一致，其中 11 个新回收，15 个与本地原件相同。明细在 `artifacts/cloud-recovery-20261215/` 和 `results/next-pool/cloud-cpu1-recovered-20261215T2013/`。
- 本地 98 个检查点的 LoRA 配置、LoRA 权重、审计文件和优化器状态共 392 个文件，离线完整校验通过。云端映射另外核对了每个检查点的 README 等共 490 个文件。未加载优化器或启动模型推理。
- WSL 依赖缓存 `${HOME}/.local/share/swe-mile-next` 共 25,420 个文件和 700,552,660 字节，完整重哈希与 `tmp/wsl-cache-inventory.json` 一致。云端 venv 本身仍在远端，没有复制回本机。云端总文件清单记录了 8,394 个远端 venv 文件及其哈希。本地依赖恢复说明见 `docs/reproduce.md`。
- `configs/`、`results/`、`runs/` 和 `logs/` 的 464 个 JSON 文件中，463 个可解析。原有空文件 `logs/first-grade-v2.json` 保留并在清单中标为 0 字节，不可解析。
- Windows Python 运行 next 数据测试时因缺少 Linux `fcntl` 模块而在导入阶段失败。切换到项目 WSL 环境后相关 22 项测试全部通过。该环境问题未改写筛选产物。

### 基座模型与权重决策

项目的基座模型为 `Qwen/Qwen3.5-4B`，明确不是 `Qwen3.5-4B-Base`。固定 Hugging Face revision 为 `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a`。`config.json`、tokenizer、chat template 和 safetensors index 五个小文件已逐一匹配脚本内固定 SHA256。

按用户决定，2026 年 12 月 15 日 21:43:53 停止两个原始权重分片的回收。两份完整权重均未下载完成或组装。停机时保留 112 个完整分块记录、14 个未完成片段和既有前缀，未重新哈希或上传。目录为 `tmp/model-parts-20261215/`、`tmp/model-chunks-1215/` 与 `tmp/model-recovery-20261215/`，均在 Git 忽略范围内。完整权重的预期大小和 SHA256 记录在 `scripts/model.py` 与 `artifacts/cloud-recovery-20261215/model-transfer-stop.json`。`python3 -B scripts/model.py --metadata-only --check` 已验证所有五个小文件，不读取权重。

### 归档与下一次恢复

归档脚本 `scripts/archive_manifest.py` 以独占写入方式生成完整本地清单 `artifacts/archive-inventory-20261215.json` 和便携摘要 `results/archive-manifest-20261215.json`。完整清单记录文件路径、大小、SHA256 或明确的未验证状态，覆盖源码、配置、任务清单、split、结果、日志、98 个 checkpoint、模型小文件、依赖缓存索引和保留的临时块。临时模型块只登记现有传输日志中已有的哈希，未重新读取块内容。

恢复前先从本机根目录确认进程、锁和版本状态，再在 WSL 使用以下离线命令。它们不启动训练或评估。

```bash
cd /path/to/Coding-Agent-RL
export MILE_CACHE="$HOME/.local/share/swe-mile-next"
export PYTHONPATH="$MILE_CACHE/tools-deps:$PWD/SWE-MILE:$PWD/scripts"
python3 -B scripts/model.py --metadata-only --check
python3 -B scripts/checkpoints.py --offline full01 full02 guided01 noback01 noback02 pilot01 scale-full scale-zero
```

下阶段固定继续本地 CPU 候选整理、依赖诊断、严格三态复核和 3–4 条基座预采样。只有满足质量门槛且证明有效信号后，才考虑下一轮公平的 λ=0.2 与 λ=0 对照训练。现在无需继续使用云端 CPU。用户自行决定云端实例何时关机。

详细交接见 [归档恢复记录](docs/archive-recovery-1215.md) 与 [云端候选筛选记录](docs/cloud-screening-1215.md)。

<a id="archive-final"></a>

## 2026-12-15 22:29 北京时间归档收尾

本节更新 21:56 的交接。当前无项目作业，无需继续使用云端 CPU，未代关机。Windows 和 WSL 均未发现项目训练、评估、筛选或下载进程。WSL 中 27 把运行锁和两份回收目录中的 4 个锁文件均可独占获取。云端最后只读检查无残留项目任务。

- 已补回云端虚拟环境，8,390 个普通文件逐项匹配大小和 SHA256，4 个符号链接逐项匹配目标。另有 513 项项目文件、26 项筛选文件和 5 个基座小文件已核对。所有 98 个检查点的 LoRA、配置、优化器与审计均在本地。原始基座的两个分片按用户决定暂缺，临时块为“本地存在但未重新校验”。保留历史空日志 `logs/first-grade-v2.json`。
- 本地完整清单为 `artifacts/archive-inventory-20261215-v2.json`，另有 [便携清单](results/archive-manifest-20261215-v2.json)、[脱敏回收映射](results/next-pool/cloud-cpu1-recovered-20261215T2013/recovery-manifest.public.json) 和本机 `artifacts/wsl-caches-20261215.json`。初版两份清单仅留本地。Git 不包含原始模型、训练检查点、环境、缓存、临时分片或包含连接地址的原件。仅克隆仓库无法恢复全部本地数据。
- 扩展两臂各 60 题，λ=0.2 和 λ=0 分别 25 和 24 个更新组，各有 15 道独立更新题。A 的 8 道 pilot 仅 7 道完成、2 道有组内成败差异，云端 8 道静态候选没有严格合格或有效信号。B 批 137/227 道有首轮记录，其中 4 道进入并通过独立复核，尚未预采样。余下 90 道继续暂停。未将环境失败、静态通过或全成全败组计为有效更新。

下次先从保留原件的本机根目录运行 `git status -sb`，检查进程与锁。Windows PowerShell 运行 `python -B scripts/archive_manifest.py --verify`。在 WSL 根目录使用上节环境变量和两条离线命令，再运行 `python3 -B scripts/archive_caches.py --verify` 和 `python3 -B scripts/next_pool.py --help`。WSL 本机只有 `python3`，本次核对了 B 的依赖指纹、固定源分片、计划和 4 道严格题的归档与两轮记录。归档和 next 单测共 25 项通过。

恢复筛选须等用户解除暂停。先看 [B 停止快照](results/next-pool/b-stop-snapshot-20261215.json)、`results/next-pool/b-plan.json`、`results/next-pool/b-dependencies.json` 和 `data/next/b/{first,recheck}/`。依赖一致且无其他写入者时，在上述 WSL 环境中以 `python3 -B scripts/next_pool.py screen b --workers 1` 从未处理部分继续。本次只检查了入口，未执行此命令。优先本地 CPU 筛选、缺依赖诊断和严格复核，必要时再确认云端 CPU 使用。严格验收后方可小批基座预采样，先恢复固定 revision 的权重。每臂至少 80 道去重且具有效训练信号的门槛保持不变，暂不启动新 RL。
