# `music_composer_agent.py` 使用指南：意境作曲与音乐溯源助手

这是一个把**提示词（Prompt）+ GitHub 本地作曲 MCP（`s2d01/daw-midi-generator-mcp`）+ 本地音乐库 RAG + Streamlit 实时状态展示**串成完整闭环的综合产品原型。

## 1. 准备本地作曲 MCP（只需 2 个依赖）

1. 在 GitHub 打开 [s2d01/daw-midi-generator-mcp](https://github.com/s2d01/daw-midi-generator-mcp)，点击 `Code → Download ZIP` 解压（或用 Git 克隆）。
2. 安装它的两个轻量依赖：`pip install mcp mido`。
3. 记下脚本路径：`/你的路径/daw-midi-generator-mcp/midi_generator_server.py`。
   （如果想零安装体验远端 MIDI MCP，也可以参考 [tubone24/midi-mcp-server](https://github.com/tubone24/midi-mcp-server) 提供的远端地址 `https://midi-mcp-server.tubone24.workers.dev/mcp`。）

## 2. 启动与演示步骤

```bash
streamlit run music_composer_agent.py
```

1. 左侧边栏粘贴 CloseAI Key，填入 `midi_generator_server.py` 路径并点击 **“连接本地 MIDI MCP”**。
2. 在 **“2. 本地 RAG 音乐库配置”** 中选择模式：
   - **纯音频匹配 RAG（默认）**：提前从 [m-a-p/GTZAN](https://huggingface.co/datasets/m-a-p/GTZAN) 下载部分流派 `.wav` 放入 `datasets/gtzan_audio/`，在侧边栏填入该文件夹路径并点击 **“🔨 扫描音频目录并构建 CLAP 本地索引”**，即可用 [laion/clap-htsat-unfused](https://huggingface.co/laion/clap-htsat-unfused) 生成本地音频向量库 `gtzan_clap_audio_index.json`。
   - **音乐史文字版（整书级文本 RAG）**：提前从 Project Gutenberg 下载公版整书 [A Complete History of Music](https://www.gutenberg.org/ebooks/54392)（或放进你自己的 `.txt` / `.pdf`）到 `datasets/`，在侧边栏填入文件路径并点击 **“🔨 切块并构建文本本地索引”**，即可按 `chunk_size=1000, overlap=150` 建本地索引 `music_rag_index.json`。
3. 输入意境（如“江南梅雨，独坐古镇听雨”或“午夜爵士酒吧”）：
   - **步骤 1（共创与结构化档案）**：AI 先摸底乐理熟悉度，通过自然聊天逐步细分收集情绪、意境、环境与乐理参数，侧边栏实时展示 `st.session_state.brief`；未收齐并确认前，代码层门禁会拦截作曲 MCP。
   - **步骤 2（作曲与试听）**：调用本地 MIDI MCP 生成 `.mid`，并用纯 Python 合成可播放的 `.wav` 在聊天框直接 `st.audio` 试听。
   - **步骤 3 → 3.5（纯音频匹配 RAG + 相似片段播放）**：把刚生成的 `.wav` 送入 `CLAP` 算音频向量，去 `GTZAN` 真实音频库按听感相似度召回最像的 2 首真实录音，直接用 `st.audio` 在网页播放。
   - **步骤 4（结合音乐史知识解读）**：将匹配到的真实流派片段 + 音乐史知识交给 AI，按用户的乐理熟悉度科普对比并邀请下一轮修改。

## 3. 具体方法：准备本地数据 & 使用 Hugging Face 音频模型

### 3.1 安装依赖（在 `LLMtools.nosync` 目录执行）

```bash
pip install -r requirements.txt
```

核心新增依赖：`numpy`、`torch`、`transformers`（用于加载 Hugging Face 开源音频模型 `laion/clap-htsat-unfused`）。

### 3.2 下载数据放到 `datasets/` 目录

- **纯音频数据集（GTZAN）**：打开 [m-a-p/GTZAN](https://huggingface.co/datasets/m-a-p/GTZAN/tree/main/genres)，挑选几个流派（如 `classical`、`jazz`、`blues`、`rock`、`pop`）各下载几首 `.wav` 放到 `LLMtools.nosync/datasets/gtzan_audio/<流派名>/` 下；启动后在侧边栏填入该文件夹路径点构建索引即可。
- **整本音乐史图书（文本版）**：打开 [A Complete History of Music](https://www.gutenberg.org/ebooks/54392) 下载 Plain Text UTF-8 保存到 `LLMtools.nosync/datasets/a_complete_history_of_music.txt`（也可直接拖进 `rag_demo.py` 演示整书切块）；启动后在侧边栏填入路径点构建索引即可。

### 3.3 如何使用 Hugging Face 音频模型建索引与做纯音频匹配？

1. **加载模型**（首次运行自动从 Hugging Face 下载并缓存到本地，普通 Mac/Win CPU 可跑）：
   ```python
   from transformers import ClapModel, ClapProcessor
   processor = ClapProcessor.from_pretrained("laion/clap-htsat-unfused")
   model = ClapModel.from_pretrained("laion/clap-htsat-unfused")
   ```
2. **离线建音频向量库**：用 Python 标准库 `wave` + `numpy` 读取每首 `.wav`（重采样到 48kHz）→ 调 `model.get_audio_features(...)` 得到 512 维归一化音频向量 → 存入 `gtzan_clap_audio_index.json`。
3. **在线“以曲搜曲” + 结合音乐史回答**：本地 MIDI MCP 生成 `.mid` 后，程序用纯 Python 合成可播放的 `.wav` → 同样用 `model.get_audio_features(...)` 算音频向量 → 去 `gtzan_clap_audio_index.json` 算余弦相似度召回最像的真实录音并 `st.audio` 播放 → 再把匹配流派与音乐史参考资料交给 AI 输出分级科普解读。

> 如需更专精“旋律与和声结构”的纯音乐音频模型，也可在 Hugging Face 替换为 [m-a-p/MERT-v1-95M](https://huggingface.co/m-a-p/MERT-v1-95M)（768 维音乐预训练向量），或接入更大规模的 [Free Music Archive (FMA)](https://github.com/mdeff/fma) 真实音频库。
