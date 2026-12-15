# SWE-MILE 小模型复现交接

**更新时间 2026-12-15 09:51（北京时间）｜主评估进行中，已登记预算允许时的补充验证。**

同一台 RTX 6000D 的授权最晚到 2026-12-15 14:51。当前控制器和传输设到 14:44，模型进程由 timeout 保护到 14:45。用户自行关机，不代关机。GPU 长时间不需要立即通知用户。不能未经确认增加费用、换服务器或调用额外 API。未提供单价。仓库内不保存凭据。

## 最新进度

- 2026-12-15 09:51 主评估使用唯一 GPU 队列 56722。先执行已定计划的主评估、对齐、补充、可选第二评估种子，再按时间门槛依次检查首批实际梯度、训练模型短预算。均为固定权重评估和训练侧机制复核，不做留出选模。见 [实验协议](docs/scale-study.md)。

- 2026-12-15 09:46 56722 的长预算基线持续采样。离线重算 8 个训练运行，扩展完整回传原报 64 个翻转 token，实为代数零变为 −0.0324。按 10⁻¹² 容差改记 0 个实质翻转和 64 个从零变非零。原 full02 的 25 个实质翻转未变。见 [精度复核](docs/engineering.md)。31 项测试通过。

- 2026-12-15 09:38 09:34:14 关闭回传共 84 组、504 条、24 个更新组、15 道独立题、10 个仓库、48 个优化步、97,122 个训练 token，回传全零。两臂顺序一致，共 49 个更新组、98 个优化步，49 套权重均取回。合计 1,008 个终局、1,175 个探测和 11,792 轮分词核验通过。正式评估前已锁定最后 25/24 次更新，另对齐到 24 次，见 [冻结计划](results/scale-study/plan.json)。两套标准 PEFT 加载通过。主队列依次为长预算基线、完整、关闭回传、短预算基线，见 logs/scale-eval.log。

- 原研究在本地版本 `b111e26` 完成核验。1,072 条训练轨迹、880 条评估轨迹、697 个训练探测、17,211 轮分词、49 个检查点和 98 个优化步均已复核。22 题两种子最终策略相对基线 +2.84 个百分点，相对关闭回传 −0.57 个百分点，均不能证明稳定提升。见 [原研究结果](docs/original-results.md) 与 [完整核验](results/evidence/)。
- 扩展训练 60 题、开发 9 题、主留出 32 题、补充留出 9 题均基于独立三态验收，留出与训练、开发仓库隔离。单卡实测 10,240 上下文、768 单步输出、6 条并行时生成峰值 16.686 GiB，反向峰值 65.188 GiB，余量 17.861 GiB。见 [压力测试](results/scale-dev/memory-10240-768-6.json)。

## 接手操作

在本机 WSL Ubuntu 22.04 的项目根目录检查日志和锁。云端模型位于同一台已授权服务器的 `/root/autodl-tmp/mile`。运行时通过授权环境变量传入连接与截止时间，详见 [复现操作](docs/reproduce.md) 第 3、7、8 节。不要改写正在执行的 shell 文件。先确认旧进程退出、已确认的更新与远端策略一致，再使用原运行名恢复。不要覆盖历史记录。

```bash
export MILE_CACHE="$HOME/.local/share/swe-mile-scale"
export PYTHONPATH="$MILE_CACHE/tools-deps:$PWD/SWE-MILE"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
tail -n 2 logs/dev-queue.log logs/scale-*.log
flock -n runs/.paired.lock true && echo free || echo active
flock -n runs/.guided.lock true && echo free || echo active
git log -3 --oneline
```

现有主队列按长基线、完整、关闭回传、短基线的顺序运行。结束并核验后，依次执行 `bash scripts/scale.sh matched` 和 `python3 scripts/reserve.py`，前提是授权时间允许。若仍有足够余量，执行 `python3 scripts/scale_repeat.py run`，按事先规定的用时条件决定是否做第二评估种子。所有 GPU 任务结束即通知用户。然后离线复核所有实际完成阶段的公开反馈、分词和独立重放，执行 `bash scripts/verify_scale.sh`。冻结策略和超参不因评估成绩改变。

## 证据与技术索引

| 文档 | 交接重点 |
|---|---|
| [扩展实验时间线](docs/scale-log.md) | 开发工具比较、训练首遍、共同重试与阶段性核验 |
| [原研究时间线](docs/legacy-log.md) | 原始设置、代码提交、运行时间和故障恢复 |
| [算法与实现](docs/method.md) | 官方复用边界、损失掩码、信用回传、真实编辑回归 |
| [技术复盘](docs/engineering.md) | 沙箱限制、随机漂移、计时噪声、格式失败、行号编辑、有效 LoRA 增量 |
| [原研究设计](docs/study.md) 与 [扩展设计](docs/scale-study.md) | 数据隔离、评估口径、同预算和更新数对齐 |
| [案例](docs/cases.md) | 指定测试与实际行为的差距，真实修复及退步 |
| [复现操作](docs/reproduce.md) | 环境、启动、恢复、导出和独立重测 |
| [面试备忘](docs/interview.md) | 从真实更新、信用翻转和故障恢复讲到消融结论的边界 |
