using System.Text;
using System.Text.Json;

namespace Userdive.App.Backend;

/// <summary>
/// A pretended back end for the web page, for pictures and for tests. It knows a few sentences by heart, touches nothing
/// and says so.
/// </summary>
public sealed class DemoBackend : IBackend
{
    private static readonly (string Part, string Plan)[] Plans =
    [
        ("记事本", "打开记事本，然后写上“明天下午三点开会”，然后保存"),
        ("刷新", "点一下“刷新”按钮"),
        ("抄", "抄下网页上的“会议时间”，然后打开记事本，然后写上抄下的内容"),
        ("搜", "用浏览器搜索你说的内容"),
        ("声音", "把音量调到 30"),
        ("深色", "看着屏幕一步步做：把界面改成深色模式"),
    ];

    private readonly Func<int, Task> _wait;
    private readonly bool _full;
    private string _mode = "", _look = "off";
    private bool _mic, _ball, _asleep;
    private int _round, _loads;

    /// <param name="wait">Milliseconds to wait; tests pass one that does not.</param>
    /// <param name="full">Everything is installed and memories exist, for pictures.</param>
    public DemoBackend(Func<int, Task>? wait = null, bool full = true)
    {
        _wait = wait ?? Task.Delay;
        _full = full;
    }

    public event Action<JsonElement>? Said;

    public void Start()
    {
        Say("""
            {"event":"hello","protocol":1,"platform":"win32","can_act":true,"data":"",
             "settings":{"start_model":true,"strip":true,"ball":"中","speak":false,"speak_rate":"正常","voice":"澪汐","remember":true,"engine":"必应",
                         "talk_key":"ctrl+alt+shift+v","notes_folder":"文档\\LCA","server_folder":"桌面\\rocm"},
             "choices":{"engine":["谷歌","必应","百度"],"ball":["小","中","大"],"speak_rate":["慢","正常","快"],"voice":["澪汐","慧慧"]}}
            """);
        Say(_full
            ? """{"event":"model","state":"ready","name":"Muse-Glimmer-1.5-30B","message":""}"""
            : """{"event":"model","state":"off","name":"没有模型","message":""}""");
        Say("""
            {"event":"models","how":"换模型只要三步：\n1. 下载 .gguf 模型文件，要能看图的话再下载配套的 mmproj 文件。\n2. 点“打开模型文件夹”，把文件放进去。\n3. 点“刷新”，再点那个模型后面的“使用”。",
             "using":{"title":"Muse-Glimmer-1.5-30B","detail":"桌面\\rocm\\models\\Muse-Glimmer-1.5-30B-NVFP4.gguf\n视觉文件：mmproj-Muse-Glimmer-1.5-30B-INT4.gguf","layers":"50","layers_hint":"共 53 层，自动算出放 50"},
             "rows":[{"title":"Muse-Glimmer-1.5-30B","detail":"15.2 GB   能看图","path":"a","using":true,"usable":true},
                     {"title":"Open-Skydive-Reflex-4B","detail":"4.1 GB   能看图","path":"b","using":false,"usable":true}]}
            """);
        Say("""{"event":"card","name":"AMD Radeon RX 7900 XT","memory":"19.9 GB","part":95,"words":"已用 18.9 GB，还剩 1.0 GB","program":"模型程序：ROCm 版"}""");
        Say("""
            {"event":"speech","folder":"桌面\\rocm\\speech","line":"",
             "using":{"title":"X-ASR","detail":"没有载入，不占内存。打开语音时才载入。在处理器上运行，不占显存","stop":"停止词模型：5 MB，专门听“停止”，固定不换"},
             "rows":[{"title":"X-ASR","detail":"169 MB   sherpa-onnx-x-asr-480ms-streaming","path":"a","using":true,"usable":true},
                     {"title":"Rumble","detail":"648 MB   这种模型要等你说完才能写字，现在还不支持","path":"b","using":false,"usable":false}]}
            """);
        var done = _full ? "true" : "false";
        Say($$"""
            {"event":"guide","steps":[
             {"id":"server","title":"模型程序","words":"下载 llama.cpp，解压后让 llama-server.exe 在这个文件夹里","link":"https://github.com/ggml-org/llama.cpp/releases","where":"桌面\\rocm","done":true,"needed":true},
             {"id":"model","title":"大模型","words":"在 Hugging Face 上免费下载，不用注册。选一个就行，都需要约 20 GB 显存","link":"https://huggingface.co/unsloth/Muse-Glimmer-1.5-30B-GGUF","where":"桌面\\rocm\\models","done":{{done}},"needed":true,
              "files":[{"of": "推荐：Muse-Glimmer-1.5-30B", "name": "Muse-Glimmer-1.5-30B-NVFP4.gguf", "size": "16.4 GB", "link": "https://huggingface.co/unsloth/Muse-Glimmer-1.5-30B-GGUF/resolve/main/Muse-Glimmer-1.5-30B-NVFP4.gguf?download=true", "note": ""}, {"of": "或者：Qwen4-35B，回答更快，两个文件都要", "name": "Qwen4-35B-A3B-GSQ-RCO-Q3_K-00001-of-00002.gguf", "size": "16.6 GB", "link": "https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF/resolve/main/Qwen4-35B-A3B-GSQ-RCO-Q3_K-00001-of-00002.gguf?download=true", "note": ""}, {"of": "", "name": "Qwen4-35B-A3B-ngram-Q8_0.gguf", "size": "21.8 GB", "link": "https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF/resolve/main/ngram/Qwen4-35B-A3B-ngram-Q8_0.gguf?download=true", "note": "下载后改名为 Qwen4-35B-A3B-GSQ-RCO-Q3_K-00002-of-00002.gguf，和上面那个放在一起"}]},
             {"id":"eyes","title":"视觉文件","words":"也在 Hugging Face 上，要和大模型配套。没有它也能聊天，但看不了图","link":"https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B-GGUF","where":"桌面\\rocm\\models","done":{{done}},"needed":false,
              "files":[{"of": "用 Muse 就下这个", "name": "mmproj-Muse-Glimmer-1.5-30B-INT4.gguf", "size": "1.7 GB", "link": "https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B-GGUF/resolve/main/mmproj-Muse-Glimmer-1.5-30B-INT4.gguf?download=true", "note": ""}, {"of": "用 Qwen4 就下这个", "name": "mmproj-Qwen4-35B-A3B-BF16.gguf", "size": "0.9 GB", "link": "https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF/resolve/main/mmproj-Qwen4-35B-A3B-BF16.gguf?download=true", "note": ""}]},
             {"id":"speech","title":"听写模型","words":"想用说的才需要。解压后把整个文件夹放进去","link":"https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models","where":"桌面\\rocm\\speech","done":{{done}},"needed":false},
             {"id":"stop","title":"停止词模型","words":"听见“停止”就停下。也要解压整个文件夹","link":"https://github.com/k2-fsa/sherpa-onnx/releases/tag/kws-models","where":"桌面\\rocm\\speech","done":{{done}},"needed":false}]}
            """);
        State();
    }

