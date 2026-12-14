# SWE-MILE 小模型复现交接

**更新时间 2026-12-14 22:09（北京时间）｜第一组已完成，guided01 在训，第二种子排队。服务器计费中。**

用户已授权本次 SSH 与 10 小时使用期，到 2026-12-15 04:51（北京时间）。控制器在 04:44 前预留退出时间，远端模型进程由 timeout 最晚 04:45 终止。用户自行关机。GPU 预计长时间闲置时立即通知用户，禁止代关机或未经确认追加费用。实例单价未知。无新增模型 API。这里不记凭据。

## 最新进度

- 2026-12-14 22:09 第一组 44 次指定测试过测覆盖 9 道题。额外行为测试先验证原始失败、参考修复再检查成功补丁，三种策略各剩 5 次通过。事后分析不用于训练或选择策略，详见 docs/cases.md。已修复汇总脚本对早期训练异常的漏计，保留 1 次 mpmath 中断记录。

- 2026-12-14 22:04 工具复测已完成首组采样，主研究所有留出题的判分、逐步分词、原始采样策略均可追溯。

- 22:03 以代码 03b36bb 开始 guided01，WSL 会话 90788 先执行三模型工具复测，再做 guidedextra01。日志 `logs/guided-queue.log`。独立会话 30752 等待 `runs/.guided.lock` 释放和 guided-extra 结果，随后合并两种接口、依次启动第二组种子和对齐更新次数的评估。日志 `logs/replica-queue.log` 与 `logs/matched-queue.log`。禁止同时启动第二个训练队列，勿编辑正在执行的 shell 文件。
- 全部 full01、noback01 和 pilot01 共 23 个检查点已验证，导出 `artifacts/exports/full01-step-012.zip` 与 `artifacts/exports/noback01-step-010.zip`。两者均通过独立 PEFT 加载。中间检查点也有完整优化器状态。
- 各新实验结束后同步最终权重，在模型机用 scripts/load_adapter.py 独立加载并取回结果。执行分词复核、导出与 WSL 回放，最后运行 `bash scripts/verify_study.sh`。完成 README、项目总结、离线报告与交接。详见 [复现说明](docs/reproduce.md) 和 [实验设计](docs/study.md)。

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

- 22:03 第一组 22 道留出题三模型全部完成。原始模型、full01、noback01 分别通过 13/88、17/88、14/88，任一次解决 7/22、8/22、5/22。所有 264 次评估终局的独立重测和逐步分词均已通过，无环境剔除。相对基线改善 3 题、退步 1 题，去掉 Click 后净差为零。见 [合并摘要](results/paired-all/summary.json)。
- noback01 于 21:26 左右完成训练，36 组、216 条，26 组全败，10 次更新、20 个优化步、26,215 个生成 token。所有终局和 148 个探测已回放。两分支第一组生成完全相同，仅 1 条后续输入因公开测试耗时不同，第二训练种子同步移除这项噪声。两分支最大首轮损失复核误差低于 3e−8。full01 有 6,337 个训练 token 受到非零回传。

- pilot01 在 PyPika #96 上实跑 4 条轨迹，2 条通过。1 次更新，1,662 个生成 token 参与梯度，屏蔽 108,255 个输入 token。LoRA 参数 L2 变化 0.133948。第 2 条轨迹第 9 步过测、第 10 步引入一项 P2P 回归，第 9 步得到 −0.00410 的回传。原始动作和信用明细见 [回归案例](results/pilot01/regression.json)。
- full01 完成 34 组、204 条轨迹、12 次更新、24 个优化步、27,695 个生成 token。22 组全败被过滤，11 组二元结果混合，1 组全部成功但限轮奖励不同。峰值 49.941 GiB。204 个训练终局、148 个中间状态和 96 个主集评估终局均回放一致。原分词器重建 2,634 轮输入和输出，与存档完全匹配。
- 主集 12 题，原始模型首条 1/12、平均 7/48、任一次 4/12，full01 为 2/12、10/48、5/12。无环境异常。原始配对差 +6.25 个百分点，仅两题改善。不能据此断言回传有效。额外行为审查发现 Click #2417 的三个训练后过测尝试中两条未保留自定义类，#1755 在布尔默认值上均有遗漏，#2369 的新增成功通过了额外检查。事后检查不用于训练或选模。

## 关键环境与历史

- 上游固定为 346d85233c698227d320e3d14e9fe9df65e223ee，目录 SWE-MILE 保持原样。已读根目录技术方案、本地论文第 2 节和附录 B、上游 README 与启动脚本。bug_repair 的实际定位权重 0.05、验证 0.2、λ=0.2、γ=0.9、格式权重 0.25。上游复用范围及单卡差异见 [算法说明](docs/method.md)。
- 数据为上游固定 SWE-rebench V2 Filtered Verified。1,952 条 Python 记录经 filternorm 剩 887。77 个候选经过原始失败、标准补丁通过、重置复现的三态筛选，18 道训练、9 道开发、12+10 道留出题。训练和评估各 8 个仓库，交集为空。清单见 results/dataset。
- 云端单卡 RTX 6000D 85,651 MiB，Python 3.12.3、PyTorch 2.8.0+cu128、Transformers 5.8.0、PEFT 0.19.1、FLA 0.4.2。模型来自公开 ModelScope，按 Qwen/Qwen3.5-4B 的 HF revision 851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a 校验。容器不允许创建隔离命名空间，改用 WSL Ubuntu 22.04、Python 3.10.12、bubblewrap 本地断网验证。
- 代码 af0c358 为 pilot，b426398 为主实验。full01 于 19:23:55 启动，19:30 在 mpmath-713 发现验证漂移，异常组被中止，未计入更新。仅该仓库固定 Python 全局随机数为 42，重新做三态检查，19:32:13 在 fa790ce 从 step-002 恢复。20:14:30 训练完成，20:33:22 主评估完成。日志 logs/full01-all.log。
- 初次等锁脚本运行中被修改，锁释放后读取旧偏移出现 EOF。确认未启动对照和锁已释放后，于 20:34:11 从 ablation 恢复。未重跑主实验。新接口复测在 cc12da0 固定设计，16df9bf 引入独立开关。第二训练种子方案 088a23f。实际更新数对齐方案 3bfbc10。所有更改保留在本地，未推送。
