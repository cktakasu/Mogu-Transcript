"""Optional, local-only English to Japanese models for the speed trial."""
from pathlib import Path
from shutil import copyfileobj

from tools.nano import LOCAL

# Repository, revision, filename and digest of each Q4_K_M artifact.
FILES = {
    "cat08": ("mradermacher/CAT-Translate-0.8b-GGUF",
              "834d0624185e964856a1b3c43eb5e114c9c41df5", "CAT-Translate-0.8b.Q4_K_M.gguf",
              "6de8e40b687eb2248727c8ad208c54af8c82ad52b415901859d5fcd7fd65bb4c"),
    "cat14": ("mradermacher/CAT-Translate-1.4b-GGUF",
              "2eb35647e57b5981c14611e67b9ad205329b498d", "CAT-Translate-1.4b.Q4_K_M.gguf",
              "332371e7aa764c6dde6df70956062e839aed69ad3db28e1af118aa99b6f63467"),
    "cat33": ("Sundowner123/cat-translate-3.3b-gguf",
              "d4804b03a7680ae41057959e1b50466c35ab3516", "cat-translate-3.3b-Q4_K_M.gguf",
              "3291c9ed2d55feba6bce21141e59feff8470379889327367d77a7d41f294f64c"),
    "plamo2": ("pfnet/plamo-3-translate-2b-GGUF",
               "784723518cc5a92bdca184a79b4b9934c9543b2d", "plamo-3-translate-2b-Q4_K_M.gguf",
               "1ffd9073afcc70e35ccc942428aa2b73d7aa2b9ea779bf504b775369e0276c13"),
}
ARTIFACTS = {key: (LOCAL.parent / "fastmt" / name, sha)
             for key, (_, _, name, sha) in FILES.items()}


TOKENIZERS = {
    "cat": ("cyberagent/CAT-Translate-0.8b", "b555f93ef67846b6ed2773e0d2f16ceb0d30adb9",
            "cat-tokenizer.json", "26df73eb8312c8bc571cb27123198be013ff591c5d9b683e16ccb450ac3426de"),
    "cat33": ("cyberagent/CAT-Translate-3.3b", "47e382331d005acd54a42cdf088a76aa88788e0c",
              "cat33-tokenizer.json", "7d59e63a3188c11f74698e68ecb2360471536f1218ca3a01b13e619e8d19f18a"),
}


def encoder(key, llm):
    if key == "plamo2":
        return lambda source: llm.tokenize(source.encode("utf8"), special=True)
    from tokenizers import Tokenizer
    from tools.translate import verify

    # The 0.8B and 1.4B repositories share the same tokenizer. GGUF splitting
    # differs on ordinary English words, even with matching special token IDs.
    _, _, name, sha = TOKENIZERS["cat33" if key == "cat33" else "cat"]
    path = LOCAL.parent / "fastmt" / name
    verify(path, sha)
    tokenizer = Tokenizer.from_file(str(path))
    return lambda source: tokenizer.encode(source).ids


def prompt(key, text):
    if any(token in text for token in ("<|", "<s>", "</s>")):
        raise ValueError("Reserved control token")
    if key == "plamo2":
        return ("<|plamo:tag|>dataset<|plamo:msg|>translation"
                f"<|plamo:tag|>input<|plamo:msg|>{text}"
                "<|plamo:tag|>output<|plamo:key|>lang<|plamo:val|>ja<|plamo:msg|>",
                ["<|plamo:tag|>", "<|plamo:bos|>"])
    if key not in FILES:
        raise ValueError("Unknown model")
    return (f"<|user|>Translate the following English text into Japanese.\n\n{text}</s><|assistant|>",
            ["</s>", "<|user|>"])


def complete(llm, key, text, encode):
    source, stop = prompt(key, text)
    tokens = encode(source)
    answer = llm.create_completion(tokens, temperature=0, max_tokens=256, stop=stop)["choices"][0]
    if answer["finish_reason"] != "stop" or not answer["text"].strip():
        raise ValueError("Incomplete translation")
    return answer["text"].strip()


def prepare(key):
    """Explicit preparation only. Normal translation has no network fallback."""
    from huggingface_hub import hf_hub_download
    from tools.translate import verify

    directory = LOCAL.parent / "fastmt"
    repo, revision, name, sha = FILES[key]
    sources = [(repo, revision, name, name, sha)]
    if key != "plamo2":
        repo, revision, name, sha = TOKENIZERS["cat33" if key == "cat33" else "cat"]
        sources.append((repo, revision, "tokenizer.json", name, sha))
    for repo, revision, remote, name, sha in sources:
        path = directory / name
        if not path.exists():
            source = Path(hf_hub_download(repo, remote, revision=revision))
            verify(source, sha)
            directory.mkdir(exist_ok=True, parents=True)
            with source.open("rb") as src, path.open("xb") as dst:
                copyfileobj(src, dst)
        verify(path, sha)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", nargs="+", required=True, choices=FILES)
    for model in parser.parse_args().prepare:
        prepare(model)
