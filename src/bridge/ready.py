"""What is still missing before the assistant can be used, for the guide of the front end. Looks at files only."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from app import engines
from app.advice import GB, PICKS, File, Pick, gb, pick, says
from app.models import ModelFile, vision_for
from app.own_voice import CODEC, FOLDER, TALKER, model_files
from app.settings import Settings
from speech.models import BUILT_IN, find, in_use, stop_words

LLAMA = "https://github.com/ggml-org/llama.cpp/releases"
SPEECH = "https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models"
STOP_WORDS = "https://github.com/k2-fsa/sherpa-onnx/releases/tag/kws-models"

VOICE = "https://huggingface.co/Serveurperso/Qwen3-TTS-GGUF"


def on_hub(file: File, of: str = "") -> dict:
    """One file on Hugging Face for the guide."""
    return {"of": of, "name": file.name, "size": gb(file.size), "link": file.link,
            "note": f"下载后改名为 {file.save_as}，和上面那个放在一起" if file.save_as else ""}


def big(picks: tuple[Pick, ...]) -> list[dict]:
    both = lambda p: "，两个文件都要" if len(p.files) > 1 else ""  # noqa: E731
    name = lambda p: p.title if len(picks) == 1 else f"显存 {p.card}：{p.title}，{p.note}"  # noqa: E731
    return [on_hub(f, name(p) + both(p) if f is p.files[0] else "") for p in picks for f in p.files]


def eyes_for(picks: tuple[Pick, ...]) -> list[dict]:
    """The vision files; one that belongs to several models is named once."""
    return [on_hub(f, "配 " + "、".join(p.title for p in picks if p.eyes == f)) for f in dict.fromkeys(p.eyes for p in picks)]


HER_VOICE = (File(VOICE, TALKER, 992615488), File(VOICE, CODEC, 291150624))


def server_file(folder: str, windows: bool) -> Path:
    return Path(folder) / ("llama-server.exe" if windows else "llama-server")


def steps(settings: Settings, files: list[ModelFile], using: ModelFile | None, *, windows: bool, answering: bool = False,
          engine: engines.Engine | None = None, exists: Callable[[Path], bool] = Path.is_file) -> list[dict]:
    """id, title, words, link, where, done, needed, files. answering: a model somebody else started is there already.
    engine: the program that was chosen; one that cannot use the graphics card does not count."""
    card = engines.best_card()
    memory = 0 if card is None or card.built_in else card.memory
    picks = PICKS if card is None else (pick(memory),)       # a card that is not known: what there is for each size
    downloads = {"model": big(picks), "eyes": eyes_for(picks), "voice": [on_hub(f) for f in HER_VOICE]}
    which = "没有认出显卡，按你的显存大小选一个" if card is None else \
        (f"你的显卡有 {memory / GB:.0f} GB 显存，" if memory else "没有独立显卡，") + says(memory)
    exe, models, speech = server_file(settings.server_folder, windows), settings.models_folder, Path(settings.speech_folder)
    eyes = vision_for(using, files, settings.vision.get(using.path.name, "")) if using else None
    if windows:                              # one build per kind of graphics card, each in a folder of its own
        program = ("server", "模型程序", engines.advice(card), engines.RELEASE, exe.parent / engines.wanted(card),
                   answering or bool(engines.found(exe.parent)) and (engine is None or engine.sees), True)
    else:
        program = ("server", "模型程序", f"下载 llama.cpp，解压后让 {exe.name} 在这个文件夹里", LLAMA, exe.parent, answering or exists(exe), True)
    out = [program,
           ("model", "大模型", f"{which}。在 Hugging Face 上免费下载，不用注册", picks[0].page, models,
            answering or using is not None, True),
           ("eyes", "视觉文件", "也在 Hugging Face 上，要和大模型配套。没有它也能聊天，但看不了图", picks[0].page, models, eyes is not None, False)]
    if windows and BUILT_IN.is_dir():        # they came with the package: nothing to download
        own = "安装包里自带，不用下载"
        out += [("speech", "听写模型", own, "", BUILT_IN, in_use(find(speech)) is not None, False),
                ("stop", "停止词模型", own, "", BUILT_IN, stop_words(speech) is not None, False),
                ("voice", "澪汐的声音", own, "", BUILT_IN, model_files(speech) is not None, False)]
    elif windows:
        out += [("speech", "听写模型", "想用说的才需要。解压后把整个文件夹放进去", SPEECH, speech, in_use(find(speech)) is not None, False),
                ("stop", "停止词模型", "听见“停止”就停下。也要解压整个文件夹", STOP_WORDS, speech, stop_words(speech) is not None, False),
                ("voice", "澪汐的声音", "在 Hugging Face 上。没有它就用 Windows 自带的声音", VOICE,
                 speech / FOLDER, model_files(speech) is not None, False)]
    names = ("id", "title", "words", "link", "where", "done", "needed")
    return [{**dict(zip(names, row)), "where": str(row[4]), "files": downloads.get(row[0], []) if row[3] else []} for row in out]
