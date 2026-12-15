# 云端候选筛选记录

## 状态快照

记录时间为 2026 年 12 月 15 日 17:59（北京时间）。此记录与冻结评估并行维护。第二评估种子已完成，原梯度复核和两次只读复测结果均保留。新的只读复测未通过原定梯度范数相对容差，损失与训练日志匹配，权重没有更新。正式训练后短预算评估按原协议恢复，λ=0.2 臂正在运行，λ=0 臂尚未启动。

本机 `runs/.paired.lock` 与 `runs/.guided.lock` 启动前均空闲。冻结计划 `scale_eval.freeze(True)` 校验通过。短预算为 10 轮、8192 上下文、384 新 token、温度 0.6、每题 4 次，沿用 `configs/scale-short.json`、`configs/split-scale.json`、评估种子 824321。最终检查点为 full `runs/scale-full/step-025`，策略摘要 `33a5839cc4e40f2183fcf0f9648a91806ad6205ecde3eebf7e0da39c7ed1567d`，以及 no-back `runs/scale-zero/step-024`，策略摘要 `82ff079e53f9dda289e2f85de42a1dcd086d0df475ce654e65006cfb3a936828`。基座短预算 32 组共 1,187.3 秒，按冻结代码计算每一新增臂至少需 1,964.125 秒余量。

首次启动的 SSH 失败发生在 worker 初始化阶段，Windows key 经 WSL `/mnt/c` 暴露为过宽权限，Linux OpenSSH 忽略该密钥。没有改动或复制私钥。保留首轮错误到 `runs/scale-short/worker.log`，并保留 `results/scale-interaction/full-budget.json` 的启动预算判定。随后直接从 WSL 调用本机 Windows OpenSSH，连接和 GPU worker 均成功。首轮没有生成 `full.json`，重启未覆盖轨迹。

本地 B 批仍由原 WSL 进程 `next_pool.py screen b --workers 2` 处理。17:57 快照有 85 个 `first` 目录记录和 1 个 `recheck` 目录记录，目标 227。原任务进程没有重启，A/B 原始输出未改。

## 云端预检与可执行边界

已用原授权 SSH 主机完成只读连接检查。远端 Python 仅在原项目虚拟环境中存在，版本 3.12.3。该环境有 requests 2.31.0，没有 pyarrow 或 pytest。远端没有系统 `python3`、`bwrap`、Docker 或 Podman。`unshare -Urn`、`unshare -n`、`unshare -m` 均返回 `Operation not permitted`。存在 `chroot` 不能提供所需的网络隔离和能力收缩，所以没有把它当作等价沙箱。预检证据见 `results/next-pool/cloud-cpu1-preflight.json`。

因此云端没有安装候选依赖，也没有运行任何仓库代码和测试。为保持原始严格标准，只安排固定提交归档下载、SHA256、tar 路径与大小核验，以及依赖声明文件的只读提取。静态阶段的任何成功都不能标为三态合格、敏感性候选或有效训练信号。

归档静态工作写入远端独立路径 `/root/autodl-tmp/coding-agent-rl-cloud-cpu1-20261215T1755`，使用单独的 manifest、输入代码、运行目录、锁和日志。进程仅有 1 个工作线程，并通过 `nice -n 15`、`ionice -c3` 降低优先级，不占 GPU。开始前的远端样本为 GPU 45%、显存 14,311 MiB/85,651 MiB、load average 23.0/32.8/35.3。冻结评估继续作为唯一 GPU 工作。

## 分片与隔离

候选池统计来自已固定数据源的 `results/next-pool/inventory.csv`。A/B 实际冻结选中 300 个任务、246 个规范仓库。去掉这 246 个仓库后库存剩 129 道/89 个仓库。进一步排除旧 `retry-setup`、保留一个可编辑 Python 文件、补丁不超过 7,500 字符、问题描述不超过 7,000 字符、P2P 不超过 1,000、F2P 不超过 20 且 F2P+P2P 不超过 150，得到 36 道/32 个仓库。

