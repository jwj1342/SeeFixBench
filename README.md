<h1 align="center">SeeFixBench</h1>

<p align="center">评估视觉验证反馈能否帮助编码模型诊断并修复三维程序缺陷。</p>

SeeFixBench 是论文 *Seeing Is Not Repairing: Benchmarking Feedback for 3D Programs* 的基准、实验代码与复现入口。

项目研究“验证即主动感知”：对于由大模型生成的三维程序，verifier 通过比较参考程序和候选程序在不同视角、关节状态下的渲染，判断结构与运动学缺陷，并向编码模型提供修复反馈。SeeFixBench 保持编码模型看到的渲染输入不变，仅改变 verifier 反馈，从而直接测量不同反馈对修复成功率的影响。

## 系统架构

```text
┌─────────────────┐
│ Frozen dataset  │
│ programs + scan │
└────────┬────────┘
         │
         ├───────────────────────────────┐
         ▼                               ▼
┌─────────────────┐             ┌─────────────────┐
│ Verifier train  │             │ Main repair     │
│ and evaluation  │             │ harness         │
└────────┬────────┘             └────────┬────────┘
         │ verdicts                       │ current program
         │                                ▼
         │                       ┌─────────────────┐
         └──────────────────────▶│ Feedback judge  │
                                 └────────┬────────┘
                                          │ feedback
                                          ▼
                                 ┌─────────────────┐
                                 │ Coding model    │
                                 │ + complete scan │
                                 └────────┬────────┘
                                          │ exact text edits
                                          ▼
                                 ┌─────────────────┐
                                 │ Patch validation│
                                 │ + runtime audit │
                                 └────────┬────────┘
                                          │
                                          ├── next round, at most 3
                                          ▼
                                 ┌─────────────────┐
                                 │ Final scoring   │
                                 └─────────────────┘
```

编码模型在所有修复条件下接收完整 fixed scan。不同 verifier 的自身输入可以是静止观察或完整扫描，但条件之间传给编码模型的图像保持一致，只改变反馈部分。

普通 verifier 与编码模型均无法访问参考源码、注入标签或独立审计结果；`gold` 条件基于这些特权信息构造 privileged feedback upper bound。

## 使用示例

仓库内置一个四案例工程 pilot，无需调用大模型或使用 GPU，即可验证案例加载、固定扫描、补丁应用、独立审计和结果记录链路。

```bash
source scripts/setup_local.sh

CASES=results/2026-09-12/output/repair-pilot-prepared-v2
OUT=output/repair-smoke

python scripts/run_repair_table.py \
  --cases "$CASES" \
  --config "$CASES/config.yaml" \
  --out "$OUT" \
  --judges none \
  --generator scripted-fix \
  --rounds 1 \
  --case-ids 12292f5ccd44d23b00c6eeb2
```

运行完成后，输出目录结构如下：

```text
output/repair-smoke/
├── cache/
└── scripted-fix/
    └── none/
        ├── episodes.jsonl
        └── <case-id>/
            ├── initial.audit.private.json
            ├── result.json
            └── round-000/
```

该示例只验证工程链路，不构成 SeeFixBench 论文实验结果。

## 快速安装

### 环境要求

- Python 3.12；
- Node.js 与 npm；
- Bash；
- Linux、macOS，或 Windows WSL2。

```bash
git clone https://github.com/jwj1342/SeeFixBench.git
cd SeeFixBench

bash scripts/bootstrap_local.sh
source scripts/setup_local.sh
python scripts/check_browser.py
```

安装脚本会自动创建 `.venv-local/` 虚拟环境、安装固定依赖、下载 Playwright Chromium，并构建 `web/dist` 中的 Three.js runtime。

每次打开新终端时，请先执行：

```bash
source scripts/setup_local.sh
```

## 快速开始

运行不依赖完整数据集、模型权重或外部 API 的 repair 单元测试：

```bash
python -m pytest -q \
  tests/unit/test_repair.py \
  tests/unit/test_repair_judges.py \
  tests/unit/test_repair_runner_retry.py \
  tests/unit/test_summarize_repair_table.py
```

缺少完整 repair pack 时，依赖真实数据的少量测试会跳过；合成 fixture、修复循环、verdict 校验、缓存、重试和汇总测试仍可运行。

完整默认测试：

```bash
pytest
```

浏览器集成测试：

```bash
pytest -m browser
```

浏览器测试需要先完成 Playwright Chromium 安装和 `web/dist` 构建。

## 数据集与缺陷分类

### SeeFixBench

