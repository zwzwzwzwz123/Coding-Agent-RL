# 2026-12-15 项目归档与恢复记录

记录时间为 2026 年 12 月 15 日 21:56（北京时间）。本记录补充在既有实验日志之后，保留原题单、种子、权重、结果和失败记录。

## 当前运行状态

- 本机没有训练、评估或候选筛选任务。WSL 中 27 个项目锁均可获取。云端没有项目训练、评估或筛选进程，两个云端筛选锁均空闲。云端只保留平台级 Jupyter、TensorBoard 服务。没有启动新 GPU 作业，也没有关机。
- 正式训练、冻结评估、第二种子补充评估和离线核验均已结束。扩展训练两臂各使用同一份 60 题清单，λ=0.2 臂形成 25 个更新组和 50 个优化步，λ=0 臂形成 24 个更新组和 48 个优化步。两臂均有 15 道独立任务实际进入更新。此前只读梯度复测未满足冻结的梯度范数容差，没有更新检查点。
- A 阶段 8 道 pilot 题中 7 道完成 28 条轨迹，共 10 次终局成功。2 道出现组内成功与失败差异，3 道出现任意 F2P 进展，严格部分修复为 0。第 8 道因运行环境异常未取得完整轨迹，不按失败计数。
- 云端 8 道静态筛选有 6 道归档和元数据检查通过，2 道遇到归档传输或根目录名称问题。未运行仓库代码和测试，严格合格、敏感性候选、有效训练信号和模型采样均为 0。
- B 阶段目标为 227 道。停机快照记录首轮及复核记录 137 道，严格合格 4 道，敏感性候选 0 道，待独立复核 0 道，90 道未处理。失败分类包括缺依赖 109、归档获取失败 7、三态合同不符 5、导入或收集失败 10、未解决的测试执行异常 2。模型采样和有效训练信号均为 0。快照位于 `results/next-pool/b-stop-snapshot-20261215.json`。

## 基座模型文件

项目固定模型为 `Qwen/Qwen3.5-4B`，不包含 `-Base` 后缀。Hugging Face revision 固定为 `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a`，见 `scripts/model.py`。远端模型清单中的权重哈希与脚本固定值一致。`config.json`、`tokenizer.json`、`tokenizer_config.json`、`chat_template.jinja` 和 `model.safetensors.index.json` 均留在 `models/Qwen3.5-4B/`，五个小文件通过固定 SHA256 核验。

用户决定日后自行重新下载原始权重后，我于 2026 年 12 月 15 日 21:43:53 停止两个权重分片的回收。没有完成分片，没有组装模型，也没有再次读取或上传权重块。完整文件与预期校验值如下。

| 文件 | 预期大小 | 预期 SHA256 | 当前状态 |
|---|---:|---|---|
| `model.safetensors-00001-of-00002.safetensors` | 5,329,398,688 字节 | `26a93f066e1916adb13453dae5a0c707c0fbc71299ed98779571a907b8e74c61` | 未完整下载，未组装 |
| `model.safetensors-00002-of-00002.safetensors` | 3,990,429,408 字节 | `cb544bd9bfae93dc59b0f22b292f5933573854a7f9b97835c67060d7d910e188` | 未完整下载，未组装 |

停机时 `tmp/model-parts-20261215/` 留有 112 个完整传输块和 14 个未完成片段，`tmp/model-chunks-1215/` 与 `tmp/model-recovery-20261215/` 保留先前片段。全部临时目录合计 2,071,950,756 字节，其中 76,196 字节为索引副本。临时块均在 Git 忽略目录中。传输日志和前缀清单保存已有 SHA256 记录，但停机后未重新计算。详细停机记录见 `artifacts/cloud-recovery-20261215/model-transfer-stop.json`。完整本地清单将把未重新核验块明确标成未验证。

小文件恢复命令已扩展为只检查元数据，不读取权重分片。

```bash
python3 -B scripts/model.py --metadata-only --check
```

后续获准重新取回模型时，按固定 Hugging Face revision 下载。检查点与基座模型文件始终分开存放。

```bash
python3 -B scripts/model.py --source hf
python3 -B scripts/model.py --check
```

## 远端文件与本地环境

- 云端项目清单包含 8,914 个文件。项目清单与本地映射中的 513 个必需文件均按远端大小和 SHA256 复核一致，其中 414 个已有本地副本、86 个由相同的本地副本补齐、13 个新回收。它包含 98 个检查点目录的 490 个文件，以及 23 个代码、日志和配置文件。
- `cloud-cpu1` 静态筛选的 26 个文件均与远端 SHA256 一致。原本缺失的 11 个文件另存于 `results/next-pool/cloud-cpu1-recovered-20261215T2013/`，15 个本地已有文件保持原样。验证明细见该目录的 `recovery-manifest.json` 和 `remote-comparison.json`。
- 21:56 时云端虚拟环境尚未复制到本机，清单内有 8,390 个普通文件和 4 个符号链接。现已补回，见下方续记。下次本地数据筛选依赖的 WSL 缓存位于 `${HOME}/.local/share/swe-mile-next`，共 25,420 个文件、700,552,660 字节、无符号链接。已完整重新计算并逐项匹配 `tmp/wsl-cache-inventory.json`。依赖说明和重新准备命令见 `docs/reproduce.md`、`requirements-worker.txt`、`requirements-controller.txt`、`requirements-tests.txt` 和 `requirements-scale.txt`。
- 本地 `data/` 有 1,704 个文件，共 1,513,188,233 字节。任务、split、结果、日志和检查点文件的逐文件大小与 SHA256 见 `artifacts/archive-inventory-20261215.json`。初版摘要仅在本地保留，路径为 `results/archive-manifest-20261215.json`。

