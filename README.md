# Coding-Agent-RL

在一张 RTX 6000D 上，用 Qwen3.5-4B 做仓库级代码修复的在线强化学习。Agent 通过多轮搜索、读取、编辑和测试来修复 Python 仓库。第一阶段检验模型能否在相同推理预算下修好更多留出题，以及 SWE-MILE 的长程信用回传在即时过程奖励之外能否带来额外收益。

**第一阶段已完成。** 最终训练版本 `pool-v2-1-verified-v1` 每臂使用同一份 200 题、64 仓库的冻结清单，各有 39 道独立题产生了经审计的更新。主评估 Full 的平均成功率从基座的 13.28% 升至 22.66%。Full 相对 Zero 的优势在储备复评中反向，现有证据尚不足以确认长程回传的独立收益。

## 训练如何工作

```mermaid
flowchart LR
    A["固定提交、问题和测试合同"] --> B["双轮三态验证与用例身份复核"]
    B --> C["冻结共同清单与双臂协议"]
    C --> D["同题采样 6 条多轮轨迹"]
    D --> E["公开工具交互与隔离副本测试"]
    E --> F["隔离异常轨迹并检查终奖差异"]
    F --> G["合格子集 RLOO 与逐轮里程碑信用"]
    G --> H["LoRA 更新、审计与检查点"]
    H --> D
    H --> I["最后接受的检查点与基座同预算评估"]
```

- **复用 SWE-MILE。** 调用上游的数据校验、pytest 解析、动作事件、里程碑奖励、动态组筛选和 RLOO 留一优势。Full（λ=0.2）在每轮即时势差和格式奖励之外加入折扣后的未来势差，Zero（λ=0）保留即时过程奖励和终局奖励。
- **单卡适配。** 本地 Linux/WSL2 控制器运行受限工具与断网测试。可见工作区与隐藏评分副本分离。模型进程使用 Transformers、PEFT 和 PyTorch 完成采样及在线 LoRA 更新。编辑后的隐藏验证在同一轨迹内同步完成，沿用上游奖励语义。
- **数据和更新审计。** 使用固定提交、依赖指纹与两轮三态验证，检查目标测试身份、P2P 回归保护、题意一致性和编辑可达性。六条轨迹中至少五条可信且终奖有差异才更新。留一基线与响应 token 分母都在可信子集上重算。检查点记录梯度、权重变化、优化器状态和重载校验。

## 第一阶段结果

| 留出面板 | 指标 | 基座 | Full（λ=0.2） | Zero（λ=0） |
| --- | --- | ---: | ---: | ---: |
| 主评估 32 题 | 平均成功率 | 17/128 · 13.28% | 29/128 · 22.66% | 25/128 · 19.53% |
| 主评估 32 题 | 首次成功 / 至少一次成功 | 5/32 · 11/32 | 7/32 · 12/32 | 4/32 · 12/32 |
| 储备复评 9 题 | 平均成功率 | 1/36 · 2.78% | 3/36 · 8.33% | 5/36 · 13.89% |
| 储备复评 9 题 | 首次成功 / 至少一次成功 | 0/9 · 1/9 | 1/9 · 3/9 | 2/9 · 2/9 |

每题尝试 4 次，共用题单、种子和生成预算。两臂使用最后一次接受的更新。主评估 Full 相对基座 +9.38 个百分点，任务配对 95% bootstrap 区间 [+0.78, +19.53]。Full 相对 Zero 在主评估为 +3.13 个百分点，在储备复评为 −5.56 个百分点，两段区间均跨零。两臂各采样 1,200 条轨迹，每臂 39/200 道独立题产生更新。继续改善解题探索和有效更新覆盖是下一步重点。

见 [报告与完整指标](docs/phase1-report.md)、[主评估逐题表](results/pool-v2-1-verified-v1/main/tasks.csv)、[储备复评逐题表](results/pool-v2-1-verified-v1/reserve/tasks.csv) 和 [训练汇总](results/pool-v2-1-verified-v1/training-report-final-20261217t1125/summary.json)。

## 环境与入口