从 retained 与 prior-hard-or-conflict 两个历史分层各取 4 道，使用哈希种子 `swe-mile-cloud-cpu1-20261215-v2` 确定性排序，并限制每仓库一题。测试规模阈值是候选执行成本筛选，不改变严格三态标准。敏感性和 `retry-setup` 题不混入本片。云端 8 道依次为 `mne-tools__mne-bids-1362`、`jlowin__fastmcp-129`、`github__issue-metrics-313`、`pydap__pydap-481`、`sappelhoff__pyprep-156`、`pmeal__openpnm-378`、`pypa__build-218`、`igorbenav__fastcrud-190`。

清单通过原始 parquet 对应任务记录保存固定 base commit、测试命令、F2P/P2P ID、问题与补丁摘要哈希和来源数据指纹，不复制测试补丁正文。程序校验 A/B task ID 和仓库去重，并逐个校验 `split-v1`、`split-extra`、`split-scale`、`split-scale-dev`、`split-reserve`、`split-scale-repeat`、`split-next-pilot-a` 的训练/开发/评估仓库隔离。最终分片为 8 个 ID、8 个仓库，仓库重叠为 0。

选择依据、配置和来源指纹保存在 `results/next-pool/cloud-cpu1-selection.json`、`results/next-pool/cloud-cpu1-manifest.json`、`configs/next-cloud-cpu1.json` 与 `results/next-pool/cloud-cpu1-plan.json`。清单文件 SHA256 为 `bd846d6efe4b19303a0aaffa9a5bd99061186afc4942db0b7e16b176b91908ff`，数据分片 SHA256 为 `7416e352008b35480c82610cf4f5edf160dd269ed6bf382a22bd4c17daed24b9`，上游提交为 `346d85233c698227d320e3d14e9fe9df65e223ee`。

## 静态阶段和当前结论

`cloud_candidate_static.py` 只下载归档、检查归档根目录与安全路径、统计解包大小，读取依赖声明和测试配置文本。它不解压到可执行目录、不安装依赖、不执行 `setup.py`、不运行 pytest。清单、归档及逐题结果写入独立目录，原子创建文件并在已存在时拒绝覆盖。

首题 `mne-tools__mne-bids-1362` 已完成静态核验，归档约 1.25 MB，用时 37.3 秒，归档结构与固定提交匹配。最终 8 道中 6 道归档静态通过，严格环境合格为 0，敏感性候选为 0，有效训练信号为 0，模型采样为 0。远端汇总和逐题文件已回收至 `results/next-pool/cloud-cpu1-static-run-001/`。云端尚未做环境构建和测试，因此依赖修复挽回数为 0，不能将静态通过数当作三态合格数。

## 后续决策

1. 先等待静态 8 题归档阶段完成，并在本机重新计算远端产物 SHA256。任何归档错误都单独记录，不作为任务失败。
2. 继续完成冻结的 λ=0.2 和 λ=0 短预算评估，不根据中途结果改变配置。
3. 远端无法建立官方隔离环境时，不运行候选测试，不放宽严格标准。若没有现有已授权环境能承载严格三态测试，则保留静态声明为待验收，继续推进本地 B 批和依赖锁定诊断。
4. 只有严格三态复测通过的任务才进入后续 3–4 条基座轨迹采样。当前分片不启动模型采样。
5. GPU 评估完成后，再根据隔离能力、CPU 时长、吞吐和错误情况决定是否继续租用。没有新增服务器、费用或 API 授权。

## 第一批静态结果

第一批静态扫描于 2026 年 12 月 15 日 18:24 北京时间结束。8 道任务中 6 道归档和元数据校验通过，2 道为静态阶段错误。`pydap__pydap-481` 归档约 13.1 MB，静态校验用时 490.1 秒。`sappelhoff__pyprep-156` 遇到 `ChunkedEncodingError`，`pmeal__openpnm-378` 的 GitHub 归档根目录命名与简单字符串预期不一致。两项均未执行仓库代码和测试，也没有进入严格合格、敏感性或训练信号统计。