## 检查点和恢复检查

本地共有 98 个训练检查点目录，分别位于 `artifacts/full01/`、`artifacts/full02/`、`artifacts/guided01/`、`artifacts/noback01/`、`artifacts/noback02/`、`artifacts/pilot01/`、`artifacts/scale-full/` 和 `artifacts/scale-zero/`。98 个检查点中的 LoRA 配置、LoRA 权重、审计文件和优化器状态共 392 个文件，已用离线校验命令全部验证。没有加载优化器，也没有启动训练或模型评估。

```bash
python3 -B scripts/checkpoints.py --offline full01 full02 guided01 noback01 noback02 pilot01 scale-full scale-zero
```

`configs/`、`results/`、`runs/`、`logs/` 共检查 464 个 JSON 文件，其中 463 个正常解析。`logs/first-grade-v2.json` 是原有的 0 字节文件，已保留并标为不可解析空文件。其余配置、manifest 和结果摘要均可读取。新增 next 数据处理测试在 WSL 环境中 22 项通过。Windows Python 的一次收集失败来自平台缺少 `fcntl`，随后改用项目 WSL 环境复测通过。

在保留完整归档的本机使用以下命令复核。生成新清单需要同时指定新的 `--full-output` 和 `--summary-output`，脚本拒绝覆盖旧清单。

```bash
python3 -B scripts/archive_manifest.py --verify
```

## 22:29 北京时间补回环境与恢复验证

云端 `venv/` 已通过现有 SSH 单独归档到 `artifacts/cloud-recovery-20261215/venv.tar.gz`，共 52,400,421 字节，SHA256 为 `31620cde4a548501e2598c67ce8a17f44d36c62883d9bd18b574fadd891a3204`。按 `mile-files-v1.json` 验证 8,390 个普通文件的大小与哈希及 4 个符号链接的目标，没有解压执行。该归档保留了原平台解释器链接，不能保证移到新机器后直接运行。云端项目 8,914 项由 513 个项目文件、8,394 个环境条目、5 个模型小文件和另行记录的 2 个完整权重分片组成。后两项按用户决定不回收。

本地保留 `artifacts/cloud-recovery-20261215/mile-map.json` 及 `results/next-pool/cloud-cpu1-recovered-20261215T2013/recovery-manifest.json`。筛选文件以后一份清单的 `files[].local_path` 为准，早期 `remote-comparison.json` 的中转路径仅反映当时现场。Git 版 [筛选回收清单](../results/next-pool/cloud-cpu1-recovered-20261215T2013/recovery-manifest.public.json) 和 [预检](../results/next-pool/cloud-cpu1-preflight.public.json) 仅去掉连接地址，附原件 SHA256。失败的部分下载也按保留字节核对，不能据此认定源归档完整。

本机 WSL 的 `${HOME}/.local/share/` 下共 8 个项目缓存目录，含 lab、scale、next 和 5 个独立补测环境。共 166,239 个条目，其中 4 个链接按目标字符串登记，逐项再次校验一致。本地清单 `artifacts/wsl-caches-20261215.json` 的 SHA256 为 `9acf96a98368bc842a0b13cf17ab8cb89b809166477a0fe82a32181c3ba14aef`。在 WSL 根目录执行 `python3 -B scripts/archive_caches.py --verify` 即可比对。Windows 的 `.venv/` 单独保留在本机完整清单中。

最终清单为 `artifacts/archive-inventory-20261215-v2.json` 与 [公开摘要](../results/archive-manifest-20261215-v2.json)。前者包含本地路径和校验信息，后者记录前者的 SHA256，排除临时目录、字节码及本地环境文件列表。两者不包含自身。生成时与首版比对 4,070 个配置、结果、数据、日志、运行记录、模型小文件和训练产物。普通本地文件的 SHA256 只代表本地快照，云端一致性以单独的回收映射为准。离线复核跳过临时目录及解释器缓存，不会读取传输块。Git 可能按 `.gitattributes` 转换换行符，逐字节复核应使用原归档工作区。

## 下一阶段

主要瓶颈仍是严格环境验收合格且能形成有效成败差异的独立训练任务不足。B 阶段 4 道严格任务远低于每臂至少 80 道有效任务的门槛。暂不启动下一轮强化学习训练。

下次恢复从根目录重新确认进程、锁与 Git 状态开始。只继续本地及经授权的云端 CPU 数据筛选、依赖诊断、严格三态复核和基座模型小规模预采样。先复核 `results/next-pool/b-stop-snapshot-20261215.json`、`docs/next-data.md`、`docs/cloud-screening-1215.md`、`docs/scale-study.md` 与归档清单。预采样必须在严格验收之后进行，不能把静态通过或全成功、全失败任务计为有效训练信号。