- 控制器使用 Ubuntu 22.04 或 WSL2、Python 3.10、bubblewrap、`flock` 和 `prlimit`。任务使用冻结依赖与 Python 3.8、3.9 或 3.10 的隔离环境。
- 模型机实测为 Ubuntu 22.04、Python 3.12.3、PyTorch 2.8.0+cu128。[控制器依赖](requirements-controller.txt)、[模型进程依赖](requirements-worker.txt) 与 [任务测试依赖](requirements-tests.txt) 分开安装。
- 基座为 [Qwen/Qwen3.5-4B](https://huggingface.co/Qwen/Qwen3.5-4B/tree/851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a) 指定 revision 的后训练版，项目走纯文本路径。[模型下载与核对脚本](scripts/model.py) 固定 tokenizer、模板、索引及两个权重分片的 SHA-256。

在已有项目依赖、上游 checkout 和本地归档的 WSL/Linux 仓库根目录执行以下离线入口。它们不加载模型。

```bash
export MILE_CACHE="$HOME/.local/share/swe-mile-next"
export PYTHONPATH="$MILE_CACHE/tools-deps:$PWD:$PWD/SWE-MILE:$PWD/scripts"
python3 -B scripts/model.py --metadata-only --check
python3 -B scripts/verified_controller.py verify
```

从新 checkout 开始，先按[复现说明](docs/reproduce.md)准备依赖、固定上游和数据。精确恢复 v2.1 还需要本地原件，Git 提供清单、指纹与证据索引。正式训练入口为 `python3 -B scripts/verified_controller.py train --arm full` 和 `train --arm zero`，两臂串行。冻结评估入口为 [verified_eval_queue.sh](scripts/verified_eval_queue.sh)。训练和评估需准备原协议指定的材料以及有效的模型进程授权。完整步骤、分离的恢复目录和只读检查见[复现与恢复](docs/reproduce.md#v21-resume)和[交接手册](HANDOFF.md)。

| 位置 | 内容 |
| --- | --- |
| [mile/](mile/) | Agent 工具、测试沙箱、上游适配、轨迹有效性与 LoRA worker |
| [scripts/](scripts/) · [tests/](tests/) | 筛选、冻结、训练控制、评估、恢复与回归测试 |
| [configs/](configs/) · [v2.1 清单](results/pool-v2/v2.1/manifest.json) | 共同题单、环境指纹链接、实验臂与冻结参数 |
| [results/](results/) · [本地归档索引](results/pool-v2-1-verified-v1/archive-index.public.json) | 可公开的逐题及逐组证据，其余原始文件的相对路径、大小与校验来源 |
| [docs/](docs/) | [数据工程](docs/data-engineering.md)、[轨迹与损失](docs/rollout-validity.md)、[方法沿革](docs/method.md)、[基座复用审计](docs/verified-baseline-audit.md) |

本阶段仅有一个正式训练种子，两个评估面板均来自已有的仓库隔离留出集。测试覆盖范围、任务筛选偏差和全失败组限制了结论的外推。原始数据、第三方源码、运行轨迹、LoRA、优化器和模型文件保留在本地归档或原发布源。详细边界见[实验报告](docs/phase1-report.md)。

## 引用与来源

- Chaoqun Cui、Hao Zhou、Meiqi Chen、Fandong Meng、Wenji Mao，*[SWE-MILE: Asynchronous Potential-Induced Milestone Credit Assignment for Long-Horizon Software Engineering Agents](https://arxiv.org/abs/2609.32631v1)*（2026）。[随仓保留的论文](SWE-MILE.pdf)采用 CC BY 4.0。[官方实现](https://github.com/CcQunResearch/SWE-MILE/tree/346d85233c698227d320e3d14e9fe9df65e223ee)固定在 `346d852`，上游使用 Apache-2.0，并基于 rLLM 与 VERL。
- 任务来自 [PrimeIntellect/SWE-rebench-V2-Filtered-Verified](https://huggingface.co/datasets/PrimeIntellect/SWE-rebench-V2-Filtered-Verified/tree/03cc767ee33126b7fc7890ad57047e9dd6914cca) 的固定 revision。数据、仓库及模型服从各自的发布条款。本文档将上游算法与本项目的单卡适配、数据工程和实证工作分别标注。