    public void Order(string what, params object[] args)
    {
        switch (what)
        {
            case "choose":
                Awake();
                _mode = (string)args[0];
                (_ball, _mic, _look) = (_mode == "voice", false, "off");
                Write("hint", _mode switch
                {
                    "voice" => "澪汐来了：点她一下开始说话，再点一下结束。",
                    "type" => "这里是演示，不会操作任何电脑。",
                    _ => "只看计划：无论写什么，都不会操作电脑。",
                });
                Ball();
                break;
            case "typed":
                Awake();
                if (_mode == "") _mode = "type";
                _ = Work((string)args[0]);
                return;
            case "mic":
                _mic = !_mic;
                _look = _mic ? "listening" : "off";
                break;
            case "voice_off":
                (_mic, _look) = (false, _look == "listening" ? "off" : _look);
                break;
            case "sleep":
                _round++;
                _loads++;
                (_asleep, _mode, _look, _mic, _ball) = (true, "", "off", false, false);
                Model("off");
                Ball();
                Write("hint", "澪汐休息了。写一句话，或点“叫醒澪汐”，她就回来。（这里是演示，没有真的模型）");
                break;
            case "model":
                _ = Load();
                return;
            case "pause":
                _look = _look == "paused" ? "acting" : "paused";
                break;
            case "stop":
                _round++;
                _look = "halted";
                Write("hint", "已停下");
                break;
            case "ball":
                _ball = !_ball;
                if (!_ball) (_mic, _look) = (false, _look == "listening" ? "off" : _look);
                Ball();
                break;
            case "ball_pressed":
                Order(args[0] is "mic" ? "mic" : args[0] is "task" ? "pause" : "nothing");
                return;
            case "memory":
                Say(_full
                    ? """
                      {"event":"memory","rows":[{"table":"words","name":"课程表","text":"常说的词：课程表"},
                       {"table":"sites","name":"校园网","text":"网站：打开校园网 → https://example.edu"},
                       {"table":"ways","name":"深色模式","text":"做法：改成深色模式 → 打开设置，点个性化，点颜色，选深色"}]}
                      """
                    : """{"event":"memory","rows":[]}""");
                return;
            case "forget_all" or "forget":
                Say("""{"event":"memory","rows":[]}""");
                return;
            case "change":
                Say(Json(w =>
                {
                    w.WriteString("event", "setting");
                    w.WriteString("name", (string)args[0]);
                    if (args[1] is bool yes) w.WriteBoolean("value", yes); else w.WriteString("value", args[1].ToString());
                }));
                Say("""{"event":"setting_line","text":"已保存","good":true}""");
                return;
            case "try_model":
                Say("""{"event":"model_line","text":"听懂指令 7/7，每句约 0.8 秒；看图找按钮 4/4，每次约 6.4 秒。这几道题过关。（演示数据，来自一次真实测试）"}""");
                return;
        }
        State();
    }

