<div align="center">

# 论文英译中 · PaperTranslator

**将英文论文导出为横向双栏 PDF，左边读原文，右边看中文。**

Windows 10 / 11 x64　·　本机离线运行　·　支持批量翻译

[**下载 Windows 便携版（133 MiB）**](https://github.com/WW-cyber-creator/PaperTranslator/releases/download/v1.0.1/PaperTranslator-v1.0.1-Windows-x64.zip)　 · 　[版本说明与校验文件](https://github.com/WW-cyber-creator/PaperTranslator/releases/tag/v1.0.1)　 · 　[反馈问题](https://github.com/WW-cyber-creator/PaperTranslator/issues)

</div>

## 对照阅读

![中英对照示例，左栏为城市树木与气温的英文短文，右栏为程序生成的中文](docs/example.png)

示例使用自编短文，截图来自程序直接导出的 PDF，译文未经人工润色。软件会尝试合并句内换行，并让中文段落与英文原文的位置对应。

## 三步开始翻译

1. 下载上方 Windows 便携版，完整解压到本地文件夹，双击 **论文英译中.exe**。请保留同目录的 `_internal` 文件夹。内含翻译模型，无需安装 Python、注册账号或填写密钥。
2. 首次启动时，**译文目录**为空。点击 **选择保存位置** 选定文件夹，软件会自动记住这个位置，下次打开时直接使用。
3. 点击 **选择PDF**，选中一份或多份英文论文。如果尚未设置目录，或上次的目录已不存在，软件会提示选择保存位置。取消选择不会开始翻译。

![论文英译中主界面，显示译文目录、保存位置、PDF 选择和任务列表](docs/app.png)

| 使用场景 | 软件行为 |
| --- | --- |
| 批量阅读 | 最多同时翻译两份，其他文件排队等待。翻译时可以继续添加文件。 |
| 分目录整理 | 每次更换保存位置都会更新默认目录。已加入队列的论文仍保存到原目录，后续添加的论文使用新目录。 |
| 离线处理 | 在本机提取文字、翻译和生成 PDF。论文内容无需上传。 |
| 专业文献 | 内置 276 条术语，涵盖 14 个学科分组，可用个人词表覆盖。 |

## 哪些 PDF 适合翻译？

优先选择能直接选中并复制英文文字的 PDF。纯扫描件需要先做 OCR。复杂多栏、公式、图表和跨页句子可能出现错位或漏译。核对数据、单位和结论时，请以左侧原文为准。

便携版未做代码签名。若 Windows 提示无法识别发布者，请核实下载来源，并使用 PowerShell 在下载目录运行以下命令，将结果与同版本的 `SHA256SUMS.txt` 比对。

```powershell
Get-FileHash .\PaperTranslator-v1.0.1-Windows-x64.zip -Algorithm SHA256
```

## 扩展学科术语

程序在后台读取 [glossary.txt](glossary.txt)。所有学科共用一份词表，分组注释仅方便维护。按英文短语匹配，忽略大小写，同一起点优先匹配长词。未收录内容由本机模型翻译。程序不会自动判断学科或区分同一短语的不同含义。

个人用词可在资源管理器地址栏输入 %LOCALAPPDATA% 并进入或新建 PaperTranslator 文件夹。在其中创建 UTF-8 编码的 glossary.txt，每行写一条，例如

    # 海洋科学
    ocean acidification = 海洋酸化
    coral bleaching = 珊瑚白化

个人文件优先于旧版 terms.json 和内置词表。保存后，从下一份开始处理的 PDF 起生效。

欢迎通过拉取请求向项目根目录的 glossary.txt 补充通用术语。优先提交含义明确的短语，必要时补充复数形式。多义单词、实验室内部缩写和私人用词建议放入个人词表。

## 从源代码运行

使用 Windows 10/11、64 位 Python 3.12（包含 Tk）和系统黑体 simhei.ttf。在项目根目录打开 PowerShell。

    python -m venv .venv
    .venv\Scripts\python.exe -m pip install -r requirements.txt
    .venv\Scripts\python.exe download_model.py
    .venv\Scripts\pythonw.exe reader.py

下载脚本校验 Argos 英译中 1.9 模型包的 SHA-256。模型来自 https://argos-net.com/v1/translate-en_zh-1_9.argosmodel 。原始 OPUS-MT 模型由 Jörg Tiedemann 和 Santhosh Thottingal 等开发，模型包注明原模型许可为 CC BY 4.0，见下载后的 assets/translate-en_zh-1_9/README.md。使用 CPU 即可运行。可选 NVIDIA 加速需要兼容的 CUDA 运行库。

生成 Windows 应用前请下载模型并运行以下命令。分发时需保留 dist 中完整应用目录，核对 PyMuPDF 等依赖及模型的再分发许可。

    .venv\Scripts\python.exe -m PyInstaller 对页翻译.spec
