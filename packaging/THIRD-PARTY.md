# Third-party software in the packages

| What | License |
|---|---|
| [.NET](https://github.com/dotnet/runtime) | MIT |
| [Avalonia](https://github.com/AvaloniaUI/Avalonia) | MIT |
| [SkiaSharp](https://github.com/mono/SkiaSharp), Skia, HarfBuzz | MIT, BSD-3-Clause, MIT |
| [CommunityToolkit.Mvvm](https://github.com/CommunityToolkit/dotnet) | MIT |
| [CPython](https://www.python.org/) from [python-build-standalone](https://github.com/astral-sh/python-build-standalone) | PSF-2.0; the libraries in it have their own, see `backend/python` |
| Python packages in `packaging/requirements.lock` | see the `*.dist-info` folders in `backend/python` |
| [qwentts.cpp](https://github.com/ServeurpersoCom/qwentts.cpp) with [ggml](https://github.com/ggml-org/ggml), Windows only | MIT, see `backend/voice` |
| [X-ASR](https://huggingface.co/GilgameshWind/X-ASR-zh-en), as converted for [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx), Windows only | Apache-2.0, unchanged, see `backend/speech` |
| [KWS Zipformer zh-en 3M](https://github.com/k2-fsa/sherpa-onnx/releases/tag/kws-models) of the Next-gen Kaldi team, Windows only | Apache-2.0, unchanged, see `backend/speech` |
| [Qwen3-TTS 0.6B Base](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base), as [converted to GGUF](https://huggingface.co/Serveurperso/Qwen3-TTS-GGUF), Windows only | Apache-2.0, unchanged, see `backend/speech` |
| [Smiley Sans](https://github.com/atelier-anchor/smiley-sans) | SIL OFL 1.1, unchanged |
| [Noto Sans SC](https://fonts.google.com/noto/specimen/Noto+Sans+SC) | SIL OFL 1.1, reduced to the characters of GB 2312 and the name 澪汐 |

On Linux the package shows the icon for programs of the [Tango](http://tango.freedesktop.org/) icon theme, which is in the public domain.
The license texts of the fonts are in `frontend/src/Userdive.App/Assets/Fonts`.
