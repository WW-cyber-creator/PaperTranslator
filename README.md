# 论文英译中

Windows 本地应用，选择一个或多个带文字层的英文 PDF，导出左侧原文、右侧中文的横向对照 PDF。最多同时翻译两份，翻译过程中可以继续添加文献。扫描件请先做 OCR。

## 从源代码运行

使用 Windows 10/11、64 位 Python 3.12（包含 Tk）和系统黑体 simhei.ttf。在项目根目录打开 PowerShell。

    python -m venv .venv
    .venv\Scripts\python.exe -m pip install -r requirements.txt
    .venv\Scripts\python.exe download_model.py
    .venv\Scripts\pythonw.exe reader.py

下载脚本校验 Argos 英译中 1.9 模型包的 SHA-256。模型来自 https://argos-net.com/v1/translate-en_zh-1_9.argosmodel 。原始 OPUS-MT 模型由 Jörg Tiedemann 和 Santhosh Thottingal 等开发，模型包注明原模型许可为 CC BY 4.0，见下载后的 assets/translate-en_zh-1_9/README.md。使用 CPU 即可运行。可选 NVIDIA 加速需要兼容的 CUDA 运行库。

生成 Windows 应用前请下载模型并运行以下命令。分发时需保留 dist 中完整应用目录，核对 PyMuPDF 等依赖及模型的再分发许可。

    .venv\Scripts\python.exe -m PyInstaller 对页翻译.spec

## 使用方法

点击「选择PDF」即可开始本地翻译。译文默认保存在 E:\sue\译文，若没有 E:\sue 则使用用户目录下的 Documents\译文。可随时更改，文件按加入队列时的目录保存。公式、图表和跨页断句可能识别不全，请对照左栏核实。

## 扩展学科术语

程序在后台读取 [glossary.txt](glossary.txt)。所有学科共用一份词表，分组注释仅方便维护。按英文短语匹配，忽略大小写，同一起点优先匹配长词。未收录内容由本机模型翻译。程序不会自动判断学科或区分同一短语的不同含义。

个人用词可在资源管理器地址栏输入 %LOCALAPPDATA% 并进入或新建 PaperTranslator 文件夹。在其中创建 UTF-8 编码的 glossary.txt，每行写一条，例如

    # 海洋科学
    ocean acidification = 海洋酸化
    coral bleaching = 珊瑚白化

个人文件优先于旧版 terms.json 和内置词表。保存后，从下一份开始处理的 PDF 起生效。不要在翻译过程中修改正在处理的论文。

欢迎通过拉取请求向项目根目录的 glossary.txt 补充通用术语。优先提交含义明确的短语，必要时补充复数形式。多义单词、实验室内部缩写和私人用词建议放入个人词表。
