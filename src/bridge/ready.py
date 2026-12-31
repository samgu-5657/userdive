"""What is still missing before the assistant can be used, for the guide of the front end. Looks at files only."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from app import engines
from app.models import ModelFile, vision_for
from app.own_voice import CODEC, FOLDER, TALKER, model_files
from app.settings import Settings
from speech.models import BUILT_IN, find, in_use, stop_words

LLAMA = "https://github.com/ggml-org/llama.cpp/releases"
MODEL = "https://huggingface.co/unsloth/Muse-Glimmer-1.5-30B-GGUF"
EYES = "https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B-GGUF"
SPEECH = "https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models"
STOP_WORDS = "https://github.com/k2-fsa/sherpa-onnx/releases/tag/kws-models"

VOICE = "https://huggingface.co/Serveurperso/Qwen3-TTS-GGUF"
QWEN = "https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF"
MUSE_NAME, QWEN_NAME = "推荐：Muse-Glimmer-1.5-30B", "或者：Qwen4-35B，回答更快，两个文件都要"


def on_hub(page: str, path: str, size: str, of: str = "", note: str = "") -> dict:
    """One file on Hugging Face; the link starts the download. Names and sizes were compared with the site on 2026-12-31."""
    return {"of": of, "name": path.split("/")[-1], "size": size, "link": f"{page}/resolve/main/{path}?download=true", "note": note}


FILES = {
    "model": [on_hub(MODEL, "Muse-Glimmer-1.5-30B-NVFP4.gguf", "16.4 GB", MUSE_NAME),
              on_hub(QWEN, "Qwen4-35B-A3B-GSQ-RCO-Q3_K-00001-of-00002.gguf", "16.6 GB", QWEN_NAME),
              on_hub(QWEN, "ngram/Qwen4-35B-A3B-ngram-Q8_0.gguf", "21.8 GB",       # one table for every build, so it has a name of its own there
                     note="下载后改名为 Qwen4-35B-A3B-GSQ-RCO-Q3_K-00002-of-00002.gguf，和上面那个放在一起")],
    "eyes": [on_hub(EYES, "mmproj-Muse-Glimmer-1.5-30B-INT4.gguf", "1.7 GB", "用 Muse 就下这个"),
             on_hub(QWEN, "mmproj-Qwen4-35B-A3B-BF16.gguf", "0.9 GB", "用 Qwen4 就下这个")],
    "voice": [on_hub(VOICE, TALKER, "1.0 GB", "两个都要"), on_hub(VOICE, CODEC, "0.3 GB")],
}


def server_file(folder: str, windows: bool) -> Path:
    return Path(folder) / ("llama-server.exe" if windows else "llama-server")


def steps(settings: Settings, files: list[ModelFile], using: ModelFile | None, *, windows: bool, answering: bool = False,
          engine: engines.Engine | None = None, exists: Callable[[Path], bool] = Path.is_file) -> list[dict]:
    """id, title, words, link, where, done, needed, files. answering: a model somebody else started is there already.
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
           ("model", "大模型", "在 Hugging Face 上免费下载，不用注册。选一个就行，都需要约 20 GB 显存", MODEL, models,
            answering or using is not None, True),
           ("eyes", "视觉文件", "也在 Hugging Face 上，要和大模型配套。没有它也能聊天，但看不了图", EYES, models, eyes is not None, False)]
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
    return [{**dict(zip(names, row)), "where": str(row[4]), "files": FILES.get(row[0], []) if row[3] else []} for row in out]
