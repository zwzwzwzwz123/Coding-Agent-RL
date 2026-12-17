# 本地训练候选准备

## 最终状态 · 2026-12-15 23:15 北京时间

**共同清单已冻结为 105 道、34 个仓库。** 本机完成数据准备，未连接云端、未调用模型、未使用 RTX 3070。工作负载为下载、解压、pytest、日志与校验和处理，没有需要 CUDA 的步骤。无新增样本奖励或训练结论。

### 题目从哪里来

按首次出现的批次归属。严格列含后续修复，每个 ID 只算一次。下文各批的即时结果只反映该次运行。

| 首次来源 | 复查 ID | 双轮严格且仓库允许 | 冻结 |
|---|---:|---:|---:|
| A | 73 | 24 | 14 |
| B | 227 | 15 | 12 |
| 原云端静态分片，本地执行 | 8 | 0 | 0 |
| C1 | 66 | 31 | 17 |
| C2 | 73 | 15 | 11 |
| C3 | 54 | 15 | 9 |
| 其他本地新增 | 39 | 21 | 18 |
| 候选小计 | 540 | 121 | 81 |
| 旧 scale 训练集 | 60 | 35 | 24 |
| **合计** | **600** | **156** | **105** |

540 个候选覆盖 274 个规范仓库，675 次批次记录含复测，不含旧 60 题。首次严格 80，复测新增 41，其中 31 入选。新增 41 里首次诊断 27 道缺依赖、6 道执行异常、3 道权限问题、4 道三态不符、1 道基础 P2P 不符。仅能把前 27 道明确归为最初缺依赖，不能把所有回收都归因于安装依赖。A 的原始 12 和此前平行环境挽回的 2 道均在累计数中。B 原始 10，补测新增 5。原 8 道静态归档均完成本地验收，0 道严格。A 的 4 道敏感性单列，另 415 道未达标。除 2 道缺归档，538 道有本地源包。首次缺依赖 292/540，最终未通过中 235 仍报缺包，50 道导入或收集异常。失败标签是日志分类，不能推断模型难度。按批次处理的耗时及严格题/分钟见 [summary](../results/pool-local/v1/summary.json) 的 batches，重叠并行时段不能直接相加当墙钟时间。

### 取舍与公平性

- 只读固定 SWE-MILE 源和 Python 分片。逐题与分片校对，保留 filternorm 标记，105 道中 62 道在官方过滤子集，43 道来自其余库存。全体统一执行双轮验收。未按正式评估成绩选题。6 份历史 split 与 6 份历史候选清单合计封锁 103 个 ID、49 个仓库，包括旧 extra.train 开发题。A pilot 虽借用 eval 接口，实际是训练侧。旧 scale 的 25 道因仓库边界排除，不代表旧版本验收失败。
- 156 道严格题覆盖 40 仓。按 ID、仓库别名、仓库与提交组合、规范化题面、补丁和测试补丁、变更行及可编辑内容摘要去重。排除 1 道不可达、1 道重复题面、1 道高度重合修复、2 道仅发布版本、9 道题面已给实现、3 道描述欠明确、1 道仅要求写测试、1 道历史环境不稳、8 道改动跨度风险、2 道关键上下文可能被截断。可编辑性复核只证明存在能过目标测试的改法。另按单仓上限 9 道保留多样性，排除 22 道。相同仓库内优先已有成败差异，其次考虑多目标、适中范围和耗时。缺少模型记录不单独扣分。具体判断与 ID 见 [筛选代码](../scripts/pool_freeze.py)。公开问题仍可能有解法提示，不能排除预训练见过相关内容。
- 最大单仓占比 8.57%。可编辑变更单文件且增删不超过 8 行的有 32 道，其余不超过 3 文件和 60 行的有 64 道，跨度较大的 9 道。41 道至少 2 个 F2P，33 道多文件，36 道验证仅可编辑部分即可通过。规模是难度代理量，不能推断模型成功率。保留两道超过 4800 字符的原题 Moto #6785、Pyomo #2852，核心报错和示例在前段，模型按原接口截断尾部。
- 共同顺序由固定盐和 ID 的 SHA-256 排序，种子 314159，每题偏移 100，单轮全覆盖，取消旧 60 题专用重试。首轮每臂计划 105 组、每组 6 条，最多 630 条，15 轮、768 输出、10240 上下文、温度 1、guided、动态采样、学习率 5e-5、KL 0.001、每更新组 2 个 epoch。仅 lam 不同。**λ=0 关闭反向信用回传，仍有过程优势，不能称纯终局奖励对照。** 不在训练清单内附带评估题。后续冻结单独的评估协议并用相同预算比较。

