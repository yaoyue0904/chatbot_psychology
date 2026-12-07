# `simple_chatbot.py` 使用指南：最简多轮对话机器人

这是仓库里最轻量的起点示例：不到 50 行代码，用 Streamlit 和 OpenAI 兼容接口（CloseAI）搭一个能连续多轮聊天的网页机器人。

## 1. 启动方式

完成仓库根目录 [readme.md](../readme.md) 的环境安装并激活虚拟环境后，在终端运行：

```bash
streamlit run simple_chatbot.py
```

浏览器打开后，在左侧边栏粘贴你的 API Key，即可在底部输入框开始聊天。

## 2. 核心原理：多轮对话怎么实现的？

大模型本身不记得上一句聊了什么。`simple_chatbot.py` 用三步实现连续对话：

1. **保存历史**：用 `st.session_state["messages"]` 存下每一条 `user` 和 `assistant` 消息。
2. **整段发给模型**：每次你发新消息时，把完整的 `messages` 列表一起传给 `client.chat.completions.create(model=model_name, messages=...)`。
3. **追加并展示**：把模型返回的内容追加进列表，再渲染到页面上。

## 3. 可以动手改的两处

- **换模型**：修改 `model_name = "gpt-4o-mini"` 为 CloseAI 支持的其他模型。
- **改标题和开场白**：修改 `st.title(...)` 和初始 `messages` 里的欢迎语；也可以在 `messages` 开头加一条 `{"role": "system", "content": "..."}` 给它设定人设。

## 4. 下一步

`simple_chatbot.py` 只会“说”，不会“查资料”或“动手做事”。想给它加上工具能力，继续看 [tool_chatbot.md](tool_chatbot.md)。
