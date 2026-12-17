# 复现与核验操作

以下命令均从本项目根目录运行。实际使用 Windows 上的 WSL2 Ubuntu 22.04 控制器和一台远程 Linux GPU 服务器。无需调用第三方模型 API。旧的 SSH 授权有时间限制，重新连接前需取得服务器所有者授权。命令中的 SSH 别名及截止时间均由运行者在环境里设置。

<a id="v21-resume"></a>

## 当前版本 · v2.1 verified-v1 恢复入口

正式实验和评估已经完成。下方各节继续保留早期版本命令。当前版本的 [v2.1 manifest](../results/pool-v2/v2.1/manifest.json) 记录源提交、环境与逐题证据哈希。[数据锁](../results/pool-v2/v2.1/lock.json) 和 [协议](../results/pretrain-audit/v1/protocol.json) 绑定内容。全量运行依赖本地归档，公开版提供 [索引](../results/pool-v2-1-verified-v1/archive-index.public.json) 和 [评估计划公开版](../results/pool-v2-1-verified-v1/evaluation-plan.public.json)。

1. 控制器使用 Linux 或 WSL2 Ubuntu 22.04、Python 3.10、`bwrap`、`flock` 和 `prlimit`，且系统允许用户命名空间。安装 [requirements-controller.txt](../requirements-controller.txt) 到控制器环境，[requirements-tests.txt](../requirements-tests.txt) 用于隔离任务环境。模型进程实测使用 Ubuntu 22.04、Python 3.12.3 和 PyTorch 2.8.0+cu128，配合 [requirements-worker.txt](../requirements-worker.txt)。
2. 准备 `SWE-MILE/` 上游 checkout，固定到 `346d85233c698227d320e3d14e9fe9df65e223ee`。参考 [数据工程的复现入口](data-engineering.md#v21-data-evidence)，恢复冻结的 `data/`、归档 `artifacts/` 及 `MILE_CACHE` 指向的依赖目录。原始源分片及校验值见 [mile/prepare.py](../mile/prepare.py)。使用[索引](../results/pool-v2-1-verified-v1/archive-index.public.json)中标出的本地评估计划、题意审计和早期 pilot 表原件做完整校验。公开副本可用于阅读。

   上游协议绑定文件的原始字节。若需要在新目录重新获取上游，使用以下命令保留当时的 CRLF checkout。既有上游目录应先核对哈希；不要在原归档中转换换行。

   ~~~bash
   git clone -c core.autocrlf=true --no-checkout https://github.com/CcQunResearch/SWE-MILE.git SWE-MILE
   git -C SWE-MILE checkout --detach 346d85233c698227d320e3d14e9fe9df65e223ee
   ~~~

   父版和评估计划还绑定了少量采用 CRLF 的本项目配置。仓库属性保留它们的原始字节，使 Linux checkout 也能匹配同一哈希。

3. 在已有归档的仓库根目录执行下列离线命令。只查模型元数据、控制器路由和检查点，不运行模型。

```bash
export MILE_CACHE="$HOME/.local/share/swe-mile-next"
export PYTHONPATH="$MILE_CACHE/tools-deps:$PWD:$PWD/SWE-MILE:$PWD/scripts"
python3 -B scripts/model.py --metadata-only --check
python3 -B scripts/verified_controller.py verify
python3 -B scripts/checkpoints.py --offline \
  pool-v2-1-verified-v1-full pool-v2-1-verified-v1-zero
bash -n scripts/verified_eval_queue.sh
```

缺少基座全量权重时，未来可在允许下载的环境执行 `python3 -B scripts/model.py`，从固定的 Hugging Face revision 补齐两份分片。随后用 `python3 -B scripts/model.py --check` 核对完整文件。恢复只读分析可先使用公开逐题表和优化统计，按 [实验报告](phase1-report.md) 中的索引定位。

若将来获准复跑，先准备所需原件和新的合法运行预算，依照 `MILE_WORKER`、`MILE_STOP_AT` 的运行约定。正式训练入口为 `python3 -B scripts/verified_controller.py train --arm full` 和 `python3 -B scripts/verified_controller.py train --arm zero`，串行使用。当前已完成的运行目录仅用于恢复或复核。从头重复实验建立独立工作副本和输出目录。评估入口 [verified_eval_queue.sh](../scripts/verified_eval_queue.sh) 绑定既定题单、种子和最终检查点。两次历史中断的恢复脚本和原因可在 [HANDOFF](../HANDOFF.md) 查到。



## 1　控制器

使用 Ubuntu 22.04 自带的 Python 3.10，准备 git、pip、prlimit、flock、bubblewrap。系统须允许用户命名空间。安装脚本将控制器和运行任务的依赖分开装在用户缓存目录。控制器不需要安装 torch、Ray、VERL 或 Docker。

```bash
bash scripts/bootstrap.sh
export MILE_CACHE="${MILE_CACHE:-$HOME/.local/share/swe-mile-lab}"
export PYTHONPATH="$MILE_CACHE/tools-deps:$PWD/SWE-MILE"
git -C SWE-MILE rev-parse HEAD
python3 -m pytest -q tests
python3 -m mile.sandbox data/raw/kayak__pypika-96.json
```

补充集的评估命令为 `python3 -u scripts/reserve.py`。仅在正式评估完成且剩余授权充足时运行。同一初始策略与两套正式权重，使用同一长推理预算。复核现有结果使用 `python3 scripts/reserve.py --offline`。

脚本会在缺失时检出上游固定版本，并只准备已冻结的 49 道题。原始分片为 PrimeIntellect/SWE-rebench-V2-Filtered-Verified，revision 为 03cc767ee33126b7fc7890ad57047e9dd6914cca。下载文件 SHA256 写在 mile/prepare.py。每道题的源归档及原始提交可从 results/dataset/qualification.csv 核对。任务均需在初始代码上失败、参考补丁后通过、重置后复现失败。公开仓库、模型及依赖的下载仅发生在准备阶段。

初次筛选时准备过两批共 77 个候选。要复核全部剔除项，可在冻结划分之外执行以下命令。结果单独落盘，不能用环境差异产生的新划分替换正式划分。

```bash
python3 -m mile.prepare --candidates configs/candidates.json --output data/candidates-eligible.json --retry
python3 -m mile.prepare --candidates configs/candidates-extra.json --output data/candidates-extra-eligible.json --retry
python3 scripts/manifest.py
```

## 2　模型进程

实测基础镜像 Ubuntu 22.04、Python 3.12.3、PyTorch 2.8.0+cu128、Triton 3.4.0。模型机使用单卡 RTX 6000D，显存 85,651 MiB，驱动 595.71.05。使用已有 torch 的系统解释器创建 venv。只需把下列模型文件和依赖清单传给服务器。以下示例假设授权主机已在 Linux 本地的 SSH 配置中设置别名。原实验使用 WSL 调用 Windows OpenSSH，也可以改用本地 Linux OpenSSH。

```bash
: "${MILE_HOST:?请设置已授权的 SSH 主机别名}"
export MILE_WORKDIR=/path/to/authorized-worker
ssh "$MILE_HOST" "mkdir -p '$MILE_WORKDIR'/mile '$MILE_WORKDIR'/scripts '$MILE_WORKDIR'/logs"
scp mile/{__init__,worker,preflight}.py "$MILE_HOST:$MILE_WORKDIR/mile/"
scp scripts/{model,load_adapter,audit}.py "$MILE_HOST:$MILE_WORKDIR/scripts/"
scp scripts/remote_worker.sh requirements-worker.txt "$MILE_HOST:$MILE_WORKDIR/"
```

在授权服务器的模型根目录执行以下准备命令。

```bash
python -m venv --system-site-packages venv
source venv/bin/activate
python -m pip install -r requirements-worker.txt
python scripts/model.py --source modelscope
python scripts/model.py --check
python -m mile.preflight
```

也可将下载源设为 hf。两个源统一校验 Qwen/Qwen3.5-4B 的 7 个文件，含 2 个完整权重分片。原始 Hugging Face revision 为 851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a。预检只构造四层随机模型测试梯度通路。pilot01 和全部正式训练均加载完整的后训练文本模型。正式训练与评估时禁用额外下载。

## 3　启动与复跑

回到控制器。在新实验目录使用尚未写过的运行名。已有名称会尝试复用归档组和更新历史。需从零复跑同名实验时，使用独立的项目目录及远程工作目录，保留原有记录。

```bash
: "${MILE_HOST:?缺少已授权的 SSH 别名}"
: "${MILE_STOP_AT:?请设置含时区的 ISO 8601 截止时间}"
export MILE_STOP_AT
export MILE_SSH="ssh -o BatchMode=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=4 $MILE_HOST"
export MILE_WORKER="$MILE_SSH 'cd $MILE_WORKDIR && bash remote_worker.sh $MILE_STOP_AT'"
export PYTHONPATH="${MILE_CACHE:-$HOME/.local/share/swe-mile-lab}/tools-deps:$PWD/SWE-MILE"
set -eo pipefail
bash scripts/paired.sh all 2>&1 | tee -a logs/paired-queue.log
python3 scripts/aggregate.py paired
bash scripts/guided.sh 2>&1 | tee -a logs/guided-queue.log
python3 scripts/aggregate.py both
bash scripts/replicate.sh 2>&1 | tee -a logs/replica-queue.log
python3 -u scripts/matched.py 01 02 2>&1 | tee -a logs/matched-queue.log
```

同一台 Linux 主机有沙箱权限与 GPU 时，可以用绝对路径指向模型进程的 Python 和 MODEL_PATH，跳过 SSH。如使用 remote_worker.sh，请将脚本放在项目根目录并使用同一目录下的 venv。控制器环境和模型 Python 仍分开。MILE_STOP_AT 将在下一请求前检查授权余量，remote_worker.sh 中的 timeout 提供进程硬截止。两者均不执行关机，也不能停止平台计费。

本次正式实验先单独启动 full01，之后才启动配对脚本的 ablation 模式。对应逐步命令如下，切勿与上面的整套命令同时执行。

```bash
python3 -u -m mile.run --run full01 --config configs/full.json --mode all 2>&1 | tee -a logs/full01-all.log
bash scripts/paired.sh ablation 2>&1 | tee -a logs/paired-queue.log
```

主脚本依次执行 full01 训练、基线、最终权重、noback01 训练、最终权重和 extra01 三模型评估。对照不重复采相同的原始模型。额外题从同一个 eval_seed 开始。guided.sh 用新工具复测三套策略。replicate.sh 在同一原始接口下使用第二个训练种子，每个分支从初始模型开始。评估只加载最终权重。原始 pilot01 在提交 af0c358 上通过以下命令运行，之后的提示与工具已有改动。

```bash
python3 -u -m mile.run --run pilot01 --config configs/pilot.json --mode train
```

## 4　检查点

每个更新保存在 GPU 端 runs/实验名/step-NNN。adapter_model.safetensors 和 adapter_config.json 用于推理，optim.pt 用于继续训练，audit.json 保存策略摘要与梯度统计。命令中的 step-012 是这次 full01 的最终版本。纯推理不必读取优化器。

```bash
# 在模型机上独立加载，不启动训练
python scripts/load_adapter.py runs/full01/step-012 --demo
```

调用标准 PeftModel.from_pretrained 时，底座须为 Qwen3_5ForCausalLM 的文本路径，显式提供模型目录。导出的适配器包解压后可把解压目录直接传给上面的加载器。独立加载脚本会核对张量哈希、运行前向、关闭增量权重并测量同一前缀 logits 变化。示例生成用于检验加载，不计入成绩。

```bash
# 控制器通过已授权的 SSH 取回最终权重
python3 scripts/checkpoints.py --final full01 noback01
python3 scripts/checkpoints.py --offline --final full01 noback01
python3 scripts/export_adapter.py full01 noback01
```

需要全部中间版本时移除 --final。也能在模型机将已验证的本地增量放到其他目录，再从控制器执行单次评估。下例使用新运行名避免覆盖原实验。

```bash
python3 -m mile.run --run verify01 --config configs/full.json --mode post \
    --checkpoint runs/full01/step-012 --label restored
```

## 5　故障恢复与离线复核

每个组写入压缩 JSON 后再原子改名，train.json 仅在更新确认后写入。重启前核对事件、锁、进程和远端检查点。run 目录发生配置或划分变化时会拒绝复用。断在更新后的网络回包且云端已存在同名目录时，优先核对 audit.json、旧策略哈希和本地历史。不能直接覆盖没有确认的版本。已结束的试验若只需查看对比，无需重启模型。

```bash
tail -n 3 runs/full01/events.jsonl
tail -n 5 runs/full01/worker.log
tail -n 5 logs/paired-queue.log
python3 scripts/audit.py pilot01 full01 noback01
python3 scripts/ablation.py full01 noback01
python3 -m mile.replay --run full01
python3 -m mile.replay --run full01 --phase base
python3 -m mile.replay --run full01 --phase post
python3 scripts/compare.py --study base full01 base --study full full01 post \
    --study noback noback01 post --output paired
python3 scripts/compare.py --study base extra01 base --study full extra01 full \
    --study noback extra01 noback --output paired-extra
python3 scripts/aggregate.py paired
```

replay 默认复用已完成的重测记录，附加 --force 可重新执行每条轨迹。scripts/tokens.py 使用装有 Transformers 的独立 Python 和本地同名模型目录内经哈希验证的四个分词配置文件。它重建完整可见消息前缀和回复，检查停止 token、输入长度、采样种子及每次优化统计。实验记录中的 runs、logs、artifacts、data 和 models 保存在当前工作区，默认不推送到 Git。results 保留轻量表格和核验报告。

## 6　完整证据复核

在有 Transformers 的独立 Python 中运行分词复核。可以使用模型机已经下载的四个分词文件，或用第一条命令只下载这四个文件。若已下载，附加 `--check` 可强制离线校验。Windows PowerShell 在本项目中使用如下命令。

```powershell
python scripts/model.py --tokenizer-only
$runs = Get-ChildItem -Directory runs | Where-Object { Test-Path (Join-Path $_.FullName 'config.json') }
python scripts/tokens.py $runs.Name
```

在 WSL 中运行完整复核需要本地原始记录、已取回的最终检查点和独立加载结果。训练期间保存的 PEFT 验证文件来自模型机 `python scripts/load_adapter.py runs/实验名/step-NNN --demo` 的标准输出，回传为 `results/实验名/peft-load.json`。同名中间实验需要保留原始轨迹，不能只拷贝 Git 跟踪的汇总数据。

```bash
python3 scripts/provenance.py --check
bash scripts/verify_study.sh
python3 scripts/export_adapter.py pilot01 full01 noback01 guided01 full02 noback02
```

首条命令按照本次实验随附的摘要检查原始轨迹，仅适用于原始实验档案。复跑数据请单独存放。完整脚本会重新生成当前工作区的清单。每次启动记录的 `mile/*.py` 摘要与本地 Git 历史逐文件比对，找到内容完全相同的提交并写到 `results/evidence/launches.csv`。这一列标识源码内容，运行时 HEAD 还可能包含其他说明文档或脚本变更。

算力统计以 `results/evidence/timing.csv` 的启动和结束时间为准，包含程序加载、网络通信、测试和中断恢复。单机计时器分别记录控制器采样用时和模型更新用时。在 WSL 实测中，这两者的和有时略大于墙钟时间，不能拿它们相加推算账单或纯 GPU 计算时间。真实费用需以租卡平台记录为准。

## 7　扩展实验数据

原研究与扩展研究的可见工具、测试和校验使用各自的独立依赖目录。新机器准备扩展 101 题时运行以下命令。若还要复核新三批候选，在第一条命令末尾添加 `--all-candidates`。已保存原始分片与资格记录时可用 `bash scripts/bootstrap_scale.sh --offline --all-candidates`，不会访问下载源。

```bash
bash scripts/bootstrap_scale.sh
export MILE_CACHE="${MILE_SCALE_CACHE:-$HOME/.local/share/swe-mile-scale}"
export PYTHONPATH="$MILE_CACHE/tools-deps:$PWD/SWE-MILE"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python3 scripts/training_diagnostics.py full01 guided01 noback01
```

准备脚本核对 90 个测试依赖、官方过滤后分片、任务原始字段、Git 提交和归档 SHA256，再做初次与独立的三态检查。初次证据在 `data/qualification`，复检在 `data/scale/recheck`。重跑默认沿用已落盘的记录，独立复现实验请用新目录。原实验已经验证的 49 题直接沿用其初次证据，复检使用扩展依赖。首次筛选中的速度和漂移排除依据在 [候选清单](../results/scale-data/candidates.csv)。不同硬件可能改变耗时，不依据新测速度重新分配正式任务。

`python3 scripts/scale_manifest.py` 针对原始完整档案重新检查 146 个候选和冻结的 101 题，包括旧资格与速度排除决策。若只准备最终实验数据，不需要运行此归档脚本。开发与正式实验的预定顺序及指标见 [扩展设计](scale-study.md)。

## 8　扩展实验的训练与独立评估

单卡复用同一模型和原来的 `mile/worker.py`。将 `scripts/scale_memory.py` 同步到服务器的 `scripts/`，控制器目录使用第 7 节的独立环境并设置第 3 节的授权与截止变量。显存压力测试使用程序生成的普通文本前缀，强制最大回复长度，检查完整 4B 模型的生成与反向，不执行优化器更新。两条旧队列已停止且相应 GPU 进程退出后，再执行这一组命令。

```bash
set -eo pipefail
python3 scripts/gpu_checks.py memory 2>&1 | tee -a logs/scale-memory.log
bash scripts/dev_scale.sh 2>&1 | tee -a logs/dev-queue.log
python3 scripts/scale_plan.py freeze
bash scripts/scale.sh first 2>&1 | tee -a logs/scale-first.log
python3 scripts/scale_plan.py cost
```

上面列出的是初始计划的入口。正式启动若根据压力测试调整了参数，应以实际配置及 [扩展实验记录](scale-study.md) 为准。第一遍结束后可用 `bash scripts/scale.sh dev1` 做开发集健康检查。根据代价冻结共同重试组数，重试的内容仅使用训练侧历史。已有计划文件保留原实验指纹，单独复跑时在新目录生成各自的计划与证据，不能覆盖原始实验。若要复现完全相同的题序，可保留已有 `configs/scale-retries.json` 并记录新运行与原始动态历史的差异。严格的原结果复核会检查两臂第一遍指纹。

```bash
: "${MILE_RETRY_COUNT:?设置此次配对实验的二遍题数}"
python3 scripts/scale_plan.py retries --count "$MILE_RETRY_COUNT"
bash scripts/scale.sh retry 2>&1 | tee -a logs/scale-retry.log
# 可在这里用 bash scripts/scale.sh dev2 检查训练后的开发表现
bash scripts/scale.sh eval 2>&1 | tee -a logs/scale-eval.log
bash scripts/scale.sh matched 2>&1 | tee -a logs/scale-matched.log
python3 scripts/checkpoints.py scale-full scale-zero
python3 scripts/gpu_checks.py adapter scale-full scale-zero
```

下载工具从最后一次更新开始核对，重新执行会跳过完整文件，继续传输未取回的中间版本。模型独立加载结果已存在时会检查其策略标识，避免再次占用显卡。第一次完整离线复核前，按第 6 节在带 Transformers 的本地 Python 里执行 `scripts/tokens.py`。接着在 WSL 运行 `bash scripts/verify_scale.sh`。复核会读取原始压缩轨迹、确认回放、重算优势及首轮损失、对照重试顺序和策略、检查权重与完整 Git 记录。已有档案如需先查完整性，可执行 `python3 scripts/provenance.py --output scale-evidence --check`。

## 9　补充留出复核

以下两条只需在使用补充集时执行，使用扩展依赖环境。初次筛选和另起副本的独立三态复查分别由两个脚本完成。9 题不参与训练和开发。

```bash
mkdir -p data/reserve
python3 -m mile.prepare --candidates configs/candidates-reserve.json --output data/reserve/eligible.json --workers 2
python3 scripts/reserve_manifest.py
```

## 10　只使用训练集和开发集的监控

在扩展环境中，`python3 scripts/scale_health.py` 只读两条训练历史，核验任务种子和策略交接，输出累计及最近十组的实际更新题数、耗时、KL、截断和异常格式。首遍两臂均完成后、开始重试之前用 `python3 scripts/scale_health.py --save first` 记录诊断快照。正式训练完成后可改为 `--save final`。

在开发队列 `bash scripts/scale.sh dev1` 或 `dev2` 结束后，分别用 `python3 scripts/scale_dev_compare.py dev1` 或 `dev2` 核对同一开发集的基线、完整训练和关闭回传版本，检查相同问题、策略、预算与提示。开发集已参与选配置，开发结果只用于检查训练行为。对应文件夹内的 decision-input.json 记录了实际使用的检查点和配对差值。

对已经收集的轨迹，`python3 scripts/public_replay.py scale-full train` 可从公开字段重建完整对话。其他阶段将最后一项改为 `base` 或 `post`，以实际存在的阶段为准。重建结果见各运行对应的 *-visible.json 与 *-visible.csv。此步骤会实际运行公开测试，仅在有扩展沙箱的 WSL 环境执行。