### 历史训练信号与局限

两臂共 168 个历史组，1008 条轨迹。训练日志与各步 audit 检查 policy 变更、非零权重差、训练 token 和梯度。scale-full / scale-zero 分别训练 93,247 / 97,122 token，各自首轮 14 / 13 道产生更新，重试各新增 1 / 2 道，最终各 15 道。全部历史训练含早期小实验共有 20 道曾更新。早期 full01 有一组虽然 6 条都解出，但提交时机使终局奖励不同，因而分列 success_variation、mixed、updates。

共同 105 道中，旧 60 题复用 24，另有 A pilot 完整记录 4 道，77 道没有本项目模型轨迹。历史 scale-full 入选更新题 10 道、15 组，scale-zero 为 9 道、14 组，去重 11 道。另 2 道 pilot 有组内成败差异，无训练更新。剩余有记录的 15 道未见组内差异，不能用它们或 77 道未采样题推断本次更新数。

只对训练轨迹做离线复盘。两臂各 58 个全败组，各有 54 组至少一次读到参考相关文件，52 / 51 组有相关编辑，27 组具备多个目标，但仅 8 / 9 组出现过完整观测的部分修复。定位到文件后仍常常无法通过测试。参见 [轨迹统计](../results/pool-local/history-traces.json)。

**训练风险**。旧更新组中 17/25 和 13/24 至少一次中途探测或末次测试不完整。对应 58 和 29 次异常观测中，56 和 24 次日志含语法或缩进异常，可能由策略自身编辑造成，不能一概归为基础环境故障。新控制器对漏测、异常退出码、目标全过但完整命令失败保守隔离整组，不把缺失结果记为零奖励。两个训练臂采用相同规则。按此门槛静态过滤旧日志，只剩 8/11 组（分别 8/9 道，入选题并集 7 道）保有完整更新证据。这是历史敏感性核算，未重跑策略，不能当成新实验预期。训练时按组核查 events.jsonl、轨迹、train.json、checkpoint 的 audit，单列异常和未完成组，报告计划分母和共同可比子集，防止幸存者偏差。参见 [缺测复盘](../results/pool-local/history-collection.json)。

### 恢复与核验

在 WSL 项目根目录使用下文四行 export。先运行以下离线命令。不要重开旧筛选批次或复用历史运行目录。

```bash
python3 -B -m pytest -p no:cacheprovider -q tests/test_next_*.py tests/test_pool_local.py
python3 scripts/pool_controller.py verify --deep --smoke
```

实测 30 项通过，105 道逐题加载、15 个环境指纹核对及每环境 1 道基础测试复跑全部通过。记录在 `logs/pool-v1-tests.log`、`logs/pool-v1-verify.log`。普通 `verify` 不执行测试。复核历史可用 `python3 scripts/analyze_pool_failures.py`。冻结程序默认只预览，`--freeze` 为独占发布，已有冲突直接报错。清单文件见 [筛选流水](../results/pool-local/v1/screening.json)、[逐题证据](../results/pool-local/v1/manifest.json)、[冻结锁](../results/pool-local/v1/lock.json) 和 [共同 split](../configs/split-pool-local.json)。manifest 含严格池全部 156 道，必须以 decision=selected 和 split 为准。split SHA-256 为 `92451e215ca745d43d42f84f8a313d845ee47f65ea746bc69fb3caf15aa5bd3e`。

