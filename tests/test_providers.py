"""Offline provider contracts. Use synthetic messages and never open a socket."""

from datetime import datetime
from functools import partial
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from pastme import cloud, openai_api as api, providers, server
from pastme.agent import InvalidReply
from pastme.coverage import LOCAL_TIME
from pastme.daybook import Daybook
from pastme.personal import PersonalAgent
from pastme.profile_source import Turn


def response(data):
    text = data if isinstance(data,str) else json.dumps(data,ensure_ascii=False)
    return json.dumps({"choices":[{"message":{"content":text},"finish_reason":"stop"}]}).encode()


class ProviderTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "providers.env"
        for stub in (patch.object(providers,"SETTINGS",self.file),
                     patch.object(api,"KEY_FILE",Path(tmp.name)/"openai.env"),
                     patch.dict("os.environ",{"OPENAI_API_KEY":"official-only"},clear=True),
                     patch.object(cloud,"HTTPSConnection"), patch.object(cloud,"HTTPConnection")):
            stub.start()
            self.addCleanup(stub.stop)
        self.client = cloud.HTTPSConnection.return_value
        self.result = self.client.getresponse.return_value
        self.result.status = 200
        self.result.read.return_value = response({"body":"好呀","refs":[]})
        self.messages = [{"role":"developer","content":"回信"},{"role":"user","content":"你好"}]

    def send(self, config):
        api.completion(config,self.messages)
        args, kw = self.client.request.call_args
        self.assertEqual(args, ("POST",config.endpoint.path))
        self.assertNotIn(api.read_key(config).encode(),kw["body"])
        self.assertNotIn(b"official-only",kw["body"])
        return json.loads(kw["body"]),kw["headers"]["Authorization"]

    def test_openai_model_override_does_not_force_luna_parameters(self):
        config = providers.configure(model="gpt-5.4-mini")
        data,auth = self.send(config)
        self.assertEqual(auth,"Bearer official-only")
        self.assertEqual(data["model"],"gpt-5.4-mini")
        self.assertNotIn("reasoning_effort",data)
        self.assertEqual(data["messages"][0]["role"],"developer")
        self.assertEqual(data["response_format"]["type"],"json_schema")
        self.assertFalse(data["store"])
        self.assertIn("max_completion_tokens",data)
        older,_ = self.send(providers.configure(model="gpt-4.1-mini"))
        self.assertEqual(older["messages"][0]["role"],"system")
        self.assertEqual(self.messages[0],{"role":"developer","content":"回信"})

    def test_config_check_does_not_serve_read_an_archive_or_print_credentials(self):
        self.file.write_text("DEEPSEEK_API_KEY=private-test-value",encoding="utf8")
        args = ["pastme.server","--personal","--provider","deepseek","--model","ds-test","--check-config"]
        with patch("sys.argv",args), patch("sys.stdout",new_callable=StringIO) as output, \
                patch.object(server,"serve") as serve, patch("pastme.daybook.open_book") as load:
            server.main()
        self.assertIn("DeepSeek · ds-test",output.getvalue())
        self.assertIn("DEEPSEEK_API_KEY 已配置",output.getvalue())
        self.assertNotIn("private-test-value",output.getvalue())
        self.assertNotIn("official-only",output.getvalue())
        load.assert_not_called()
        serve.assert_not_called()
        cloud.HTTPSConnection.assert_not_called()

    def test_deepseek_and_qwen_have_separate_keys_and_json_mode(self):
        self.file.write_text("DEEPSEEK_API_KEY=ds-test\nDASHSCOPE_API_KEY=qwen-test\n",encoding="utf8")
        for name,host,path,key in [
            ("deepseek","api.deepseek.com","/chat/completions","ds-test"),
            ("qwen","dashscope.aliyuncs.com","/compatible-mode/v1/chat/completions","qwen-test")]:
            config = providers.configure(name)
            data,auth = self.send(config)
            cloud.HTTPSConnection.assert_called_with(host,timeout=cloud.TIMEOUT)
            self.assertEqual(config.endpoint.path,path)
            self.assertEqual(auth,"Bearer "+key)
            self.assertEqual(data["response_format"],{"type":"json_object"})
            self.assertEqual(data["messages"][0]["role"],"system")
            self.assertIn("JSON Schema",data["messages"][0]["content"])
            self.assertIn('"refs"',data["messages"][0]["content"])
            self.assertNotIn("JSON Schema",self.messages[0]["content"])
            self.assertEqual(data["max_tokens"],512)
            self.assertFalse({"store","reasoning_effort","max_completion_tokens"} & data.keys())
            if name=="qwen":
                self.assertFalse(data["enable_thinking"])
            else:
                self.assertEqual(data["thinking"],{"type":"disabled"})

    def test_missing_keys_never_fall_back_to_official_credentials(self):
        for config in (providers.configure("deepseek"),providers.configure("qwen"),
                       providers.configure("custom","test","https://gateway.example/v1")):
            with self.assertRaises(cloud.ProviderError) as error:
                api.completion(config,self.messages)
            self.assertEqual(error.exception.code,"missing_key")
        cloud.HTTPSConnection.assert_not_called()
        cloud.HTTPConnection.assert_not_called()

    def test_environment_cli_and_hot_key_replacement(self):
        self.file.write_text('PASTME_PROVIDER=qwen\nDASHSCOPE_MODEL="file-model"\n'
                             'DASHSCOPE_API_KEY=first-key\nDASHSCOPE_BASE_URL='
                             'https://ws-test.cn-beijing.maas.aliyuncs.com/compatible-mode/v1/\n',encoding="utf8")
        config = providers.configure()
        self.assertEqual(config.provider,"qwen")
        self.assertEqual(config.endpoint.path,"/compatible-mode/v1/chat/completions")
        self.assertEqual(config.model,"file-model")
        self.assertEqual(api.read_key(config),"first-key")
        with patch.dict("os.environ",{"DASHSCOPE_MODEL":"env-model","DASHSCOPE_API_KEY":"env-key"}):
            self.assertEqual(providers.configure().model,"env-model")
            self.assertEqual(providers.configure(model="cli-model").model,"cli-model")
            self.assertEqual(api.read_key(config),"env-key")
        self.file.write_text("DASHSCOPE_API_KEY=second-key\nPASTME_PROVIDER=deepseek",encoding="utf8")
        self.assertEqual(self.send(config)[1],"Bearer second-key")
        self.assertEqual(config.provider,"qwen")

    def test_custom_path_prompt_mode_and_strict_mode(self):
        self.file.write_text("PASTME_CUSTOM_API_KEY=custom-only",encoding="utf8")
        base = "https://gateway.example:8443/proxy/v1/chat/completions/"
        config = providers.configure("custom","org/test:small",base,"prompt")
        self.result.read.return_value = response('```json\n{"body":"你好","refs":[]}\n```')
        data,auth = self.send(config)
        self.assertEqual(auth,"Bearer custom-only")
        cloud.HTTPSConnection.assert_called_once_with("gateway.example:8443",timeout=cloud.TIMEOUT)
        self.assertEqual(config.endpoint.path,"/proxy/v1/chat/completions")
        self.assertEqual(set(data),{"stream","messages","model","max_tokens"})
        self.assertIn("JSON Schema",data["messages"][0]["content"])
        data,_ = self.send(providers.configure("custom","test",base,"json_schema"))
        self.assertEqual(data["response_format"],api.REPLY_FORMAT)
        self.assertNotIn("JSON Schema",data["messages"][0]["content"])

    def test_only_loopback_can_use_plain_http_and_no_key(self):
        config = providers.configure("custom","demo","http://127.0.0.1:8888/v1")
        client = cloud.HTTPConnection.return_value
        client.getresponse.return_value = self.result
        api.completion(config,self.messages)
        self.assertNotIn("Authorization",client.request.call_args.kwargs["headers"])
        cloud.HTTPSConnection.assert_not_called()
        for url in ["http://gateway.example","https://u:p@gateway.example","https://bad.example/v1?key=dummy",
                    "https://bad.example/#bad","http://localhost.example","https://bad.example:70000",
                    "ftp://bad.example","https://host.invalid/\nmore","/v1","http://127.0.0.1@bad.example",
                    "http://[::1]bad.example"]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                providers.configure("custom","demo",url)
        for name in ["openai","deepseek","qwen"]:
            with self.assertRaises(ValueError):
                providers.configure(name,base_url="https://dashscope.aliyuncs.com.example/v1")
        for args in [("bad",),("custom",),("custom","demo"),("openai","bad model"),
                     ("openai","test",None,"yaml")]:
            with self.assertRaises(ValueError):
                providers.configure(*args)

    def test_invalid_json_shape_cannot_bypass_citation_contract(self):
        self.file.write_text("DEEPSEEK_API_KEY=ds-test",encoding="utf8")
        config = providers.configure("deepseek")
        for reply in ["not json",{"refs":[True],"body":"没有依据"},{"body":"没有引用"},
                      {"body":"多余字段","refs":[],"private":"no"}]:
            self.result.read.return_value = response(reply)
            with self.assertRaises(InvalidReply):
                api.completion(config,self.messages)
        self.result.read.return_value = response({"body":"绕过事实校验","refs":[1]})
        with self.assertRaises(InvalidReply):
            api.personal_completion(config,[self.messages[0],{"role":"user","content":'{"原话":[]}' }])

    def test_full_compatible_portrait_search_and_grounded_reply(self):
        self.file.write_text("DEEPSEEK_API_KEY=ds-test",encoding="utf8")
        config = providers.configure("deepseek")
        stamp = datetime(2025,6,10,12,tzinfo=LOCAL_TIME)
        book = Daybook([Turn(stamp,"a","1","我在写光学实验报告，想解释薄膜的干涉条纹")])
        agent = PersonalAgent(book,partial(api.personal_completion,config),explore=partial(api.structured,config))
        note = dict(topic="光学",detail="在写光学实验报告",kind="明确表达",refs=[1])
        self.result.read.side_effect = [
            response(dict(notes=[dict(note,area="学习与知识")],events=[],choices=[])),
            response(dict(focus=[1],intents=["回忆事实"],limit=3,searches=[dict(query="光学",days=7,around=0)])),
            response(dict(profile=[dict(note,relevant=True)],limit=0,searches=[])),
            response(dict(parts=[dict(kind="事实",text="我在写光学实验报告",evidence=[dict(ref=1,quote="光学实验报告")])])),
        ]
        point = dict(date="2025-06-10",clock="12:00")
        before = agent.query(dict(point,action="portrait"))
        self.client.request.assert_not_called()
        saved = agent.query(dict(point,action="build_portrait",portraitId=before["id"],use=before["use"]))
        answer = agent.query(dict(point,action="answer",mode="voice",question="你在写什么？",portraitId=saved["id"]))
        self.assertEqual(answer["sources"],before["records"])
        self.assertEqual(answer["exploration"]["limits"],[3])
        self.assertEqual(self.client.request.call_count,4)
        for call in self.client.request.call_args_list:
            self.assertEqual(call.kwargs["headers"]["Authorization"],"Bearer ds-test")
            self.assertEqual(json.loads(call.kwargs["body"])["model"],config.model)