第一批静态阶段总墙钟时间为 1,632.1 秒，进程 CPU 时间为 2.1 秒，完成吞吐约 17.65 题/小时。由于远端低优先级进程主要等待网络，CPU 并非瓶颈。该吞吐只描述归档静态检查，不等同于环境验收吞吐。

对两个工程性错误建立了独立 `cloud-cpu1-retry-manifest.json` 与远端 `static-run-002`。重试脚本最多三次固定 URL 下载，接受归档根目录大小写差异，输出目录和锁均与第一批隔离。重试成功后仍只代表归档静态通过，不能越过缺少 `bwrap`、`pytest` 和 namespace 权限的环境门槛。

重试结果在 19:01 北京时间停止。`sappelhoff__pyprep-156` 三次传输后仍出现 `ChunkedEncodingError`，累计部分下载约 16.6 MB、耗时 1,971.0 秒。随后 `pmeal__openpnm-378` 下载在约 640 KiB 处长时间无进展。为避免继续占用实例，停止了这个独立 retry 进程。原始部分文件和远端日志保留，两个任务都仍是静态工程失败或未完成状态，不能计入严格合格、敏感性候选或有效训练信号。汇总见 `results/next-pool/cloud-cpu1-retry-summary.json`。


## 2026-12-15 21:56 北京时间归档续记

B 批在 21:04 的停止快照中，227 道目标有 137 道首轮和复核记录，严格合格 4 道、敏感性候选 0、待复核 0、未处理 90。失败分类为缺依赖 109、归档获取失败 7、三态合同不符 5、导入或收集失败 10、未解决测试执行异常 2。模型采样和有效训练信号均为 0。完整分类及严格任务证据保存在 `results/next-pool/b-stop-snapshot-20261215.json`。静态和环境验收状态没有互相混算。

云端 `cloud-cpu1` 的 8 道静态检查保持 6 道归档元数据通过、2 道工程错误。没有运行候选代码、测试或基座模型采样。retry 产生的原始部分归档、manifest、日志和失败记录均保留。云端静态回收目录 26 个文件逐项匹配远端 SHA256，其中 11 个从云端复制回本地，15 个与原有本地内容相同。

项目固定清单中的 513 个必要云端项目文件，包括 98 个训练检查点目录的 490 个 LoRA、optimizer、audit 和 README 文件，以及 23 个代码或日志文件，均按远端文件大小和 SHA256 与本地副本核对一致。云端项目总清单含 8,914 个文件，其中 8,394 个远端虚拟环境文件仍仅由清单索引，本机没有复制该云端 venv。本机 WSL 的 `swe-mile-next` 依赖缓存已单独重新哈希并与本地清单完全相符。

21:30 的只读云端进程检查没有发现项目 Python、pytest、筛选或模型进程，GPU 无可用查询输出，两把静态筛选锁均空闲。随后按用户决定停止基座 safetensors 两个分片的回收，没有执行组装。剩余临时分块只保存在 Git 忽略目录，未再次校验或上传。云端后续不需要继续 CPU 筛选，本机可以在不启动云端任务的情况下继续归档和 Git 工作。用户自行决定是否关机。

下一阶段仍以本地和必要时经重新授权的云端 CPU-only 依赖诊断、严格三态复核和基座小样本预采样为先。达到每实验臂至少 80 道去重且有有效训练信号的独立任务前，不启动下一轮强化学习训练。

## 22:29 北京时间补记

已另行回收并核对云端虚拟环境中的 8,390 个文件和 4 个符号链接。B 的 137 份首轮记录中只有 4 道符合复测条件，4 道均有独立复核记录。未新增任何筛选、采样或训练。云端回收路径、脱敏清单及离线验证方法见[归档记录](archive-recovery-1215.md)。