本机保留 `data/archives/`、`data/raw/`、`data/qualification/`、`data/scale/recheck/`、`data/next/`、`data/pool-local/`（含 315 份训练读取副本）、`artifacts/pool-local/wheels/`、`artifacts/dependency-repair/`、WSL 的 `~/.local/share/swe-mile-next*`。依赖指纹绑定本机 Python 3.10.12、bwrap 与依赖树，跨系统不能仅凭版本号认定环境相同。优先沿用本地控制器和云端 worker 分工，原始题库、参考实现和隐藏测试不传给模型。新授权后先确认 Qwen/Qwen3.5-4B 原变体及分片哈希，按原流程另设有效 MILE_WORKER 与带时区的 MILE_STOP_AT。将来唯一训练入口为 `python3 scripts/pool_controller.py train --arm full` 或 `--arm zero`，分开顺序运行，目录为 runs/pool-local-v1-full 和 runs/pool-local-v1-zero。此次未执行这两条命令，未核验远端可用性。

## 2026-12-15 22:43 北京时间

仅用本地 CPU、WSL Ubuntu、Python 3.10 和项目固定 SWE-MILE 版本。无模型采样、无留出成绩读取、无远程计算。输入为训练侧 Python 1,952 道，沿用官方过滤标记与既有库存的 1,305 道、335 个规范仓库。新候选继续排除 49 个封锁仓库及既有划分或重复内容。原 60 题另作历史分析，不能直接并入，部分仓库与旧开发集重叠。

两臂各 84 个训练组，其中各 58 个全败（69.05%）。λ=0.2 为 25 个更新组，1 个全过，λ=0 为 24 个更新组，2 个全过。两臂各更新 15 题，交集 13，并集 17。重试未增加跨臂更新并集。A 旧 pilot 完整的 7 题中 2 题组内成败混合，1 题全过、4 题全败。第 8 题运行异常，不计为全败。7 道都读到了相关文件，4 道修改了相关文件，单目标不能观察严格部分进展。故增加多目标任务同时保留单目标和不同补丁规模。旧结果仅为历史证据。

- B 从停止快照 137 道续跑，8 道缓存小试耗时 18.93 秒，0 道合格。分离归档获取与验收，Windows curl 4 路补齐 30 道，WSL 3 路在 154.59 秒核验 80 道，6 道新增严格题。另两道残片保留，另取完整归档后按原命令完成，结果为 `results/next-pool/b-summary.json` 与 `b-qualification.csv`。最终 10/227，两轮通过但均耗时 21.54 秒的 git-machete #463 按 8 秒上限排除。192 道执行异常不能计为模型失败。
- recover1 复用云端静态分片留在本机的 7 份归档，补回第 8 份及 B 中 7 份完整归档。salmon 固定提交返回 404，covalent 超过 150 MiB，未放宽上限。排除已纳入 B 正常续跑的两题后，retry-archives 复核 13 道，无严格通过。7 份旧失败记录保持不动，静态通过不计有效信号。
- C1 按已适配的仓库和多目标优先次序取 66 道，12 道有缓存。54 道归档耗时 18.61 秒，3 路筛选 228.77 秒，27 道严格合格，含下载约每分钟 6.55 道。该批按仓库挑选，通过率不代表全部库存。C2 扩到其他仓库。新批每题在独立目录中两次执行原三态合同，要求全命令退出码 1/0/1、F2P 全失败/全通过/全失败、P2P 全过、无漏测、两次结果签名相同、六次平均不超过 8 秒。
- 先从缺依赖记录做 light1。按固定提交 Woodwork 的 minimum requirements 锁 importlib-resources 5.10.0、NetworkX 的 decorator 与 nose 下界、traitlets 和 pyairtable 的测试声明、build 的 pep517 与 xarray 任务安装声明选择兼容版本。环境复制到全新目录，只从精确指定的二进制 wheel 安装，不执行任务提供的安装命令。原环境保持不动。版本、wheel 哈希与父环境哈希见 `results/pool-local/env/`。

## 2026-12-15 22:59 北京时间

C2 扩仓只通过 2/73（34.35 秒），转到已证明可用的仓库和小批依赖补测。C3 通过 9/54（131.42 秒）。以下分母含复测，同题不能按批次相加。时间取自各批 screen 日志，不含环境准备。

