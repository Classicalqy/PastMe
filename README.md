# Past Me

**选一个过去的时刻，和那时的自己聊聊。**

Past Me 从 ChatGPT 导出记录中提取你写过的话，整理成一份记忆日历。选好日期和分钟，就可以问「最近在忙什么？」「如果再给你一个选项，你会怎么选？」也可以把后来的好消息告诉那时的自己。

个人对话采用 **Profile + RAG**。时点画像（Profile）归纳当时的目标、顾虑和习惯，检索增强生成（RAG）让模型依据相关原话来回答。展开回信，就能分别看到事实引用、画像摘要和表达样例。

[架构总览](#架构总览) · [工作流程](#工作流程) · [对话与核验](#对话与核验) · [本地部署](#本地部署) · [数据与隐私](#数据与隐私) · [开发与验证](#开发与验证)

## 架构总览

**同一时刻复用一份画像，每轮对话按需查找记忆。** 画像既帮助模型理解当时的处境，也参与检索。比如你问「下一步怎么选」，系统可以顺着画像里的目标，找回几周前在另一段对话中说过的话。

```mermaid
flowchart TD
    A["截至所选分钟的用户原话"] --> P["Profile · 时点画像"]
    A --> F["按话题查找记忆"]
    A --> S["按情境查找表达"]
    Q["本轮来信与最近对话"] --> F
    Q --> S
    P -->|补充相关原话| F
    P -->|目标与取舍| C["汇总来信、上文与本轮材料"]
    F -->|可引用的原话| C
    S -->|语气与反应方式| C
    C --> L["模型生成回信与引用编号"]
    L --> V["本机检查编号并展示对应原话"]
```

### 画像如何改变检索结果

把时间停在 **2025 年 6 月 10 日 12:00**，问一句 **「下一步先调望远镜还是换相机？」**

下面是用[虚构测试记录](tests/test_profile_rag.py)在本机预览的结果，使用字词检索和预设的画像要点。

| 记录时间 | 当时的原话 | 这一轮如何使用 |
| --- | --- | --- |
| 6 月 10 日 12:00 | 我在测试望远镜的稳定性 | 问题里有「望远镜」，直接检索命中。 |
| 4 月 30 日 12:00 | 我的目标是拍到月食最暗的几分钟 | 「下一步」让系统关注规划与选择，从画像里的观测目标找到这条原话。 |
| 6 月 10 日 12:01 | 月食拍摄已经成功了 | 晚于所选分钟，画像和本轮检索都看不到这条记录。 |

> **示意回信**　我想先把望远镜调稳。最想拍的就是月食最暗的那几分钟，万一到时候画面一直抖，换个相机也没用吧？

在这段拟写的回复里，「在测试稳定性」和「想拍月食」都有原话支持。「先调望远镜」是根据这两条线索作出的推想，历史记录并没有说当时已经这样选了。

## 工作流程

### 选定时刻，建立 Profile

1. **限定时间范围。** 本机沿每段对话的当前分支读取有时间戳的用户文字，去重并过滤部分敏感内容。按北京时间（UTC+8）计算，选择 `12:00` 就包含这一分钟内的发言，选择全天则截至 `23:59`。助手回复不作为个人记忆。
2. **挑选代表性原话。** 本机从近 30 天、此前 150 天和更早的记录中分段取样，兼顾学习、项目、规划、日常、表达与近期关注，并为同一件事的前后进展留出位置。最多选 **384 条**。这个上限只用于建画像，每轮检索仍可查找截至当时的其他可用记录。
3. **生成或复用画像。** 选择日期时先显示本机整理的主题和线索。可以直接使用，也可以在「那时的我」里挑选原话，让模型整理最多 **32 个要点、8 组连续经历、7 项有条件的取舍**。每项都能回看依据，取舍需要至少两段独立对话支持，还可以保留反例。

画像在提问前建立，独立于具体问题。使用 OpenAI 的 `gpt-6-luna` 时，默认勾选「开始聊天时自动生成完整画像」。其他模型默认使用本机画像，也可手动生成。选日期、预览和复用画像都在本机完成。首次生成和每次重新生成完整画像各需一次模型调用。

### 每轮提问，用 RAG 查找记忆

1. **理解这轮在聊什么。** 本机结合来信和最近对话识别回顾近况、权衡选择、听到新消息等情境。追问「能多说一些吗？」时，沿用最近的实质问题和此前引用过的原话，优先找还没讲过的细节。简单寒暄可以跳过事实检索。
2. **直接查找原话。** 按字词匹配、时间和内容的具体程度排序，也可加入[本机 BGE 语义检索](#可选的本机语义检索)。匹配程度相近时，较新的记录优先。「最近在忙什么？」这类没有具体主题的问题会聚焦近 14 天反复提到的事、进展和困难。遇到「这个」「它」之类的指代，还有空位时会尝试补入同一对话前 45 分钟内的用户发言。
3. **用画像补充证据。** 根据问题、情境和直接命中的对象挑选画像要点。保留直接检索的前 5 条结果，已生成模型画像时可从相关要点追溯最多 3 条原话，**合计最多 8 条**。没有适合补入的依据时，直接检索可以用满 8 个位置。
4. **单独查找表达样例。** 从近 180 天的真实短句里找相似的反应方式。比如听到意外消息时，你习惯先确认细节，还是先说自己的猜测？这一步会排除已选作事实依据的原话，找不到合适的样例就留空。

### 组织上下文，生成回信

本机把角色指令、所选时刻、本轮来信、情境和下列材料一起交给模型。**「问新问题」每轮只调用一次生成模型**，检索和排序均在本机完成。例如连续聊 3 轮，复用已有画像共调用 3 次，开始时新生成一份画像则共调用 4 次。

| 材料 | 每轮上限 | 用途 |
| --- | --- | --- |
| 画像摘要 | 12 项 | 理解目标、近况、取舍和习惯，帮助判断在新情境下可能怎么选。 |
| 检索原话 | 8 条，每条 120 字 | 支持对历史事实的陈述。只有这些原话带有可引用的编号。 |
| 表达样例 | 5 条，每条 80 字 | 参考反应方式、用词与节奏。回顾近况、寒暄和听到新消息时最多 3 条。 |
| 对话上文 | 最近 4 轮 | 理解追问和条件变化。你分享的后续进展只留在对话里，不会写入历史记忆。 |

模型返回第一人称回信 `body` 和引用编号 `refs`。服务端检查编号是否属于本轮，按编号取回对应原话。**编号有效不代表原话支持整段回答。** 核对时请留意「问过」「计划做」和「已经做了」的区别。

## 对话与核验

| 想做什么 | 在界面中选择 | 会发生什么 |
| --- | --- | --- |
| 聊近况、假设或选择 | 问新问题 → 自动回信 | 自动选取材料并生成回信。寒暄和推想可以没有引用。 |
| 先看哪些内容会发给模型 | 问新问题 → 逐条确认 | 分别勾选记忆与表达样例。表达样例默认不选，取消一条原话也会移除依赖它的画像摘要。 |
| 核实当时说过什么 | 查回忆 | 按时间预览候选，至少勾选一条才发送。服务端核对引用、摘录和日期，依据不足时可能只展示原话或提示无法支持回答。 |

回信下方的「本轮发送」区分了发给模型的候选和实际引用。「本轮参考的画像」与「参考表达」分别展示背景和语气来源。「问新问题」和「查回忆」各自保留对话上文。切换时刻、重新生成或清除画像会开启新对话。

## 本地部署

### 安装与构建

准备 Git、Python 3.10 及以上版本（推荐 3.11）、Node.js 22.13 及以上版本和 npm。基础 Python 服务只依赖标准库。以下命令适用于 macOS 和 Linux。

```bash
git clone https://github.com/Classicalqy/PastMe.git
cd PastMe
python3 -m venv .venv
source .venv/bin/activate
cd frontend
npm ci
npm run build
cd ..
```

Windows PowerShell 可用 `py -3.11 -m venv .venv` 和 `.\.venv\Scripts\Activate.ps1` 创建并激活环境。构建脚本会用 `python` 生成虚构演示数据。以下服务命令均在仓库根目录执行。

### 选择运行方式

| 运行方式 | 启动命令或文件 | 数据来源 | 模型接口 |
| --- | --- | --- | --- |
| **Profile + RAG 个人对话** | `python -m pastme.server --personal` | 自己的导出 | 需要 |
| 本机记忆日历 | `python -m pastme.server --calendar` | 自己的导出 | 无需 |
| 离线演示 | 双击 `frontend/dist/PastMe.html` | 虚构记忆 | 无需，使用预写回信 |
| 模型接口测试 | `python -m pastme.server` | 虚构记忆 | 需要 |

个人对话和日历默认使用 [本机 4177](http://127.0.0.1:4177/)，模型接口测试使用 [本机 4176](http://127.0.0.1:4176/)。用 `Ctrl+C` 停止服务，或用 `--port 4180` 指定其他端口。

想先试试时间边界，可以在离线演示中问「你用示波器做了什么？」再点「也问问其他时期的我」。四个时期共用 24 条虚构发言，只有 2026 年 6 月和 12 月的两份快照能查到这次实验。体验个人画像与逐轮检索请使用 `--personal`。

### 开启个人对话

1. **导入记录。** 获取 [ChatGPT 数据导出](https://help.openai.com/zh-hans-cn/articles/7260999-exporting-your-chatgpt-history-and-data)，在仓库根目录运行 `mkdir -p private/raw`，把一份原始 ZIP 放进 `private/raw/`，无需解压。也可以在启动命令后加 `--source "/path/to/export.zip"` 指定仓库外的文件或解压目录。
2. **配置接口。** 默认使用 OpenAI。在本机新建 `private/openai.env`，写入 `OPENAI_API_KEY=`，在等号后填入[自己的密钥](https://platform.openai.com/api-keys)。使用其他服务商时请按[下节](#切换模型和服务商)配置对应密钥。
3. **检查并启动。** 第一条命令只检查本机配置，不请求 API，也不验证余额和模型权限。

```bash
python -m pastme.server --check-config
python -m pastme.server --personal
```

打开 [Past Me](http://127.0.0.1:4177/)，在日历中选一天或点「随机翻一天」。先看「那时的我」里的材料和自动生成选项，再开始聊天。试着先问「最近在忙什么？」再追问「能举个例子吗？」展开两轮引用，看看第二轮找到了哪些新细节。

### 切换模型和服务商

每次启动选定一个服务商和模型，生成画像与回信共用这份配置。以下参数追加到 `python -m pastme.server --personal` 后。也可去掉 `--personal`，先用虚构数据测试接口。

| 服务商 | 密钥变量 | 项目默认模型 | 启动参数 |
| --- | --- | --- | --- |
| [OpenAI](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create/) | `OPENAI_API_KEY` | `gpt-6-luna` | `--provider openai` |
| [DeepSeek](https://api-docs.deepseek.com/) | `DEEPSEEK_API_KEY` | `deepseek-flash` | `--provider deepseek` |
| [通义千问](https://www.alibabacloud.com/help/en/model-studio/compatibility-of-openai-with-dashscope) | `DASHSCOPE_API_KEY` | `qwen-plus` | `--provider qwen` |
| 自定义兼容接口 | `PASTME_CUSTOM_API_KEY` | 需指定模型和地址 | `--provider custom` |

OpenAI 密钥放在 `private/openai.env`。其他密钥和可选设置放在 `private/providers.env`。首次配置可复制[空白模板](.env.example)，只编辑副本。

```bash
mkdir -p private
cp -n .env.example private/providers.env
```

<details>
<summary>指定模型、地区、自定义地址和 JSON 输出格式</summary>

- 用 `--model` 选择账号可用的模型 ID。也可在 `private/providers.env` 设置 `PASTME_PROVIDER` 和对应的 `OPENAI_MODEL`、`DEEPSEEK_MODEL`、`DASHSCOPE_MODEL` 或 `PASTME_CUSTOM_MODEL`。优先级依次为命令行参数、环境变量、本机文件、内置默认值。密钥只从环境变量或本机文件读取。
- 千问默认使用北京地区的百炼兼容地址。其他地区请设置与密钥匹配的 `DASHSCOPE_BASE_URL`。自定义接口需设置 `PASTME_CUSTOM_BASE_URL` 和 `PASTME_CUSTOM_MODEL`，或使用下面的命令。地址应包含版本路径，服务会补全 `/chat/completions`。远程地址要求 HTTPS，只有本机回环地址允许 HTTP 和免密访问。请勿把密钥放进地址。
- 选择支持 Chat Completions 且能输出 JSON 的文本模型。OpenAI 默认用 [JSON Schema](https://developers.openai.com/api/docs/guides/structured-outputs)，[DeepSeek](https://api-docs.deepseek.com/guides/json_mode/)、[千问](https://www.alibabacloud.com/help/en/model-studio/qwen-structured-output) 和自定义接口默认用 `json_object`。可用 `--response-format` 选择 `json_schema`、`json_object` 或 `prompt`。最后一种适合不接受 `response_format` 参数的接口，模型仍须返回能通过本机校验的 JSON。
- 更换服务商、模型、地址或输出格式后请重启服务并刷新页面。只更新文件中的密钥时刷新即可。

```bash
python -m pastme.server --personal --provider custom \
  --base-url https://gateway.example.com/v1 --model your-model-id
```

</details>

### 可选的本机语义检索

默认检索使用字词和话题。安装中文 BGE 模型后，即使问题与原话没有相同的关键词，也可以按语义相似度找回记录。先停止原服务，再运行以下命令。

```bash
python -m pip install --target .venv/semantic --only-binary=:all: onnxruntime==1.23.2 tokenizers==0.22.1
python scripts/setup_semantic.py
python -m pastme.server --personal
```

脚本会下载并校验[模型文件](https://huggingface.co/Xenova/bge-small-zh-v1.5)。首次启动时在本机建立索引，终端显示「BGE 语义与字词」表示已启用。缺少模型或依赖时自动使用字词与话题检索。

## 数据与隐私

- **本机处理。** 导入、日历、画像选材、检索和发送预览都在本机完成。服务只监听 `127.0.0.1`。只想浏览个人记录时使用 `--calendar`，请勿将个人日历转发到公网。
- **模型请求。** 生成画像会将时刻和选中的最多 384 条原话发给所选接口。聊天时「问新问题」发送[本轮上下文](#组织上下文生成回信)，「查回忆」发送时刻、来信、上文、勾选的原话、风格统计及相关画像和经历线索。远程调用可能计费。自动过滤可能遗漏隐私，建议先检查画像选材，再用「逐条确认」核对每轮发送的内容。
- **保存期限。** 个人画像和对话上文保存在服务进程内，重启后清空。每轮问答在 30 分钟后退出上下文。可选的语义索引保存在 `private/semantic-index.npz`。四期模拟对话的历史和收藏保存在浏览器中。
- **提交前检查。** 导出包、密钥、索引和实验报告请放在 `private/` 或仓库外。提交代码前检查[忽略规则](.gitignore)和 `git diff --cached`。

## 开发与验证

从 [PersonalAgent](pastme/personal.py) 的 `_profile_chat` 可以跟踪一次完整提问。前端由[时点画像](frontend/src/DatedPortrait.tsx)和[对话窗口](frontend/src/TimeChat.tsx)负责选材、预览和引用展示。

| 要了解的机制 | 代码入口 |
| --- | --- |
| 时间边界、原话取样与画像缓存 | [daybook.py](pastme/daybook.py) · [portrait.py](pastme/portrait.py) |
| 直接检索、画像补充与本机向量索引 | [rag.py](pastme/rag.py) · [profile_rag.py](pastme/profile_rag.py) · [semantic.py](pastme/semantic.py) |
| 情境识别与表达样例 | [style_rag.py](pastme/style_rag.py) · [voice.py](pastme/voice.py) |
| 「查回忆」的检索与核验 | [recall.py](pastme/recall.py) · [grounding.py](pastme/grounding.py) |

```bash
python -m unittest discover -s tests
cd frontend
npm test
```

在 `frontend/` 下运行 `npm run dev` 可打开虚构数据的开发页。修改个人日历或对话界面后，请重新运行 `npm run build` 并重启 Python 服务。

[实现与实验指南](docs/experiments.md) · [历史盲评与计分](docs/ablation.md) · [模拟对话实测](docs/gpt6-trial.md) · [回忆对照表](docs/recall-template.md) · [插图说明](docs/artwork.md)
