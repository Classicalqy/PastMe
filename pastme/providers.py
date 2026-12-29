"""Resolve the server's API destination before loading any personal records."""

from dataclasses import dataclass
from pathlib import Path
import re
from urllib.parse import SplitResult, urlsplit

from . import cloud

SETTINGS = Path(__file__).resolve().parents[1] / "private/providers.env"
FORMATS = ("json_schema", "json_object", "prompt")
OPENAI_MODELS = ("gpt-6-luna", "gpt-6-sol")


@dataclass(frozen=True)
class Preset:
    label: str
    prefix: str
    base: str
    model: str
    output: str = "json_object"


PRESETS = {
    "openai": Preset("OpenAI", "OPENAI", "https://api.openai.com/v1", OPENAI_MODELS[0], "json_schema"),
    "deepseek": Preset("DeepSeek", "DEEPSEEK", "https://api.deepseek.com", "deepseek-flash"),
    "qwen": Preset("通义千问", "DASHSCOPE", "https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-plus"),
    "custom": Preset("自定义", "PASTME_CUSTOM", "", ""),
}


@dataclass(frozen=True)
class Config:
    provider: str
    model: str
    endpoint: SplitResult
    output: str

    @property
    def key_name(self):
        return PRESETS[self.provider].prefix + "_API_KEY"

    @property
    def label(self):
        if self.provider == "custom":
            return self.endpoint.netloc
        return PRESETS[self.provider].label

    @property
    def local(self):
        return self.endpoint.hostname in cloud.LOOPBACK_HOSTS


def _endpoint(provider, base):
    # Keep credentials out of URLs, error messages, rendered HTML and redirect targets.
    if (not base or not base.isascii() or not base.isprintable() or
            re.search(r"[\s\\?#@]", base)):
        raise ValueError("请填写有效的 API Base URL，不能包含密钥、查询参数或片段。")
    try:
        url = urlsplit(base)
        host, port = url.hostname, url.port
    except ValueError:
        raise ValueError("API Base URL 的主机或端口无效。") from None
    if (not host or port == 0 or
            not re.fullmatch(r"(?:[a-z0-9.-]+|\[::1\])(?::[0-9]+)?", url.netloc, re.I) or
            not re.fullmatch(r"[/a-zA-Z0-9._~:-]*", url.path) or ".." in url.path.split("/")):
        raise ValueError("API Base URL 的主机、端口或路径无效。")
    if url.scheme != "https" and not (url.scheme == "http" and host in cloud.LOOPBACK_HOSTS):
        raise ValueError("远程 API 必须使用 HTTPS。HTTP 仅限本机回环地址。")
    if provider == "qwen":
        official = re.fullmatch(r"(?:dashscope(?:-intl|-us)?|cn-hongkong\.dashscope|"
                                r"[a-z0-9-]+\.[a-z0-9-]+\.maas)\.aliyuncs\.com", host)
        if not official or port not in (None,443):
            raise ValueError("通义千问仅接受百炼服务地址。第三方网关请使用 --provider custom。")
    path = url.path.rstrip("/")
    if not path.endswith("/chat/completions"):
        path += "/chat/completions"
    return url._replace(path=path)


def configure(provider=None, model=None, base_url=None, response_format=None):
    """CLI settings override the selected provider's environment and file settings."""
    name = provider or cloud.setting("PASTME_PROVIDER", SETTINGS) or "openai"
    if name not in PRESETS:
        raise ValueError("不支持的服务商，请选择 openai、deepseek、qwen 或 custom。")
    preset = PRESETS[name]

    def setting(option):
        return cloud.setting(preset.prefix + "_" + option, SETTINGS)

    if name in ("custom", "qwen"):
        base = base_url or setting("BASE_URL") or preset.base
    elif base_url is not None:
        raise ValueError("官方服务地址固定。第三方网关请用 --provider custom 并配置独立密钥。")
    else:
        base = preset.base
    if not base:
        raise ValueError("自定义接口需要 --base-url 或 PASTME_CUSTOM_BASE_URL。")
    model = model or setting("MODEL") or preset.model
    if not model:
        raise ValueError("自定义接口需要 --model 或 PASTME_CUSTOM_MODEL。")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/+@-]{0,159}", model) or model.lower().startswith("sk-"):
        raise ValueError("请填写有效的模型 ID。API 密钥只能放在本机密钥配置中。")
    output = response_format or setting("RESPONSE_FORMAT") or preset.output
    if output not in FORMATS:
        raise ValueError("输出格式需为 json_schema、json_object 或 prompt。")
    return Config(name, model, _endpoint(name, base), output)


def add_arguments(parser):
    parser.add_argument("--provider", choices=PRESETS, help="Chat Completions provider (default: openai)")
    parser.add_argument("--model", help="Model ID at the selected provider")
    parser.add_argument("--base-url", help="Custom gateway or regional Qwen API base, without credentials")
    parser.add_argument("--response-format", choices=FORMATS, help="How to request structured model output")


def from_options(parser, options):
    try:
        return configure(options.provider, options.model, options.base_url, options.response_format)
    except ValueError as exc:
        parser.error(str(exc))