- light1 5/17，含两个纯版本发布题，后续排除。light2 6/13，light3 0/1，util1 1/11。mk1 0/3 仍有 P2P 问题，aws1 0/8 仍有依赖缺失或收集不全。serde1 2/9，serde2 1/1，保留达到资源上限或慢测的失败现场。
- Narwhals 补 Polars 和 PyArrow 后 frames1 0/10。显式启用声明的 pytest_env 插件后 frames2a 0/3，出现 134/139。保留资源限制，单核亲和性限制原生库并行，frames2b 原题 3/3，frames2c 3/7。async1 明确启用 pytest_asyncio 通过 2/4。meta1 通过 9/12，在隔离副本由静态版本生成包元数据，或只将 flake8 指定日志指向沙箱临时目录，未修改测试和源文件。
- PSyclone 5/8（121.32 秒），其中两题描述相同，必须去重。janitor 0/4（129.26 秒），sacred 1/3（10.27 秒）。慢测和环境故障均不记为模型失败。
- 运行 `python3 scripts/pool_proof.py --workers 3`。双轮合格 135 道含 35 道旧 scale。89 道改动全部可编辑，另 45 道在全新副本仅带回可编辑内容后复核通过。flake8-simplify #110 该复核失败。证据在 `data/pool-local/proofs/`。跨仓隔离、问题去重、题面解法披露与难度分布复查仍在进行。

## 2026-12-15 23:07 北京时间

- web1 4/7。根据固定提交的 setup.py 和 requirements 选 Flask 2.1.3、Werkzeug 2.2.3、flask-cors 和相关依赖。SQLLineage 4/5，另 1 道基础版已不满足 F2P。APIFlask 报 openapi_spec_validator，按照 requirements/tests.txt 固定 0.5.1 和关联包，web2 0/2，补 importlib-resources 后 web3 2/2。types1 2/10，Hydra 使用满足历史要求的 OmegaConf 1.4.1。补 inflection 与 lark 后 types2 0/3，目标从导入失败转为 P2P 不通过，仍排除。
- Moto 使用固定 boto3/botocore 1.34.122，并按 setup.cfg 补 responses 0.25.3、Werkzeug 2.3.8、cryptography 等。两批构建同名 wheel 时锁拒绝其中一方，释放后复用缓存重试成功。aws2 1/4（56.37 秒），旧提交仍缺 sure。选择相近或之后的提交，aws3 10/12（204.82 秒），1 道超时、1 道 P2P 失败。PSyclone 第二批 2/7（241.27 秒），3 道慢测，边际产出下降，结束扩展。
- 最后总计 156 道通过双轮，103 道全部可编辑、52 道可编辑部分足以通过、1 道不通过。逐环境包版本、wheel 哈希、Python、bwrap、deps 目录逐文件内容摘要见 `results/pool-local/fingerprints/`。WSL 同时处理大批目录时一次启动返回 0x8007274c，已完成的 job 有独立完成记录，仅读取工作单独重试。

## 本地复核与续跑

先核对 `logs/pool-*.log`、`results/pool-local/plans/`、`data/pool-local/<批名>/{first,recheck,summary}/` 及 WSL 进程、锁。归档清单与逐题记录采用临时文件独占链接发布，已存在结果不覆盖。计划和测试入口示例在 WSL 项目根目录执行。

```bash
export MILE_CACHE="$HOME/.local/share/swe-mile-next"
export PYTHONPATH="$MILE_CACHE/tools-deps:$PWD/SWE-MILE:$PWD/scripts:$PWD"
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python3 scripts/pool_local.py screen c1 --workers 3
MILE_CACHE="$HOME/.local/share/swe-mile-next-light1" python3 scripts/pool_local.py screen light1 --workers 2
```

先补齐缺失归档可在 Windows 运行 `python -B scripts/pool_local.py fetch c1 --workers 5`。缺少归档的任务保持待处理，核验成功前不计入。新结果均在 `results/pool-local/`，原记录只读。
