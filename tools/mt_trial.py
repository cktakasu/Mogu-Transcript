"""Local trial translation adapters. Never download during model loading or inference."""

from tools import fastmt
from tools.translate import BASE, verify

HY_REV = "6c541cd9ceb0f6ae60efb2c29fb597a498203db1"
GEMMA_REPO = "mradermacher/translategemma-4b-it-GGUF"
GEMMA_REV = "d37868f759d2f817a43d28dd80cf9f982ffa62fd"
HY7_REV = "0924f827befbb4f3db4cea8a07dc74fa94024662"
ARTIFACTS = {
    **fastmt.ARTIFACTS,
    "hymt2-7b": (
        BASE / "hymt2-7b" / "Hy-MT2-7B-Q4_K_M.gguf",
        "9f96256500f3fc1ab4d64336b58f52a949a95ad7516b0c229476eef782f9f77b",
    ),
    "translategemma": (
        BASE / "tgemma" / "translategemma-4b-it.Q4_K_M.gguf",
        "81200d03e843d2ec1ece6eeafe7d13cb6e5211e1fcd336ade55790b683a08330",
    ),
    "hymt2-q8": (
        BASE / "hymt2" / "Hy-MT2-1.8B-Q8_0.gguf",
        "5c3fe0b1408a5ceb0143184ef247b11b579c525f4b02b060e6c851bb76fef1a4",
    ),
    "hymt2": (
        BASE / "hymt2" / "Hy-MT2-1.8B-Q4_K_M.gguf",
        "dc5f44fcf1fa496ee7ad725982c0c8c553a4de00259b53af84c4b89fb0c06699",
    ),
}


def instruction(text, context=""):
    if "<｜" in text + context or "<|" in text + context:
        raise ValueError("Reserved control token")
    prefix = ""
    if context:
        prefix = (
            f"Previous question for context only: {context}\n"
            "Translate only the answer below. Resolve omitted actions from the question.\n"
        )
    return (
        prefix + "Translate the following text into Japanese. Note that you should "
        "only output the translated result without any additional explanation:\n\n" + text
    )


def gemma_prompt(text):
    # Ollama translategemma:4b uses Gemma turn markers and a language-pair task.
    if any(tag in text for tag in ("<start_of_turn>", "<end_of_turn>", "<bos>", "<eos>")):
        raise ValueError("Reserved control token")
    return (
        "<start_of_turn>user\n"
        "You are a professional English (en) to Japanese (ja) translator. "
        "Your goal is to accurately convey the meaning and nuances of the original "
        "English text while adhering to Japanese grammar, vocabulary, and cultural sensitivities.\n"
        "Produce only the Japanese translation, without any additional explanations "
        "or commentary. Please translate the following English text into Japanese:\n\n"
        f"{text}<end_of_turn>\n<start_of_turn>model\n"
    )


def standalone(text, context):
    if not context:
        return instruction(text)
    if "<｜" in text + context or "<|" in text + context:
        raise ValueError("Reserved control token")
    return (
        f"Previous turn: {context}\nReply: {text}\n"
        "Translate only the reply into a self-contained Japanese sentence. "
        "Explicitly state the action implied by the previous turn if unambiguous. "
        "If unrelated, do not add details. Output only Japanese."
    )


def load(key, threads, explicit=False):
    path, sha = ARTIFACTS[key]
    verify(path, sha)
    from llama_cpp import Llama

    llm = Llama(model_path=str(path), n_ctx=2048, n_gpu_layers=0, seed=42,
                n_threads=threads, n_threads_batch=threads, verbose=False)

    encode = fastmt.encoder(key, llm) if key in fastmt.FILES else None

    def translate(text, context=""):
        if not text.strip():
            return ""
        if key in fastmt.FILES:
            if context:
                raise ValueError("Sentence input only")
            return fastmt.complete(llm, key, text, encode)
        if key == "translategemma":
            if context:
                raise ValueError("Sentence input only")
            answer = llm.create_completion(
                gemma_prompt(text), temperature=0, max_tokens=256, stop=["<end_of_turn>"]
            )["choices"][0]
            if answer["finish_reason"] != "stop":
                raise ValueError("Incomplete translation")
            return answer["text"].strip()
        prompt = standalone if explicit else instruction
        answer = llm.create_chat_completion(
            messages=[{"role": "user", "content": prompt(text, context)}],
            temperature=0, max_tokens=256,
        )["choices"][0]
        if answer["finish_reason"] != "stop":
            raise ValueError("Incomplete translation")
        return answer["message"]["content"].strip()

    return translate
