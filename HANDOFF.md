# SWE-MILE 小模型复现交接

**更新时间 2026-12-14 21:04（北京时间）｜noback01 第二遍采样，20 组中已更新 7 次，GPU 计费中。**

服务器使用授权截至 2026-12-15 04:51（北京时间）。用户负责关机，预计 GPU 长时间闲置时通知用户。实例单价未知，禁止将凭据写入仓库。

## 最新进度

- 2026-12-14 21:04 第一遍对照完成 18 组，其中 5 组保留，108 个终局和 85 个探测已全部复跑一致。主实验全套离线核验命令在 scripts/verify_study.sh。离线交互报告模板和统计脚本在 scripts/report*，用临时主集数据通过桌面与 360px 宽度的实际浏览器交互测试。正式版等全部评估完成后生成。不得修改活跃的队列脚本。当前 SSH 已获授权，结束后及时通知用户自行关机。

- 2026-12-14 20:51 主权重已下载，SHA256 校验成功，导出 artifacts/exports/full01-step-012.zip。另开独立 PEFT 进程加载并前向验证，平均绝对 logits 差 0.137267。训练对照首组 56 步输出和终局一致，23 个回传项非零。事后从干净副本额外检查 3 道 Click 题，原始代码失败且参考补丁通过。2417 中 full01 原判通过 3 条，2 条未保留自定义命令类。1755 中原始和 full01 均有 4 条通过，额外布尔边界均失败。2369 的新增成功也通过额外检查。见 mile/behavior.py、results/behavior.json，不更改主分数与训练配置。

- 2026-12-14 20:41 full01 的 204 条训练及基线/训练后各 48 条评估均重新判分成功，148 次训练探测一致。已用 SHA256 校验的原分词器重建每次模型输入，核验全部 2,634 轮输入和输出。首组对照的 56 条输出一致，公开 pytest 耗时 0.07/0.06 秒导致 1 条输入略有差异。配置了第二个采样种子 161803 的配对稳健性检查，两臂都移除训练时的 pytest 摘要耗时，原评估不改，计划在 guided 结束且预算充足时执行 scripts/replicate.sh，尚未启动。首组代码、实验设计与例子见 docs/study.md、docs/method.md。

- 2026-12-14 20:35 20:33:22 主评估结束，基线首条 1/12、平均 7/48、任一次 4/12，训练后 2/12、10/48、5/12。按题配对平均差 +6.25 个百分点，2 题变好，10 题不变，双侧 95% bootstrap 描述区间 [0,16.67] 个百分点。无评估环境剔除。见 results/before-after。最初排队时修改了仍在等待锁的脚本，释放锁后读取旧偏移导致 EOF，未启动任何对照。确认两锁已释放、原始 all 已完成且脚本语法通过后，从 20:34 起在本地 WSL 执行 set -eo pipefail，接着 bash scripts/paired.sh ablation 和 bash scripts/guided.sh，两者串行，控制器会话 90788。运行期间不要编辑这两份脚本。

- 2026-12-14 20:25 12 道留出题原始模型得到首条 1/12、平均 7/48、任一次 4/12，0 个环境错误。临时统计 results/initial/，完整对照将另写 results/paired/。最终 adapter 已确认 4,915,200 个参数，哈希 d8807e472d0b，与远端采样端一致，下载优化器和其他检查点进行中。

- 2026-12-14 20:18 正式训练 204 个终局、148 个中间状态在干净快照全部重放一致。测试 7 项通过。新增独立复测入口 bash scripts/guided.sh wait，排在 paired 队列之后。其等待锁为 runs/.guided.lock，再获取 runs/.paired.lock，检查结果文件 results/paired-extra/summary.json 后从初始权重启动 guided01。原始与关闭回传的实验均仍走原 Agent，训练/判分/模型定义和工具行为未改。额外复测使用同任务、同预算、同一模型起点，另有独立配置和运行目录，禁止并发启动。

- 2026-12-14 20:14 20:14:31 达到 12 次策略更新上限，34 组、204 条、27 条过测。22 组全败，11 组二元结局混合，另 1 组全部过测但限轮终奖不同。24 个优化步，27,695 生成 token，1,082,500 个输入 token 屏蔽，峰值 49.941 GiB。最终权重 runs/full01/step-012。指标与后续复测设计已在评估开始前固定为 cc12da0，见 docs/study.md。评估顺序为 full01/base 与 post、noback01/train 与 post、extra01 依次评估三套策略。现有两个控制器的锁和 GPU 授权保护仍生效。

