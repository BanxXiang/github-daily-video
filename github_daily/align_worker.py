import json
import math
import os
from pathlib import Path
import sys
import wave

import numpy as np
from scipy.signal import resample_poly
import torch
from transformers import AutoModelForTokenClassification, AutoProcessor

from .core import WorkflowError, load_config, local_path, save_json
from .editorial import spoken_text


def sentence_manifest(speech, timestamps, word_counts):
    if not all(word_counts) or sum(word_counts) != len(timestamps):
        raise WorkflowError("口播句子和对齐结果的词数不匹配，未生成错误字幕")
    spans, offset = [], 0
    for count in word_counts:
        spans.append((max(0, timestamps[offset]["start_time"]), min(speech["duration"], timestamps[offset + count - 1]["end_time"])))
        offset += count
    boundaries = [0.0] + [(spans[i][1] + spans[i + 1][0]) / 2 for i in range(len(spans) - 1)] + [speech["duration"]]
    if any(end <= start for start, end in zip(boundaries, boundaries[1:])):
        raise WorkflowError("字幕对齐的句子边界无效，请检查 align.log")
    return [{**line, "file": speech["file"], "duration": boundaries[i + 1] - boundaries[i], "start": boundaries[i], "end": boundaries[i + 1], "speech_start": spans[i][0], "speech_end": spans[i][1], "sample_rate": speech["sample_rate"]} for i, line in enumerate(speech["segments"])]


def main():
    config = load_config()
    directory = Path(sys.argv[1]).resolve()
    speech = json.loads((directory / "speech.json").read_text())
    os.environ["HF_HUB_OFFLINE"] = "1"
    with wave.open(speech["file"], "rb") as stream:
        if stream.getnchannels() != 1 or stream.getsampwidth() != 2:
            raise WorkflowError("字幕对齐需要单声道 PCM16 配音")
        samples = np.frombuffer(stream.readframes(stream.getnframes()), dtype="<i2").astype(np.float32) / 32768
        rate = stream.getframerate()
    divisor = math.gcd(rate, 16000)
    samples = resample_poly(samples, 16000 // divisor, rate // divisor)
    path = str(local_path(config, config["aligner_model"]))
    processor = AutoProcessor.from_pretrained(path, local_files_only=True)
    model = AutoModelForTokenClassification.from_pretrained(path, dtype=torch.bfloat16, attn_implementation="sdpa", local_files_only=True).to("cuda:0")
    texts = [spoken_text(line["text"]) for line in speech["segments"]]
    inputs, word_lists = processor.prepare_forced_aligner_inputs(audio=samples, transcript="\n".join(texts), language="Chinese", return_tensors="pt")
    inputs = inputs.to(model.device, model.dtype)
    with torch.inference_mode():
        outputs = model(**inputs)
    timestamps = processor.decode_forced_alignment(logits=outputs.logits, input_ids=inputs["input_ids"], word_lists=word_lists, timestamp_token_id=model.config.timestamp_token_id)[0]
    counts = [len(processor.split_words_for_alignment(text, "Chinese")) for text in texts]
    save_json(directory / "word-timestamps.json", timestamps)
    manifest = sentence_manifest(speech, timestamps, counts)
    save_json(directory / "audio.json", manifest)
    print(f"已对齐 {len(manifest)} 句，{speech['duration']:.2f} 秒，保留整期连续音轨", flush=True)


if __name__ == "__main__":
    main()
