# Past Me

**选一个过去的时刻，和那时的自己聊聊。** Past Me 把你在 ChatGPT 中写过的话整理成记忆日历。你可以回看某一天，也可以问「那时候我在忙什么？」「当时为什么犹豫？」然后展开回信下的引用，看看哪些原话支持了这段回答。

[项目功能](#项目功能) · [工作流程](#工作流程) · [本地部署](#本地部署) · [数据与隐私](#数据与隐私) · [开发与验证](#开发与验证)

> **想先试试？** 完成[安装与构建](#安装与构建)后，双击 `frontend/dist/PastMe.html`。离线演示内置 24 条虚构发言，无需聊天记录或 API 密钥。

## 项目功能

| 功能 | 你可以做什么 |
| --- | --- |
| 记忆日历 | 按日期、分钟或随机一天回顾发言，查看当天聊过的话题和近 30 天的表达习惯。 |
| Profile + RAG | 用当时的目标、经历和取舍理解问题，从历史原话中查找事实依据，参考相似情境下的表达来回信。 |
| 问新问题 | 可以追问细节、问当时的自己会怎么选，也可以告诉过去的自己后来发生了什么。 |
| 逐条确认 | 发送前在本机预览并分别勾选记忆与表达样例。也可以不附原话，只让模型接话。 |
| 查回忆 | 先在本机查找，按时间查看并勾选原话。回答必须有引用，适合核实某件事。 |
| 跨时期比较 | 在四期模拟对话中，把同一个问题交给不同月份的自己，比较当时能够引用的记录。 |

可以在离线演示中问一句 **「你用示波器做了什么？」** 选 2024 年 12 月时还查不到这段记忆。切到 2026 年 6 月，就能看到两次脉冲的轨迹没有重合，以及当时想区分温漂和随机噪声的原话。

## 工作流程

### Profile + RAG

**先建立时点画像，再用记忆回答每一封来信。** 选好时间后，本机先整理当时的记忆。可以在开始聊天时调用模型一次生成画像，也可以沿用本机归类。画像建立后，每轮提问只调用一次模型。本机预览不调用模型。

```mermaid
flowchart LR
    A["选定日期和分钟"] --> B["本机限定可用记忆"]
    B --> P["建立或复用时点画像"]
    P --> G["目标、近况、取舍与习惯"]
    G --> C
    G --> E
    Q["来信与追问话题"] --> C["字词与可选语义检索"]
    B --> C
    C --> D["最多 8 条事实候选"]
    Q --> S["判断对话情境和反应方式"]
    B --> S
    S --> R["最多 5 条真实表达样例"]
    D --> E["模型生成一次回信"]
    R --> E
    H["角色提示与最近 4 轮对话"] --> E
    E --> F["展示引用、画像摘要和参考表达"]
```

1. **按时间建立画像。** 按北京时间（UTC+8）读取选定分钟结束前的用户文字，过滤部分敏感内容。全天截至 23:59。本机从近 30 天、此前 150 天及更早的记录中选取最多 384 条原话。可先确认选材，再让模型整理最多 32 个要点、8 组经历和 7 项有条件的取舍。画像独立于问题，在同一时刻复用。每轮选取最多 12 项摘要，兼顾长期目标、近期疑问、取舍和表达习惯。寒暄时只参考说话习惯。
2. **查找记忆。** 用原问题检索，综合字词匹配、可选的本地 BGE 语义相似度和时间权重。相近的候选优先取近期记录。对于「最近在忙什么」这类没有具体主题的问题，聚焦近 14 天内反复提到的事情、进展和困难。若原话中有指代且仍有名额，可补入同段对话前 45 分钟内的上文。每轮合计最多 8 条。寒暄可以跳过这一路，听到新消息时可以回想当时正在做的事。
3. **用画像补充背景。** 保留直接检索排在最前面的 5 条结果，在 8 条的总预算里，最多用 3 个位置补入相关画像要点的原始依据。例如问下一步想做什么实验时，可以找到另一段对话里提过的最终目标。未生成模型画像时只使用本机标签和习惯，保留直接检索的结果。
4. **查找表达和反应方式。** 本机判断来信的情境，从截至当时的近 180 天里选最多 5 条真实短句。例如听到意外的实验结果时，可以参考你在其他话题里如何质疑前提、提出猜想或尝试简化。筛选时考虑上下文、时间和反应方式的多样性，剔除本轮已有的记忆。没有合适的样例就留空。
5. **生成回信。** 模型结合当时的目标和处境，用第一人称回应。新情境下可以表达推想，历史事实只能引用本轮记忆。服务端检查编号范围，在回信下方分开展示记忆、画像摘要和表达样例。画像和引用都可能出错，仍需核对原话。
6. **继续聊。** 最近 4 轮问答用于理解上下文。「能多说一些吗」会沿用最近的实质问题，优先补充新的线索。来信中的未来消息不会写入历史。更换日期或分钟会开启新对话。

在「问新问题」里切换到 **逐条确认**，可以先看候选原话和将发送的画像摘要。此时表达样例默认不勾选。取消原话会同时移除依赖它的画像要点。要核实某件事，可用独立的 **查回忆**，它保留严格的引用和核验流程。

「查回忆」按时间展示候选原话，至少勾选一条才能发送。服务端核对回答引用的编号、原文片段和日期，必要时只展示原话。两种提问方式的对话上文分别保存。更换或清除画像会重置当前时刻的对话。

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

Windows PowerShell 下可用 `py -3.11 -m venv .venv` 和 `.\.venv\Scripts\Activate.ps1` 代替上面的环境创建与激活命令。构建脚本会用 `python` 生成虚构演示数据。以下服务命令均在仓库根目录执行。

### 选择运行方式

| 想体验什么 | 启动方式 | 打开位置 | 需要准备 |
| --- | --- | --- | --- |
| 离线演示 | 直接打开文件 | `frontend/dist/PastMe.html` | 无，使用预写回复 |
| 本机记忆日历 | `python -m pastme.server --calendar` | [本机 4177](http://127.0.0.1:4177/) | ChatGPT 导出 |
| 和过去的自己聊天 | `python -m pastme.server --personal` | [本机 4177](http://127.0.0.1:4177/) | ChatGPT 导出、模型接口 |
| 用虚构记忆测试模型 | `python -m pastme.server` | [本机 4176](http://127.0.0.1:4176/) | 模型接口 |

### 导入自己的记录

从 ChatGPT「设置 → 数据控制 → 导出数据」获取 ZIP，详见[导出说明](https://help.openai.com/zh-hans-cn/articles/7260999-exporting-your-chatgpt-history-and-data)。在仓库根目录创建数据目录。

```bash
mkdir -p private/raw
```

把一份原始 ZIP 放进 `private/raw/`，无需解压。然后启动日历。

```bash
python -m pastme.server --calendar
```

打开 [记忆日历](http://127.0.0.1:4177/)，选一个有记录的日期，点「查看 … 条原话」核对导入结果。如果有多个导出包，或希望把数据留在仓库外，给 `--calendar` 或 `--personal` 命令追加 `--source "/path/to/export.zip"`，路径也可以指向解压目录。

### 开启个人对话

默认使用 OpenAI 的 `gpt-6-luna`。在 [OpenAI API Keys](https://platform.openai.com/api-keys) 创建密钥，用本机编辑器新建 `private/openai.env`，写入一行 `OPENAI_API_KEY=` 并在等号后填入密钥。已有配置可以直接沿用。使用 DeepSeek、通义千问或自定义地址时，直接按下节配置即可。

如果正在运行日历服务，用 `Ctrl+C` 停止它，腾出 4177 端口。然后启动个人对话。

```bash
python -m pastme.server --personal
```

打开 [Past Me](http://127.0.0.1:4177/)，选好时间，确认服务商、模型和将使用的原话，再开始聊天。试着问「最近我在忙什么？」，再点开引用核对。端口被占用时可加 `--port 4180`。

使用 OpenAI 的 `gpt-6-luna` 时，默认勾选「开始聊天时自动生成完整画像」。其他模型默认使用本机画像。所有模型都支持手动挑选原话、生成或清除画像。

### 切换模型和服务商

每次启动选定一个服务商和模型，画像生成和回信都使用同一配置，记忆检索在本机完成。去掉命令中的 `--personal` 可以先用虚构记忆测试，不读取个人导出。

| 服务商 | 本机密钥名 | 启动示例 |
| --- | --- | --- |
| [OpenAI](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create/) | `OPENAI_API_KEY` | `python -m pastme.server --personal --model gpt-5.4-mini` |
| [DeepSeek](https://api-docs.deepseek.com/) | `DEEPSEEK_API_KEY` | `python -m pastme.server --personal --provider deepseek` |
| [通义千问 · 阿里云百炼](https://www.alibabacloud.com/help/en/model-studio/compatibility-of-openai-with-dashscope) | `DASHSCOPE_API_KEY` | `python -m pastme.server --personal --provider qwen` |
| 自定义 Chat Completions 接口 | `PASTME_CUSTOM_API_KEY` | `python -m pastme.server --personal --provider custom` |

OpenAI 密钥继续放在 `private/openai.env`。其他密钥和可选设置放在 `private/providers.env`。首次配置可以从仓库根目录复制空白模板。只编辑复制后的文件。

```bash
mkdir -p private
cp -n .env.example private/providers.env
```

- **选择模型。** 启动时用 `--model` 填写账号可用的模型 ID。可以在 `private/providers.env` 设置 `PASTME_PROVIDER=deepseek` 等默认值，并分别配置 `OPENAI_MODEL`、`DEEPSEEK_MODEL`、`DASHSCOPE_MODEL` 或 `PASTME_CUSTOM_MODEL`。优先级依次是命令行、同名环境变量、本机配置文件、内置默认值。密钥只从环境变量或本机文件读取。
- **切换服务。** 改完服务商、模型、地址或输出格式后重启服务并刷新页面。只更新文件中的密钥时刷新即可。服务不会改用其他供应商的密钥。可先运行 `python -m pastme.server --provider deepseek --check-config`，只检查本机配置，不调用 API，也不验证余额和权限。
- **地区与地址。** DeepSeek 默认用 `deepseek-flash`。千问默认用北京地区的 `qwen-plus`，其他地区请将 `DASHSCOPE_BASE_URL` 设置为与密钥匹配的百炼兼容地址，支持工作空间域名。自定义接口必填 `PASTME_CUSTOM_BASE_URL` 和 `PASTME_CUSTOM_MODEL`，也可通过下面的启动参数指定。地址需包含所需的版本路径，服务会自动补全 `/chat/completions`。远程地址要求 HTTPS，禁止在地址中放密钥。仅本机回环地址可使用 HTTP 和免密模式。

```bash
python -m pastme.server --personal --provider custom \
  --base-url https://gateway.example.com/v1 --model your-model-id
```

选用支持 Chat Completions 且能输出 JSON 的文本模型。OpenAI 默认用 [JSON Schema](https://developers.openai.com/api/docs/guides/structured-outputs)，[DeepSeek](https://api-docs.deepseek.com/guides/json_mode/) 和 [千问](https://www.alibabacloud.com/help/en/model-studio/qwen-structured-output) 以及自定义网关默认用 `json_object`。可选 `--response-format json_schema`、`json_object` 或 `prompt`。最后一种适合不接受 `response_format` 参数的接口，仍要求模型返回正确的 JSON 并通过本机校验。请先用虚构记忆验证兼容性。

### 可选的本机语义检索

默认检索使用字词和话题。如果希望「最近在学什么」也能找到没有出现「学习」二字的实验报告或思考题，可安装中文 BGE 模型。先用 `Ctrl+C` 停止原服务，再运行以下命令。

```bash
python -m pip install --target .venv/semantic --only-binary=:all: onnxruntime==1.23.2 tokenizers==0.22.1
python scripts/setup_semantic.py
python -m pastme.server --personal
```

脚本会下载并校验[模型文件](https://huggingface.co/Xenova/bge-small-zh-v1.5)。首次启动时在本机建立索引，终端显示「BGE 语义与字词」表示已启用。缺少模型或依赖时自动使用字词与话题检索。

## 数据与隐私

- **仅在本机浏览**可用 `--calendar`，它不调用云端模型。服务仅监听 `127.0.0.1`。请勿把个人日历转发到公网。
- **模型请求可能计费。** 每轮向所选服务商或网关发送一次请求，含时刻、来信和至多 4 轮上文。「问新问题」按需附上最多 12 项画像摘要、8 条记忆（每条最多 120 字）、情境标签和 5 条真实表达样例（每条最多 80 字）。「查回忆」会附上勾选的原话、风格统计及与所选原话有关的画像和经历线索。过滤可能遗漏隐私，请只配置可信地址，发送前可以逐条确认。
- **生成画像单独计费。** 选择用模型建画像会发送时刻和所选原话，最多 384 条，调用一次。本机归类、预览和复用已有画像不额外调用模型。
- **数据保存位置。** 个人画像与对话上文保存在服务进程内，重启后清空。每轮问答在 30 分钟后退出上下文。可选的语义索引保存在 `private/semantic-index.npz`。四期模拟对话的历史和收藏保存在浏览器中。
- **不要提交私人文件。** 导出包、密钥、索引和报告请留在 `private/` 目录或仓库外。提交代码前请检查[忽略规则](.gitignore)和 `git diff --cached`。

## 开发与验证

```bash
python -m unittest discover -s tests
cd frontend
npm test
```

`npm run dev` 启动虚构数据的前端开发页。要验证个人日历的界面改动，请重新运行 `npm run build` 并重启 Python 服务。

[实现与实验指南](docs/experiments.md) · [历史盲评与计分](docs/ablation.md) · [模拟对话实测](docs/gpt6-trial.md) · [回忆对照表](docs/recall-template.md) · [插图说明](docs/artwork.md)