- 2026-12-14 19:55 19:54:59 左右完成第一遍，108 条训练轨迹中 12 条过测，6 个有效组，12 个全败组。更新至 step-006（50b4d8b9921d）。本地已核验前 5 个检查点。运行中的 scripts/paired.sh wait 正在等待 full01 的独占锁释放，只有 full01 的 all 模式记录 completed 后才会继续，禁止再次排队。后续 noback01 训练和 post，extra01 加载两套最终检查点和原始模型，分别评估额外 10 个留出任务。主日志 logs/full01-all.log，队列日志 logs/paired-queue.log。若需恢复，先检查两个锁、日志和 events.jsonl。使用和原实验相同的 MILE_WORKER / MILE_STOP_AT，完整恢复命令为 bash scripts/paired.sh all。

- 2026-12-14 19:47 SSH 已验证，step-003 哈希前缀 9d7c277db6dd。前 12 组在干净仓库回放 72 个终局与 51 个中间状态，均与在线结果一致。前 13 组 78 条中 77 条读到所有目标文件，48 条有最终改动，69 条可解析的 execute_bash 调用仅 5 条成功执行。后续改进仅用训练轨迹诊断，原始研究条件继续冻结。已下载主实验 step-001、002。

- 正式实验代码 `b426398`，从相同原始模型起步。full01 使用 `configs/full.json`，noback01 使用 `configs/noback.json`，仅 λ 不同。K=6，最多两遍训练任务、12 次非均匀组更新，每组 2 个 PPO epoch，lr=8e-5。评估 K=4、温度 0.6，首个样本、四次平均和至少一次成功分开统计。评估集不得用于调参。
- 本机 WSL 根目录控制器设置环境后执行 `python3 -u -m mile.run --run full01 --config configs/full.json --mode all`。控制器一次只运行一个，检查 `tail logs/full01-all.log; tail runs/full01/worker.log; cat runs/full01/train.json`。远端检查 `nvidia-smi; ls -l /root/autodl-tmp/mile/runs/full01`。训练按 train.json 和压缩轨迹续跑，勿并发或覆盖已保存权重。对照随后以同样方法启动 `--run noback01 --config configs/noback.json --mode train`，随后 `--mode post`。
- 19:30 训练在 mpmath-713 上因相同快照两次验证结果不同而自动中断。已保留日志，未将不一致的组计为失败或纳入更新。该仓库 test_eig_dyn 使用 mp.rand()，初始状态另测 16 次未重现波动，不能断定唯一原因。仅该仓库在 pytest 入口固定全局随机种子 42，两个 mpmath 任务均重新通过三态检查。19:32:24 在 `fa790ce` 使用同一条命令从 step-002（1d17186a0a51）重载优化器和权重，复跑相同采样种子后通过一致性检查。原始启动及恢复日志均追加在 `logs/full01-all.log`。
- 19:33 冻结独立的 `configs/split-extra.json`，新增 9 个训练仓库的开发任务和 10 个留出评估任务。与主划分无任务交叉，所有训练仓库与所有评估仓库互斥。该划分不参与主实验训练和调参，后续按预算用于扩大样本。
- pilot01（`af0c358`，已结束）在真实 PyPika 任务上生成 4 条共 40 步，2 条通过，1 条修好后退化。19:22:22 完成一次在线更新，参数 L2 变化 0.133948，1,662 生成 token 参与，108,255 输入 token 屏蔽，重载误差 0。日志 `logs/pilot01-train.log`，轨迹 `runs/pilot01/*.json.gz`，本地检查点 `artifacts/pilot01/step-001`。正式运行前按失败轨迹适配允许的 pytest 输入格式和工具提示。
- 已获 SSH 授权。云端目录 `/root/autodl-tmp/mile`，RTX 6000D 85,651 MiB，数据盘 50 GB，Python 3.12.3、torch 2.8.0+cu128、Transformers 5.8.0、PEFT 0.19.1、FLA 0.4.2。容器不允许 unshare，在本机 WSL 隔离执行仓库代码。通过 SSH 标准流传递模型可见内容和训练信号。
- Qwen3.5-4B 后训练版来自公开 ModelScope，对照 HF `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a` 校验。云端查 `tail logs/parts.log; du -sh models; nvidia-smi`。
- 已调用官方 builder、filternorm、pytest 日志解析器和完整 milestone_reward。44 个候选中 30 个通过三态实测。固定 `configs/split-v1.json` 含 18 训练、12 评估，仓库互斥。详见 `logs/prepare-v3.log`、`data/qualification`。其余 14 个环境或参考验证不符，未纳入策略评估。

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
