# Past Me · 实现与实验指南

初次使用请看 [README 的本地部署步骤](../README.md#本地部署)。以下命令都在仓库根目录执行。没有个人导出包时，可以用虚构数据完成第一节和第二节中的统计演示。

## 1. 用虚构数据验证时间边界

构建前端时，[showcase.py](../pastme/showcase.py) 把 24 条虚构发言作为一段跨年对话送入 ChatGPT 适配器，以四个月末为界生成快照。四份快照分别能检索到 6、12、18、24 条发言。

1. 打开 `frontend/dist/PastMe.html`，选 2024 年 12 月，问「你用示波器做了什么？」。
2. 点「也问问其他时期的我」。2024 和 2025 年底都没有这段记录，2026 年的两份快照可以引用 6 月 25 日的发言。
3. 选 2025 年 12 月，问「你为什么撤掉那张图？」，再问「后来为这件事花了多久？你后悔吗？」。比较原话能证明的行为和模型推测的感受。

离线版用关键词匹配预写回信。若要比较真实模型的输出，先配置 API 密钥，在一个终端运行 `python -m pastme.server`，再在另一个终端选择下面一条命令。两条命令都会产生 API 用量。

```bash
# 四期同题比较和连续追问，最多提交 10 个问题
python -m pastme.trial

# 仅复测 2025 年底的两轮问答
python -m pastme.trial --follow-up-only
```

若服务换了端口，给复测命令传入相同的 `--port`。模拟对话每轮只附最多 3 条模拟原话和同月最近 3 轮问答，跨期比较只转发当前问题。后端用模型返回的编号定位原话，校验失败时每份回信最多重试一次。见[实验记录和原始输出](gpt6-trial.md)。

## 2. 检查导出的时间覆盖

```bash
# 使用内存中的模拟 ZIP，输出 private/reports/demo.html
python scripts/phase0.py --demo --html

# 使用 private/raw/ 中唯一的 ZIP，输出 private/reports/coverage.html
python scripts/phase0.py --html

# 也可以指定文件并在统计前截断日期
python scripts/phase0.py "/path/to/export.zip" --through 2024-12 --html
```

[统计工具](../scripts/phase0.py)通过标准输出返回 JSON 汇总，包含月份、对话数、用户消息数和缺失时间的数量。模拟 ZIP 专门用于测试跨月对话、空白月份、纯附件和缺失时间，与四期模拟对话使用不同的样本。

统计时要区分两种口径。

- **全分支统计**读取所有未隐藏的用户节点。编辑前后的版本可能同时计数。按消息时间归入北京时间的月份，一个跨月对话在各月分别计入一次。缺少有效时间的消息只进入未截断的全量统计。
- **日历和时点画像**沿当前分支回溯，按消息 ID 去重，保留有时间的用户文字。日历按对话、时段和 45 分钟间隔分组。计数含部分无法展示的消息，查看原话时显示的节选最多 120 字。

完整 HTML 的月份切换只改变显示。要生成不包含后续月份的报告，请在生成前指定 `--through`。导出文件无法证明某条消息在截止日之后是否被编辑过。

## 3. 验证个人记忆检索

先把 [回忆对照表](recall-template.md) 复制到 `private/evaluation/`，独立写下印象和把握程度。再选一个上午、晚上都有记录的日期，分别截至中午和全天，询问「今天你在忙什么？」。核对引用日期、原话内容和两次回答的差异。

以下命令默认只做本机检查。可用 `--source` 指定导出路径。只有已经有与导出匹配的私人分类文件时才需要 `--reviewed`。

```bash
python scripts/check_calendar.py
python scripts/check_personal.py --mode voice
python scripts/check_personal.py --mode memory
python scripts/check_voice.py 2024-12-31 2025-12-31
```

- `check_calendar.py` 核对每日及各组起始分钟的发言数、累计数和原话时刻。统计覆盖率无法衡量画像的准确性。
- `check_personal.py` 核对零点、中午和全天的候选边界。加 `--semantic` 可要求本地 BGE 模型可用。
- `check_voice.py` 接受 1 至 4 个日期，请换成有足够记录的日期。它检查新问题与历史发言的整句重复，并用本机画像预览，发送时不选记忆原话和表达样例。只有显式加 `--live` 才向模型提交请求，最多 6 次计费调用，报告写入 `private/reports/voice-trial/`。

### 如何理解回信依据

个人对话使用 Profile + RAG。展开回信下的「本轮发送」「本轮参考的画像」和「参考表达」，可以分别核对事实候选、背景摘要与语气样例。只有本轮记忆可以被引用。逐条确认时，取消一条记忆或表达样例也会移除依赖它的画像摘要。旧实验的[离线盲评与计分](ablation.md)仍可用于已保存的答卷。

| 模块 | 检查要点 |
| --- | --- |
| [时点画像](../pastme/portrait.py) | 近 30 天、此前 150 天和更早时期分别预留 126、126、84 个名额，各时间段可以互相补足。常规取样每段对话最多两条。为补足连续经历，另留最多 24 个位置，同一段对话可选到第三条。取舍至少要有两段独立对话支持，反例单列。 |
| [连续经历](../pastme/episodes.py) | 在截止时间内按对话、时间和辨识度较高的词关联原话。每组经历显示 2 至 6 条按时间排序的记录。本机关联和模型归纳都可能出错，相关性不能证明因果。 |
| [事实检索](../pastme/rag.py) | 综合时间、字词和语义筛选至多 8 条记忆。没有具体主题的近况问题优先查近 14 天。追问可沿用之前引用的原话，来信中的新消息不会写入记忆。 |
| [画像与检索](../pastme/profile_rag.py) | 每轮最多 12 项画像摘要。保留直接检索的前 5 条，在总共 8 条记忆的范围内补入最多 3 条与画像要点相关的原话。 |
| [表达检索](../pastme/style_rag.py) | 从近 180 天内选取最多 5 条相似情境下的真实短句。样例与事实候选分开，不能作为事实引用。 |
| [事实核对](../pastme/grounding.py) | 「查回忆」为每段陈述绑定原话和摘录，检查部分具体事实及否定、计划等措辞。「问新问题」核对引用编号范围，含义仍需自行确认。 |
| [本机检索](../pastme/recall.py) | 时间间隔为 `d` 天时，基础时间权重为 `0.30 + 0.70 × 2^(-d/45)`。检索还会综合字词、话题、个人意愿和可选的[语义相似度](../pastme/semantic.py)。不同检索模式另有时间限制或加权。 |
| [表达习惯](../pastme/voice.py) | 近 90 天至少有 8 条合格短句才生成表达统计。「查回忆」另用[脱敏句式](../pastme/phrasing.py)描述近 30 天的表达节奏。 |
| [取舍和近况](../pastme/perspective.py) | 在近 180 天内识别有条件的选择、反例和反复出现的习惯。近 7 天的计划与疑问只作线索，提问无法证明事情仍未解决。 |
| [多轮对话](../pastme/personal.py) | 只允许引用本轮可用的原话。新消息只属于对话。切换日期或清除画像会开启新对话。服务进程最多缓存 32 个时刻的画像和 64 份问答上下文。 |

## 4. 生成分期报告

```bash
python scripts/phase1.py
python scripts/phase1.py --life
python scripts/phase1.py "/path/to/export.zip" --only 2024-12
```

前两条命令分别生成表达统计和兴趣观察。打开 `private/reports/phase1/metrics/index.html` 或 `private/reports/phase1-life/metrics/index.html`。使用 `--only` 时只生成指定月份的独立文件。也可以运行 `node tests/check_persona.mjs private/reports/phase1/metrics` 检查页面切换逻辑。

<details>
<summary>使用已有私人标注和解读稿复建阅读版</summary>

此步骤要求相同导出的 `private/portrait/classifications.json`、`private/topic_api/classifications.json`、`private/timeline/records.json` 和对应的解读稿。它们不随仓库发布。一般部署无需此步骤。

```bash
python scripts/phase1.py --reviewed --notes private/phase1/readings.json
node tests/check_persona.mjs private/reports/phase1
python scripts/phase1.py --life --reviewed --notes private/phase1/life.json
node tests/check_persona.mjs private/reports/phase1-life --life
```

脚本检查日期、行号、标注、历史指纹和引文匹配，不调用 API。更换导出后要重新审阅。阅读版放在各自报告目录的 `index.html` 和 `portraits.md` 中，含私人原话、意译和风格拟写，不能直接公开。

</details>

## 5. 开发与提交

- [导入接口](../pastme/ingest.py)提供 `ArchiveAdapter`、`Conversation` 和 `Message`。添加来源时可实现 `matches(path)` 和 `read(stream)`，再把适配器传给 [analyze](../pastme/coverage.py)。时间戳需要带时区。目前命令行接入的是 [ChatGPT 适配器](../pastme/chatgpt.py)。
- [本机服务](../pastme/server.py)提供前端静态资源和本机 API。[记忆日历](../frontend/src/Daybook.tsx)、[时点画像](../frontend/src/DatedPortrait.tsx)和[对话窗口](../frontend/src/TimeChat.tsx)使用 React 和 TypeScript 实现。
- 作者确定跨时间对话的目标、四个初始时间点、先用虚构数据验证的路线，并选择将日历、记忆溯源和个人对话结合。AI 协助实现导入、检索、提示词、界面、插图和自动化测试。个人数据的解读和回信的可信程度仍需本人核对。

课程开发对话原文请单独保留，提交前移除工具日志并标明隐私删节。原始导出、私人报告、画像、密钥和索引不得随代码公开。[忽略规则](../.gitignore)只对未跟踪文件生效。提交前检查 `git diff --cached`，发布源码包时可从已核对的提交中导出。

```bash
git archive --format=zip --output=PastMe-source.zip HEAD
```
