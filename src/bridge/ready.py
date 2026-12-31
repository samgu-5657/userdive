"""What is still missing before the assistant can be used, for the guide of the front end. Looks at files only."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from app import engines
from app.models import ModelFile, vision_for
from app.own_voice import FOLDER, model_files
from app.settings import Settings
from speech.models import BUILT_IN, find, in_use, stop_words

LLAMA = "https://github.com/ggml-org/llama.cpp/releases"
MODEL = "https://huggingface.co/unsloth/Muse-Glimmer-1.5-30B-GGUF"
EYES = "https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B-GGUF"
SPEECH = "https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models"
STOP_WORDS = "https://github.com/k2-fsa/sherpa-onnx/releases/tag/kws-models"

VOICE = "https://huggingface.co/Serveurperso/Qwen3-TTS-GGUF/tree/main"


def server_file(folder: str, windows: bool) -> Path:
    return Path(folder) / ("llama-server.exe" if windows else "llama-server")


def steps(settings: Settings, files: list[ModelFile], using: ModelFile | None, *, windows: bool, answering: bool = False,
          engine: engines.Engine | None = None, exists: Callable[[Path], bool] = Path.is_file) -> list[dict]:
    """id, title, words, link, where, done, needed. answering: a model somebody else started is there already.
    engine: the program that was chosen; one that cannot use the graphics card does not count."""
    exe, models, speech = server_file(settings.server_folder, windows), settings.models_folder, Path(settings.speech_folder)
    eyes = vision_for(using, files, settings.vision.get(using.path.name, "")) if using else None
    if windows:                              # one build per kind of graphics card, each in a folder of its own
        card = engines.best_card()
        program = ("server", "模型程序", engines.advice(card), engines.RELEASE, exe.parent / engines.wanted(card), 
                   answering or bool(engines.found(exe.parent)) and (engine is None or engine.sees), True)
    else:
        program = ("server", "模型程序", f"下载 llama.cpp，解压后让 {exe.name} 在这个文件夹里", LLAMA, exe.parent, answering or exists(exe), True)
    out = [program,
           ("model", "大模型", "下载一个 .gguf 模型文件。推荐 Muse-Glimmer-1.5-30B，约 15 GB，需要约 20 GB 显存", MODEL, models,
            answering or using is not None, True),
           ("eyes", "视觉文件", "同一个模型的 mmproj 文件。没有它也能聊天，但看不了图", EYES, models, eyes is not None, False)]
    if windows and BUILT_IN.is_dir():        # they came with the package: nothing to download
        own = "安装包里自带，不用下载"
        out += [("speech", "听写模型", own, "", BUILT_IN, in_use(find(speech)) is not None, False),
                ("stop", "停止词模型", own, "", BUILT_IN, stop_words(speech) is not None, False),
                ("voice", "澪汐的声音", own, "", BUILT_IN, model_files(speech) is not None, False)]
    elif windows:
        out += [("speech", "听写模型", "想用说的才需要。解压后把整个文件夹放进去", SPEECH, speech, in_use(find(speech)) is not None, False),
                ("stop", "停止词模型", "听见“停止”就停下。也要解压整个文件夹", STOP_WORDS, speech, stop_words(speech) is not None, False),
                ("voice", "澪汐的声音", "下载 qwen-talker-0.6b-base-Q8_0.gguf 和 qwen-tokenizer-12hz-Q8_0.gguf，共 1.3 GB。没有它就用 Windows 自带的声音", VOICE,
                 speech / FOLDER, model_files(speech) is not None, False)]
    names = ("id", "title", "words", "link", "where", "done", "needed")
    return [{**dict(zip(names, row)), "where": str(row[4])} for row in out]
