"""Install the verified Argos en-zh model files beside the application."""
from pathlib import Path
from urllib.request import urlretrieve
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from hashlib import sha256

URL = "https://argos-net.com/v1/translate-en_zh-1_9.argosmodel"
DIGEST = "433e7c4f034d87fbe2353161e05f18646d7999452f801a4e1f0378522b9850ab"


def install(archive):
    if sha256(archive.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("模型文件校验失败，请核对下载来源与模型版本。")
    with ZipFile(archive) as package:
        for name in ("model/model.bin", "model/config.json", "model/shared_vocabulary.json",
                     "sentencepiece.model", "README.md", "metadata.json"):
            package.extract("translate-en_zh-1_9/" + name, Path(__file__).parent / "assets")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        archive = Path(folder) / "en-zh.zip"
        urlretrieve(URL,archive)
        install(archive)
    print("离线模型已就绪。")
