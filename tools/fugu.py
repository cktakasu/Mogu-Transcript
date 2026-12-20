"""Pinned FuguMT en-ja conversion by jkawamoto, CC BY-SA 4.0."""

from tools.nano import LOCAL

REPO = "jkawamoto/fugumt-en-ja-ct2"
REV = "5bdad25200fcf251bbf019a6ee613002df52869b"
PATH = LOCAL.parent / "fugu"
SPM = "92fcbf6449e47457866ec98891dab09ef625e57d9637fe3fdbbe44fc1a365b6d"
HASHES = {
    "model.bin": "4c05943b9c91597e52600e4dbd8ece8388ee804da97a782bd1ea91aef93e2104",
    "config.json": "8f6496adfc930cbfecbe8281112197705c488fab47d34b4829b06d7f478909af",
    "shared_vocabulary.json": "a884fccf9738a2989fbd873757970ab46c4ab9a642d0e0c52ca589bfc6a6e164",
    "source.spm": SPM,
    "target.spm": SPM,
}


def check():
    from tools.translate import verify

    for name, digest in HASHES.items():
        verify(PATH / name, digest)


def prepare():
    from huggingface_hub import hf_hub_download

    for name in HASHES:
        if not (PATH / name).exists():
            hf_hub_download(REPO, name, revision=REV, local_dir=PATH)
    check()
