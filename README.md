# Past Me

**选一个过去的时刻，和那时的自己聊聊。** Past Me 把你在 ChatGPT 中写过的话整理成记忆日历。你可以回看某一天，也可以问「那时候我在忙什么？」「当时为什么犹豫？」然后展开回信下的引用，看看哪些原话支持了这段回答。

[项目功能](#项目功能) · [工作流程](#工作流程) · [本地部署](#本地部署) · [数据与隐私](#数据与隐私) · [开发与验证](#开发与验证)

> **想先试试？** 完成[安装与构建](#安装与构建)后，双击 `frontend/dist/PastMe.html`。离线演示内置 24 条虚构发言，无需聊天记录或 API 密钥。

## 项目功能

| 功能 | 你可以做什么 |
| --- | --- |
| 记忆日历 | 按日期、分钟或随机一天回顾发言，查看当天聊过的话题和近 30 天的表达习惯。 |
| 时点画像 | 在提问前整理当时的学习、研究、计划、兴趣、思考方式和近期关注。每个模型生成的要点都能回到原话。 |
| 连续经历 | 在「查看完整画像」里按时间展开同一件事的几条原话，看看起点、尝试、困难和进展。 |
| 我会怎么选 | 比较多段对话中反复出现的取舍，查看它适用的条件和曾经做过的不同选择。 |
| 问新问题 | 让模型结合当时的处境和语气回答。可以追问细节，也可以告诉过去的自己后来发生了什么。 |
| 查回忆 | 先在本机查找，按时间查看并勾选原话。回答必须有引用，适合核实某件事。 |
| 跨时期比较 | 在四期模拟对话中，把同一个问题交给不同月份的自己，比较当时能够引用的记录。 |

可以在离线演示中问一句 **「你用示波器做了什么？」** 选 2024 年 12 月时还查不到这段记忆。切到 2026 年 6 月，就能看到两次脉冲的轨迹没有重合，以及当时想区分温漂和随机噪声的原话。

## 工作流程

在个人对话的「自动回信」模式中，**画像帮模型决定去哪里找，原话决定哪些细节能写进回答。** 同一时刻的画像可以重复使用，每次提问都会单独判断需要哪些记忆。

```mermaid
flowchart TD
    A["本机读取 ChatGPT 导出"] --> B["选定日期和时间，截取此前的用户发言"]
    B --> B1["在本机串起相关的经历"]
    B1 --> C["整理或复用这个时刻的画像和取舍"]
    C --> D{"收到来信，需要回忆吗？"}
    D -->|需要| E["模型根据问题、画像和上文决定查什么、查多少条"]
    E --> F["本机按相关性和时间筛选原话"]
    F --> G["模型核对证据，决定是否补查以及再查多少条"]
    G -->|有依据| H["逐段核对事实和引用，生成回信"]
    G -->|依据不足| I["提示缺少可核实的记录"]
    D -->|只需接话| J["根据上文和表达习惯回应"]
```

1. **划定时间范围。** 按北京时间（UTC+8）读取当前对话分支中有时间戳的用户文字，去重并过滤部分敏感内容。选到 15:30 就包含这一分钟，全天截至 23:59。之后的记录不参与这次回答。
2. **建立画像。** 本机按时间、对话和具体用词寻找相关经历，从近 30 天、此前 150 天和更早的记录中选出最多 384 条原话。可以先勾选要发送的原话，也可以只用本机归类。用模型生成时，一次请求整理最多 32 个要点、8 组经历和 7 项有条件的取舍。缺少佐证的部分会留空。
3. **按问题决定检索量。** 核实一个细节时，模型可以只查几条原话。回顾一学期的课程、比较不同阶段的研究方向时，可以多查。首查最多 48 条，包含画像依据、上轮线索和相邻上下文。读过原话后，模型判断还缺什么，证据够了就停，必要时补查一次，最多新增 16 条。每题合计最多 64 条候选原话。本机可在画像样本以外检索，优先保留切题、较新的记录。实际找到的条数可能少于模型设定的上限。
4. **核对回信。** 有记忆依据的回信按事实、推测、回应和追问分段。服务端核对引用编号、原文片段和日期，检查课表、数字、计划与完成状态等容易出错的细节。未通过检查的段落会被略去，必要时只展示原话。展开「引用原话」可以逐段核对。
5. **接着聊。** 最多带入最近 4 轮问答。「能多说一些吗」沿用最近的实质问题。过去的你也可能追问一个当时的疑惑。系统会在当前会话里跟踪问过和答过的问题，避免反复追问。你带来的新消息只用于接话，不会写回过去的画像。

在自动回信下展开「查看检索范围」可以看到模型每次计划查多少条和用了哪些搜索词。「发给模型的原话」显示实际发送的候选，「引用原话」显示支持回信的那部分。回信由模型拟写，即使附有引用，也可能误解原话。需要核对细节时，也可以直接使用「查回忆」。

「问新问题」还可以切换到 **逐条确认**，在首轮检索和补查后分别勾选要发送的原话。选择 **本机快查** 则由本机直接找候选，确认后才调用一次模型。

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

打开 [Past Me](http://127.0.0.1:4177/)，选好时间，确认页面显示的服务商和模型。可以在「那时的我」中挑选原话，或沿用本机画像。仅 OpenAI 的 `gpt-6-luna` 默认勾选「开始聊天时自动生成完整画像」。其他模型也能手动生成或勾选该选项。试着问「最近我在忙什么？」，再点开引用核对。端口被占用时可加 `--port 4180`。

### 切换模型和服务商

每次启动选定一个服务商和模型，画像、检索规划、证据复核和回信都使用同一配置。去掉命令中的 `--personal` 可以先用虚构记忆测试，不读取个人导出。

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
- **模型请求可能计费。** 建画像时会向当前选定的服务商或自定义网关发送所选时刻和选中的原话，每条最多 120 字。问答时按需发送问题、时刻、画像摘要、表达特征、上文及候选原话。自动回忆通常调用 3 次，补查时共 4 次。只接话通常调用 1 至 2 次。过滤可能遗漏隐私，请只配置可信地址，发送前可以逐条确认。
- **数据保存位置。** 个人画像与对话上文保存在服务进程内，重启后清空。每轮问答在 30 分钟后退出上下文。可选的语义索引保存在 `private/semantic-index.npz`。四期模拟对话的历史和收藏保存在浏览器中。
- **不要提交私人文件。** 导出包、密钥、索引和报告请留在 `private/` 目录或仓库外。提交代码前请检查[忽略规则](.gitignore)和 `git diff --cached`。

## 开发与验证

```bash
python -m unittest discover -s tests
cd frontend
npm test
```

`npm run dev` 启动虚构数据的前端开发页。要验证个人日历的界面改动，请重新运行 `npm run build` 并重启 Python 服务。

[实现与实验指南](docs/experiments.md) · [模拟对话实测](docs/gpt6-trial.md) · [回忆对照表](docs/recall-template.md) · [插图说明](docs/artwork.md)
