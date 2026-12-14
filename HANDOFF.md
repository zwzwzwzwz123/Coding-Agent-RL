# SWE-MILE 小模型复现交接

**更新时间 2026-12-14 23:35（北京时间）｜第二训练种子已从连接重置恢复，会话 92157。实例持续计费。**

同一台 RTX 6000D 的授权最晚到 2026-12-15 14:51。当前控制器和传输设到 14:44，模型进程由 timeout 保护到 14:45。用户自行关机，不代关机。GPU 长时间不需要立即通知用户。不能未经确认增加费用、换服务器或调用额外 API。未提供单价。仓库内不保存凭据。

## 最新进度

- 2026-12-14 23:35 约 23:34 会话 30752 因 SSH 断连退出。远端仅有已确认的 step-001/002，第三次更新尚未发生。按进程工作目录和父子关系确认并停止失联 worker。23:35:08 以 c04784f 恢复，92157 顺序执行 replicate.sh 与 matched.py 01 02，采用延长后的截止时间。full02 从已核验的 step-002 和第 11 组 seed 162803 续跑。详见 [断连复盘](docs/engineering.md)。

- 2026-12-14 23:31 不更改主研究。另对 39 个公开候选进行隔离验证，9 题通过两轮三态检查，来自 7 个未参与任何既有划分的仓库。已冻结 [补充集](configs/split-reserve.json)，仅在主研究时间充足时追加验证。

- 2026-12-14 23:23 23:21:10 guidedextra01 结束，90788 成功退出，随后 30752 自动启动 full02，首组 4/6 通过且完成更新。guided 接口同一 22 题基线、full01、guided01 分别 6/88、13/88、13/88，264 次终局和全部分词已核验。原研究除 pilot 外已用仅含 4 个公开字段的任务重建 1,164 条对话，共 10,293 轮，仅 205 处测试页脚耗时不同。下一步核对第二种子的更新与检查点。

- 2026-12-14 23:14 旧队列 90788 继续 guidedextra01。30752 等其完成后依次运行第二训练种子和步数对齐评估。勿修改运行中的 shell 文件或并行启动其他 GPU 训练。全量原始轨迹在本地 runs，模型工作目录为已授权服务器的 /root/autodl-tmp/mile，权重已下载到本地 artifacts。
- 扩展已完成 60 训练、9 开发、32 留出的三态核验和 90 个测试依赖检查。训练与评估无仓库重叠。27 项测试在 WSL 通过。工具候选、真实显存测试、按开发集选工具、共同重试清单及预算对照代码都已准备，尚未启动扩展 GPU 队列。新工具与追加实验设计见 [扩展协议](docs/scale-study.md)。
- 原研究已完成 pilot01、full01、noback01、guided01，32 个检查点均已下载核验。原始接口 22 题的基线、full01、noback01 分别 13/88、17/88、14/88。264 次终局独立回放一致。full01 只有 8 道独立题进入更新。27,695 个更新 token 中有 1,499 个受到至少 5 步后的净回传。补充行为验证三臂各剩 5 次通过。不能据第一组宣称稳定增益。
- guided01 主集 12 题同接口评估，原始、guided01、full01 依次 4/48、7/48、8/48。144 次终局已重测，评估与训练分词核验通过。禁止用留出分数调整训练。

## 接手操作

先在 WSL 项目根目录查看日志、进程及检查点。仅在确认旧进程退出后续跑，保留同名档案。运行时把授权及 SSH 配置设置在环境变量中，详见 [复现说明](docs/reproduce.md)。

```bash
tail -n 2 logs/{guided,replica,matched}-queue.log
tail -n 1 runs/*/events.jsonl | cut -c1-160
flock -n runs/.paired.lock true && echo free || echo active
flock -n runs/.guided.lock true && echo free || echo active
git log -3 --oneline
```

旧队列按进度使用 `bash scripts/guided.sh`、`bash scripts/replicate.sh`、`python3 scripts/matched.py 01 02`。完成后执行分词、独立重测、所有权重 SHA256、最终 PEFT 加载及 `bash scripts/verify_study.sh`。每次修改 mile 目录要及时本地提交，启动时会记录所有 Python 源码摘要。禁止覆盖原始实验或推送仓库。

扩展依次用 `scripts/gpu_checks.py memory`、`scripts/dev_scale.sh`、`scripts/scale_plan.py`、`scripts/scale.sh`，先以训练与开发侧证据冻结配置。预留正式评估、消融和权重传输的时间。正式核验用 `bash scripts/verify_scale.sh`。步骤、变量和注意事项见复现说明第 7–8 节。

## 证据与技术索引

| 文档 | 交接重点 |
|---|---|
| [原研究时间线](docs/legacy-log.md) | 原始设置、代码提交、运行时间和故障恢复 |
| [算法与实现](docs/method.md) | 官方复用边界、损失掩码、信用回传、真实编辑回归 |
| [技术复盘](docs/engineering.md) | 沙箱限制、随机漂移、计时噪声、格式失败、行号编辑、有效 LoRA 增量 |
| [原研究设计](docs/study.md) 与 [扩展设计](docs/scale-study.md) | 数据隔离、评估口径、同预算和更新数对齐 |
| [案例](docs/cases.md) | 指定测试与实际行为的差距，真实修复及退步 |
| [复现操作](docs/reproduce.md) | 环境、启动、恢复、导出和独立重测 |
