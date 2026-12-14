# SWE-MILE 小模型复现交接

**更新时间 2026-12-14 19:19（北京时间）｜pilot01 于 19:18 在 RTX 6000D 启动首组真实采样。实例计费中。**

服务器使用授权截至 2026-12-15 04:51（北京时间）。用户负责关机，预计 GPU 长时间闲置时通知用户。实例单价未知，禁止将凭据写入仓库。

## 最新进度

- 已获 SSH 授权。云端目录 `/root/autodl-tmp/mile`，RTX 6000D 85,651 MiB，数据盘 50 GB，Python 3.12.3、torch 2.8.0+cu128、Transformers 5.8.0、PEFT 0.19.1、FLA 0.4.2。容器不允许 unshare，在本机 WSL 隔离执行仓库代码。通过 SSH 标准流传递模型可见内容和训练信号。
- Qwen3.5-4B 后训练版来自公开 ModelScope，对照 HF `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a` 校验。云端查 `tail logs/parts.log; du -sh models; nvidia-smi`。
- 已调用官方 builder、filternorm、pytest 日志解析器和完整 milestone_reward。44 个候选中 30 个通过三态实测。固定 `configs/split-v1.json` 含 18 训练、12 评估，仓库互斥。详见 `logs/prepare-v3.log`、`data/qualification`。其余 14 个环境或参考验证不符，未纳入策略评估。
- pilot01 调用 `python3 -u -m mile.run --run pilot01 --config configs/pilot.json --mode train`，本机日志 `logs/pilot01-train.log`、`runs/pilot01/worker.log`。K=4，最多 10 轮、8192 上下文、每轮 384 输出，LoRA r=8，4,915,200 个可训练参数。上游 RLOO 和动态筛选直接调用。若有混合终奖，执行 1 次更新、2 个 PPO epoch。
- 全量权重两片 SHA-256 均已通过。受控轨迹含修复和回归，直接调用官方代码比对论文独立计算；4 个测试全部通过，见 `logs/credit-proof.json`、`logs/credit-test.log`。GPU 随机权重预检不计实验结果。

## 接手先查

在项目根目录用 PowerShell 执行以下命令，检查日志、进程和已有产物后再续跑。不要并发启动同一实验。

```powershell
git status --short --branch
git -C SWE-MILE rev-parse HEAD
nvidia-smi
Get-ChildItem logs,data/raw -File | Select-Object LastWriteTime,Length,FullName
Get-Process -Name python,wsl -ErrorAction SilentlyContinue
```

## 起点与约束

- 父仓库起点 `259d2a5`。已在根目录执行 `git clone https://github.com/CcQunResearch/SWE-MILE.git`。上游 HEAD 为 `346d85233c698227d320e3d14e9fe9df65e223ee`，与方案相同。保留原始检出，适配在父仓库进行。
- 已读项目方案、本地 `SWE-MILE.pdf` 第 2 节及附录 B、上游 README 和三个启动脚本。以实际 `launch/train.sh` 的 bug_repair 为准，定位权重 0.05（README 表格误列为 0），验证 0.2，回传 λ=0.2、γ=0.9，格式 0.25。限轮成功奖励和最终是否解决分开记录。
- 本机 Windows，RTX 3070 8 GiB（起始空余约 5.6 GiB），系统 RAM 16 GiB，C 盘约 755 GiB 可用。WSL2 Ubuntu-22.04 支持用户与网络命名空间，未发现 Docker。原始训练启动器要求分离采样与训练卡，序列并行为 16。拟在单卡采用 LoRA 与分时更新，隔离验证。本机起始配置。最新服务器状态见页首，无额外 API。首次租卡、连接服务器及新增 API 需求须经用户确认。
- 上游固定数据 `PrimeIntellect/SWE-rebench-V2-Filtered-Verified@03cc767ee33126b7fc7890ad57047e9dd6914cca`。已下载公开单分片到 `data/raw`，SHA256 写在 `mile/prepare.py`。1,952 条 Python 记录经官方 filternorm 得 887 条。上游数据构建器和判分器在 WSL 内运行，单卡模型进程与工作区分离。
- 18:51 首题 `kayak__pypika-96` 的 F2P 为 0/3 → 3/3 → 0/3，P2P 始终为 36/36，详见 `logs/first-grade.json`。WSL 中通过 bubblewrap 独立的断网命名空间运行 pytest。18:53 第一批 44 题中 14 训练、6 评估通过三态检查，另 24 题在排查依赖、参数化测试名和环境问题。尚未将候选清单作为正式评测集。
- 本机准备命令（WSL 项目根目录）为 `export PYTHONPATH=$HOME/.local/share/swe-mile-lab/tools-deps:$PWD/SWE-MILE`，然后 `python3 -m mile.prepare --retry`，检查 `data/eligible.json`、`data/qualification/*.json` 和 `logs/prepare.log`。后续先执行多轨迹在线更新、保存和重载，冻结独立划分后进行正式实验。
