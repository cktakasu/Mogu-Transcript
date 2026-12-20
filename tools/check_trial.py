"""Validate a local Windows trial installation without downloading weights."""

import argparse
from importlib import import_module

from tools import fugu, qwen
from tools.nano import LOCAL, WEIGHTS
from tools.translate import verify


def check(model):
    verify(LOCAL / "model.safetensors", WEIGHTS)
    if model in ("qwen", "qwen35"):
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
    parser.add_argument("model", choices=("qwen", "qwen35", "fugu", "fugu-prices"))
    check(parser.parse_args().model)
