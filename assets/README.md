# Assets

`preview.png` is a generated layout preview. `serena-demo.mp3` is a 20-second excerpt from a continuous narration generated locally with Qwen3-TTS-12Hz-1.7B-CustomVoice, using the Serena preset. It contains the channel greeting and a project overview, without background music.

Runtime fonts and user music stay local and are ignored by Git. Qwen model weights are not included; see https://github.com/QwenLM/Qwen3-TTS for the model and its terms.

The installer downloads Noto Sans CJK from the official `notofonts/noto-cjk` repository. Its font license is available at https://github.com/notofonts/noto-cjk/blob/main/Sans/LICENSE .

The default music is an original procedural composition in `github_daily/music.py`; it does not use third-party recordings. To use your own instrumental track, set `music_file` in `config.local.toml`.