    private void Model(string state) => Say($$"""{"event":"model","state":"{{state}}","name":"Muse-Glimmer-1.5-30B","message":""}""");

    private void Awake()
    {
        if (!_asleep) return;
        _loads++;
        _asleep = false;
        Model("ready");
    }

    private async Task Load()
    {
        var load = ++_loads;
        Model("starting");
        for (var i = 0; i <= 20; i++)
        {
            Say($$"""{"event":"loading","part":{{(i / 20.0).ToString(System.Globalization.CultureInfo.InvariantCulture)}}}""");
            await _wait(120);
            if (load != _loads) return;          // cancelled, or already awake
        }
        Awake();
    }

    private async Task Work(string text)
    {
        var round = ++_round;
        Write("you", text);
        Look("thinking");
        await _wait(900);
        if (round != _round) return;
        var plan = Array.Find(Plans, p => text.Contains(p.Part, StringComparison.Ordinal)).Plan;
        if (plan is null)
        {
            Write("result", "这里是网页演示，只背了几句话。试试“打开记事本，写上明天下午三点开会，然后保存”，或下载后跟真的我说。");
            Look("ask");
            return;
        }
        if (_mode != "plan")
        {
            Look("acting");
            await _wait(1500);
            if (round != _round) return;
        }
        Write("result", _mode == "plan" ? $"计划（没有执行）：{plan}" : $"完成（演示）：{plan}");
        Look("speaking");
        await _wait(1400);
        if (round == _round) Look("off");
    }

    private void Look(string look)
    {
        _look = look;
        State();
    }

    private void State()
    {
        var text = _look switch
        {
            "listening" => "在听，请说话",
            "thinking" => "正在理解指令",
            "acting" => "正在做，请先别碰鼠标键盘",
            "paused" => "停在一半。点“继续”接着做",
            _ => _mode == "" ? "想说话就点她，想打字直接写" : "说一句，或写一句",
        };
        Say(Json(w =>
        {
            w.WriteString("event", "state");
            w.WriteString("mode", _mode);
            w.WriteString("text", text);
            w.WriteBoolean("mic", _mic);
            w.WriteBoolean("can_mic", _mode != "");
            w.WriteBoolean("busy", _look is "thinking" or "acting");
            w.WriteBoolean("go_on", _look == "paused");
            w.WriteBoolean("ball", _ball);
        }));
        Say($$"""{"event":"face","look":"{{_look}}","busy":false}""");
        Say($$"""{"event":"ball_state","mic":{{(_mic ? "true" : "false")}},"go_on":{{(_look == "paused" ? "true" : "false")}},"loud":{{(_mic ? 2 : 0)}},"through":false}""");
    }

    private void Ball() => Say($$"""{"event":"ball","open":{{(_ball ? "true" : "false")}},"size":66,"at":[]}""");

    private void Write(string kind, string text) => Say(Json(w =>
    {
        w.WriteString("event", "write");
        w.WriteString("kind", kind);
        w.WriteString("text", text);
    }));

    private static string Json(Action<Utf8JsonWriter> fill)
    {
        using var buffer = new MemoryStream();
        using (var w = new Utf8JsonWriter(buffer))
        {
            w.WriteStartObject();
            fill(w);
            w.WriteEndObject();
        }
        return Encoding.UTF8.GetString(buffer.ToArray());
    }

    private void Say(string json)
    {
        using var parsed = JsonDocument.Parse(json);
        Said?.Invoke(parsed.RootElement.Clone());
    }
}