[下载 SeeFixBench](https://github.com/jwj1342/SeeFixBench/releases/tag/dataset-seefixbench-v1.1)

SeeFixBench 是论文正文使用的主数据集，数据集共包含 900 个案例：

| Split | 原始案例 |
|---|---:|
| Train | 600 |
| Validation | 120 |
| Test | 180 |
| 合计 | 900 |

Validation 排除 16 个隔离案例后，默认准入 104 例：

- 60 个 clean 案例；
- 44 个 defective 案例；
- Easy／Medium／Hard 分布为 39／35／30。

### SeeFixBench-Split

[下载 SeeFixBench-Split](https://github.com/jwj1342/SeeFixBench/releases/tag/dataset-seefixbench-split-v1.0)

SeeFixBench-Split 是论文附录单独报告的 alternative evaluation split，沿用与 SeeFixBench 相同的原始 Train／Validation／Test 物体划分，但采用不同的标签和准入规则，不是重新随机划分。

其 repair subset 包含 58 个具有曝光记录的注入案例，Easy／Medium／Hard 分布为 20／19／19。

## Main Repair Harness

Main Repair Harness 在冻结案例上执行最多三轮迭代修复：

1. 渲染参考程序和当前候选程序的 fixed scan；
2. 根据实验条件生成 verifier 反馈；
3. 将当前源码、完整 fixed scan、反馈和历史尝试提供给编码模型；
4. 接收一组事务式精确文本编辑，或接收停止决定；
5. 验证并应用补丁；
6. 对新程序执行独立审计；
7. 在未达到轮数上限且编码模型未停止时进入下一轮；
8. 使用最终程序进行统一评分。

查看完整命令行参数：

```bash
python scripts/run_repair_table.py --help
```

常用参数：

| 参数 | 用途 |
|---|---|
| `--cases` | 案例目录或冻结 repair pack。 |
| `--out` | 输出、缓存与 episode 日志根目录。 |
| `--judges` | 一个或多个反馈条件。 |
| `--generator` | `api`、`scripted-stop` 或 `scripted-fix`。 |
| `--generator-model` | 覆盖 `.env` 中的编码模型 ID。 |
| `--rounds` | 最大修复轮数；论文主实验为 `3`。 |
| `--case-ids` | 只运行指定案例 ID。 |
| `--model-root` | 本地 Qwen3-VL 基础模型目录。 |
| `--adapter` | 微调 verifier 的 LoRA checkpoint。 |
| `--labels` | Repair pack 对应的冻结 annotation。 |
| `--episodes` | 逐观察曝光和 Evidence 目标。 |

运行支持断点恢复：

- 状态为 complete 的 episode 自动跳过；
- `generator_error` episode 在重新提交时再次运行；
- 正常结束的模型回复可以复用缓存；
- 截断回复不进入生成器缓存。

### 反馈条件

Verifier 输出结构化 verdict：

```text
pass
fail
uncertain
```

有效性要求：

- 每个 finding 必须引用至少一个存在的观察步骤；
- `fail` 必须包含至少一个 finding；
- `pass` 不能包含 finding；
- 无效 verdict 会转换为 `uncertain` 并记录原因。

| 论文条件 | Runner ID | 反馈内容 |
|---|---|---|
| No verifier | `none` | 仅提供完整 fixed scan，不添加验证结论。 |
| Pixel difference | `pixel` | 报告各观察格的参考／候选像素差，不提供缺陷类别或部件。 |
| Zero-shot VLM，rest | `zs8b_screenshot` | Verifier 仅根据静止观察生成 verdict。 |
| Zero-shot VLM，fixed scan | `zs8b_sweep` | Verifier 根据完整 fixed scan 生成 verdict。 |
| API zero-shot verifier | `zsapi_sweep` | 通过兼容 API 调用 fixed-scan verifier。 |
| Fine-tuned Ordinary | `ours_2b_ordinary` | 使用 Ordinary SFT checkpoint。 |
| Fine-tuned Evidence | `ours_2b_evidence`、`ours_8b_evidence` | 使用 Evidence SFT checkpoint。 |
| Ground-truth diagnosis | `gold` | 根据注入记录和特权审计构造反馈上界。 |

### 成功判据

Verifier 输出不直接决定修复成功。最终程序需同时通过以下独立检查：

- 各部件在规定关节状态下的 bounding-box IoU 不低于 `0.9`；
- surface Chamfer distance 不高于 `5 mm`；
- triangle 数量不超过参考程序；
- draw-call 数量不超过参考程序；
- 能在冻结 Three.js runtime 中正常执行；
- 满足规定的运行时预算。

## 模型配置与批量运行

### 配置 API 模型

复制 `.env.example` 为 `.env`：

```bash
cp .env.example .env
```

分别为 `generator`、`judge` 和 `diagnosis` 配置 provider 与完整模型 ID。支持的接口包括：

- OpenAI Responses；
- Anthropic Messages；
- Gemini Developer API；
- OpenAI-compatible Chat Completions；
- OpenRouter。

环境变量优先于 `.env`。真实密钥不得提交到仓库。

只检查配置、不调用 API：

```bash
python -m turnitover models-check
```

单案例真实 API 测试：

```bash
python scripts/run_repair_table.py \
  --cases results/2026-09-12/output/repair-pilot-prepared-v2 \
  --config results/2026-09-12/output/repair-pilot-prepared-v2/config.yaml \
  --out output/repair-api-one \
  --judges none \
  --generator api \
  --rounds 3 \
  --case-ids 12292f5ccd44d23b00c6eeb2
```

该命令用于检查真实生成器接入，但使用的是工程 pilot，不应报告为 SeeFixBench 主实验结果。

### 主实验案例列表

Main Repair Experiment 使用 v1.1 Validation 中的 44 个准入 defective cases。

生成或检查 `eligible-v11.txt` 时，应从 v1.1 annotation 中选择：

- `split == "validation"`；
- `admission == "eligible"`；
- `labels` 非空。

最终列表必须恰好包含 44 个 case ID。

仓库中的旧 `docs/results/repair-eligible.txt` 对应 SeeFixBench-Split 的 58-case v1.0 口径，不能作为正文主实验分母。

### 集群批量运行

大规模训练、推理和修复应通过集群调度器运行。以下为无模型 verifier 条件的通用 Slurm 模板：

```bash
CASES=/path/to/three-tier-900-validation-repair-58-v1 \
EXPORT900=/path/to/three-tier-900-sft-v1.1 \
OUT=/path/to/output \
JUDGES="none" \
GENERATOR=api \
ROUNDS=3 \
CASE_IDS_FILE=/path/to/eligible-v11.txt \
sbatch \
  --account=<account> \
  --partition=<partition> \
  --cpus-per-task=4 \
  --mem=16G \
  --time=08:00:00 \
  scripts/slurm/repair_table.sbatch
```

`EXPORT900` 目录应包含与 v1.1 数据发布对应的：

```text
annotations.private.jsonl
validation.episodes.jsonl
```

需要本地 Qwen verifier 的条件还必须提供基础模型、对应 LoRA checkpoint，并申请 GPU。

集群账户、分区、模块、GPU 类型、网络配置和输出路径必须按实际环境设置。历史 Vulcan 路径或账户不能直接复制到其他集群。

### 结果汇总

每个 judge 必须使用相同的 case list 和分母：

```bash
python scripts/summarize_repair_table.py \
  --out /path/to/output \
  --cases /path/to/three-tier-900-validation-repair-58-v1 \
  --labels /path/to/three-tier-900-sft-v1.1/annotations.private.jsonl \
  --case-ids-file /path/to/eligible-v11.txt
```


## 项目结构

```text
turnitover/   核心 Python 包：渲染、verifier、repair loop、独立审计与模型接口
web/          Three.js runtime 与 window.harness
configs/      渲染、数据生成和 repair pack 配置
scripts/      环境配置、实验执行、修复、分析和 Slurm 脚本
tests/        单元测试与浏览器集成测试
docs/         协议、模型、实验与数据流水线文档
results/      进入版本控制的轻量测量快照
models/       本地模型目录说明；模型权重不进入版本控制
output/       本地运行结果；除已保存示例外默认不进入版本控制
```

## 文档

| 主题 | 内容 | 链接 |
|---|---|---|
| 本地安装 | Python、Node.js、Chromium 与 WSL2 配置 | [打开文档](docs/local-setup.md) |
| 模型配置 | Provider、角色、环境变量和接口边界 | [打开文档](docs/models.md) |
| Repair Harness | Judge 条件、缓存、输入格式和汇总指标 | [打开文档](docs/repair-table.md) |
| Repair Loop | 精确编辑、独立审计和失败处理 | [打开文档](docs/repair-experiment.md) |
| 系统架构 | 模块边界与数据流 | [打开文档](docs/architecture.md) |
| 浏览器协议 | Three.js runtime 与结构化记录 | [打开文档](docs/protocol.md) |
| 数据流水线 | 数据契约、划分与导出 | [打开文档](docs/dataset-pipeline.md) |
| Verifier | 固定观察、模型输入和输出约束 | [打开文档](docs/verifier.md) |
