# SWE-MILE 小模型复现交接

**更新时间 2026-12-14 21:39（北京时间）｜主集三模型已完成，extra01 运行中，服务器计费中。**

用户已授权本次 SSH 与 10 小时使用期，到 2026-12-15 04:51（北京时间）。控制器在 04:44 前预留退出时间，远端模型进程由 timeout 最晚 04:45 终止。用户自行关机。GPU 预计长时间闲置时立即通知用户，禁止代关机或未经确认追加费用。实例单价未知。无新增模型 API。这里不记凭据。

## 最新进度

- 2026-12-14 21:39 第一批 12 题基线、full01、noback01 通过 7/48、10/48、6/48，任一次解决 4/12、5/12、2/12。144 次评估均已独立重测。noback01 检查点 SHA256、PEFT 独立加载、输入输出逐步分词、216 个训练终局及 148 次探测已核验。导出 artifacts/exports/noback01-step-010.zip。脚本 scripts/matched.py 将比较相同 10 次策略更新下的结果。当前只有 WSL 会话 90788 的模型队列。

- 2026-12-14 21:27 21:26 左右关闭回传对照结束训练，36 组、216 条、28 条训练过测，26 组全败，10 次更新、20 个优化步，训练 26,215 个 token。已独立验证 216 个终局和 148 个中间状态。初始和第一批回复证据在 results/ablation-full01/。原队列 90788 继续。下载对照最终检查点 step-010（bb270efa0828）会话 96541。在全部三模型研究和第二种子结束后用 python3 scripts/matched.py 01 02 复测实际更新数对齐的权重。

- 正在运行的是本地 WSL 控制器会话 90788，按顺序执行 `bash scripts/paired.sh ablation` 和 `bash scripts/guided.sh`。当前 noback01 已完成 34 组及 9 次参数更新。日志 `logs/paired-queue.log`、`logs/guided-queue.log`。不要并发或改写正在执行的 shell 脚本。
- 原始训练 full01 及第一批评估均完成。主权重 `artifacts/full01/step-012`，另有 `artifacts/exports/full01-step-012.zip`。全部十二个检查点已校验 4 个文件的 SHA256。最终 adapter 的参数摘要前缀为 d8807e472d0b，独立 PEFT 进程加载后平均绝对 logits 改变量 0.137267。重载后抽查的对数概率最大差为 0。
- 下一步在 noback01 训练完成后先下载最终权重并校验，原队列会继续 post 评估、extra01 三模型扩展评估和新接口 guided01、guidedextra01 复测。第一组完成后生成 `python3 scripts/aggregate.py paired`，新接口复测完成后生成 `python3 scripts/aggregate.py both`。其后按授权余量执行第二训练种子和对齐更新数的评估。完整设计见 [docs/study.md](docs/study.md)。
- 复核需执行 `scripts/tokens.py`、`scripts/checkpoints.py --final`、`scripts/load_adapter.py`、`scripts/export_adapter.py`，所有研究完成后再执行 `bash scripts/verify_study.sh`。项目总结、最终 README、离线报告及交接待最终数据。详见 [复现步骤](docs/reproduce.md)。

## 接手先查

在项目根目录的 WSL 终端中执行。查看实际的 events.jsonl、checkpoint 和最后日志，再决定是否续跑。模型进程工作目录为云端 /root/autodl-tmp/mile，控制器和轨迹位于本地。MILE_WORKER 与截止时间须在已授权终端设置。

```bash
export PYTHONPATH="$HOME/.local/share/swe-mile-lab/tools-deps:$PWD/SWE-MILE"
tail -n 2 logs/paired-queue.log logs/guided-queue.log
tail -n 1 runs/*/events.jsonl
flock -n runs/.paired.lock true && echo free || echo active
git -C SWE-MILE rev-parse HEAD
```

确认所有活动控制器已退出后，原始研究从 `bash scripts/paired.sh ablation` 续跑，仅扩展时可用 `bash scripts/paired.sh extra`。复测从 `bash scripts/guided.sh` 继续。第二种子使用 `bash scripts/replicate.sh`，步数配对用 `python3 scripts/matched.py 01 02`。均在已有权重和记录之上恢复。禁止覆盖同名检查点。

## 已核实的结果

- pilot01 在 PyPika #96 上实跑 4 条轨迹，2 条通过。1 次更新，1,662 个生成 token 参与梯度，屏蔽 108,255 个输入 token。LoRA 参数 L2 变化 0.133948。第 2 条轨迹第 9 步过测、第 10 步引入一项 P2P 回归，第 9 步得到 −0.00410 的回传。原始动作和信用明细见 [回归案例](results/pilot01/regression.json)。
- full01 完成 34 组、204 条轨迹、12 次更新、24 个优化步、27,695 个生成 token。22 组全败被过滤，11 组二元结果混合，1 组全部成功但限轮奖励不同。峰值 49.941 GiB。204 个训练终局、148 个中间状态和 96 个主集评估终局均回放一致。原分词器重建 2,634 轮输入和输出，与存档完全匹配。
- 主集 12 题，原始模型首条 1/12、平均 7/48、任一次 4/12，full01 为 2/12、10/48、5/12。无环境异常。原始配对差 +6.25 个百分点，仅两题改善。不能据此断言回传有效。额外行为审查发现 Click #2417 的三个训练后过测尝试中两条未保留自定义类，#1755 在布尔默认值上均有遗漏，#2369 的新增成功通过了额外检查。事后检查不用于训练或选模。

## 关键环境与历史

- 上游固定为 346d85233c698227d320e3d14e9fe9df65e223ee，目录 SWE-MILE 保持原样。已读根目录技术方案、本地论文第 2 节和附录 B、上游 README 与启动脚本。bug_repair 的实际定位权重 0.05、验证 0.2、λ=0.2、γ=0.9、格式权重 0.25。上游复用范围及单卡差异见 [算法说明](docs/method.md)。
- 数据为上游固定 SWE-rebench V2 Filtered Verified。1,952 条 Python 记录经 filternorm 剩 887。77 个候选经过原始失败、标准补丁通过、重置复现的三态筛选，18 道训练、9 道开发、12+10 道留出题。训练和评估各 8 个仓库，交集为空。清单见 results/dataset。
- 云端单卡 RTX 6000D 85,651 MiB，Python 3.12.3、PyTorch 2.8.0+cu128、Transformers 5.8.0、PEFT 0.19.1、FLA 0.4.2。模型来自公开 ModelScope，按 Qwen/Qwen3.5-4B 的 HF revision 851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a 校验。容器不允许创建隔离命名空间，改用 WSL Ubuntu 22.04、Python 3.10.12、bubblewrap 本地断网验证。
- 代码 af0c358 为 pilot，b426398 为主实验。full01 于 19:23:55 启动，19:30 在 mpmath-713 发现验证漂移，异常组被中止，未计入更新。仅该仓库固定 Python 全局随机数为 42，重新做三态检查，19:32:13 在 fa790ce 从 step-002 恢复。20:14:30 训练完成，20:33:22 主评估完成。日志 logs/full01-all.log。
- 初次等锁脚本运行中被修改，锁释放后读取旧偏移出现 EOF。确认未启动对照和锁已释放后，于 20:34:11 从 ablation 恢复。未重跑主实验。新接口复测在 cc12da0 固定设计，16df9bf 引入独立开关。第二训练种子方案 088a23f。实际更新数对齐方案 3bfbc10。所有更改保留在本地，未推送。
