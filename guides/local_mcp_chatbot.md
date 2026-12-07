# `local_mcp_chatbot.py` 使用指南：调用本地 MCP 服务器

在 `tool_chatbot.py` 里，我们用过**远端 MCP**（DeepWiki，跑在第三方云端服务器上）。  
而 `local_mcp_chatbot.py` 演示的是**本地 MCP**：MCP 服务器跑在你自己的电脑上，可以直接读取本地文件夹或本地软件，不需要把私有文件上传到云端。

本指南以开源项目 [gorums/music-mcp-server](https://github.com/gorums/music-mcp-server)（本地音乐收藏夹 MCP 服务器）为例。

## 1. 准备工作：下载并安装本地 MCP 服务器

1. 在 GitHub 打开 [gorums/music-mcp-server](https://github.com/gorums/music-mcp-server)，点击 `Code → Download ZIP` 下载解压（或用 Git 克隆到任意本地目录）。
2. 打开终端进入 `music-mcp-server` 目录，安装它自己的依赖：
   ```bash
   pip install -r requirements.txt
   ```
3. 记下两个路径，待会要填到网页侧边栏：
   - **脚本路径**：`/你的路径/music-mcp-server/main.py`
   - **音乐目录（`MUSIC_ROOT_PATH`）**：可以直接先用仓库自带的 `/你的路径/music-mcp-server/test_music_collection`，也可以填你自己的音乐文件夹路径。

## 2. 启动本示例

不需要给 `LLMtools` 额外装新包（脚本使用 Python 标准库通过 `stdio` 与本地 MCP 通信）。回到 `LLMtools` 目录，激活虚拟环境后运行：

```bash
streamlit run local_mcp_chatbot.py
```

## 3. 在网页里连接并测试

在左侧边栏依次填写：
1. **API Key**：粘贴你的 CloseAI Key。
2. **启动命令**：默认自动填当前 Python 路径（也可填 `python3` / `python`）。
3. **MCP 服务器脚本路径**：填入 `music-mcp-server/main.py` 的完整路径。
4. **MUSIC_ROOT_PATH**：填入你的测试音乐文件夹路径。
5. 点击 **“连接本地 MCP”**，看到侧边栏列出工具列表（如 `scan_music_folders`、`get_band_list`、`advanced_search_albums`、`analyze_collection_insights` 等）后，就可以开始提问。

推荐测试问题：
- “帮我扫描一下本地音乐文件夹里有哪些乐队和专辑？”
- “统计一下我的音乐收藏整体情况，有哪些 Live 或 Compilation 专辑？”

聊天回复上方会显示灰色小字，展示 AI 调用了哪个本地 MCP 工具以及拿回了什么结果。

## 4. 怎么换成其他本地 MCP 服务器？

只要是在 GitHub 上找到的标准 Python / Node 本地 stdio MCP 服务器，都可以复用这个页面：
- 修改侧边栏的**启动命令**（如 `python3`、`node`、`uvx`）和**脚本路径**。
- 如果新服务器需要不同的环境变量，在 `local_mcp_chatbot.py` 侧边栏把 `MUSIC_ROOT_PATH` 改成它要求的变量名即可。

## 5. 常见问题

- **点“连接本地 MCP”提示服务器已退出**：先在终端单独运行一次 `python main.py` 确认 `music-mcp-server` 的依赖已装齐且路径没有拼错。
- **找不到音乐文件**：确认 `MUSIC_ROOT_PATH` 填的是绝对路径，并且文件夹里确实有子目录或音频文件。
