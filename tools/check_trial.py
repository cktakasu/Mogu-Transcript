"""Validate a local Windows trial installation without downloading weights."""

import argparse
from importlib import import_module

from tools import fastmt, fugu, qwen
from tools.nano import LOCAL, WEIGHTS
from tools.translate import verify


def check(model):
    for module in ("torch", "transformers", "numpy", "scipy"):
        import_module(module)
    for name in ("tokenizer.json", "tokenizer_config.json", "config.json", "processor_config.json",
                 "chat_template.jinja", "generation_config.json"):
        if not (LOCAL / name).is_file():
            raise FileNotFoundError(LOCAL / name)
    verify(LOCAL / "model.safetensors", WEIGHTS)
    if model in fastmt.FILES:
        verify(*fastmt.ARTIFACTS[model])
        if model != "plamo2":
            fastmt.encoder(model, None)
        import_module("llama_cpp")
    elif model in ("qwen", "qwen35"):
        _, _, path, digest = qwen.artifact(model)
        verify(path, digest)
        import_module("llama_cpp")
    else:
        fugu.check()
        import_module("ctranslate2")
        import_module("sentencepiece")
    import_module("pyaudiowpatch")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=(*fastmt.FILES, "qwen", "qwen35", "fugu", "fugu-prices"))
    check(parser.parse_args().model)
