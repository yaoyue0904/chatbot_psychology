# `rag_demo.py` 使用指南：单文件极简 RAG 问答助手

`rag_demo.py` 是一个**零框架、内存索引版**的极简 RAG Demo（参考 [ItsGaet/rag-in-memory](https://github.com/ItsGaet/rag-in-memory) 的网页上传即建索引思路），完全沿用 `LLMtools` 的同一套环境，不需要额外安装 LangChain、FAISS 或 Chroma。

## 1. 启动方式

完成仓库根目录 [readme.md](../readme.md) 的环境安装并激活虚拟环境后，在终端运行：

```bash
streamlit run rag_demo.py
```

## 2. 使用步骤

1. 在左侧边栏粘贴你的 CloseAI **API Key**。
2. 选择**对话模型**（如 `gpt-4o-mini`）和**Embedding 模型**（默认 `text-embedding-3-small`）。
3. 上传 1 份或多份文档（支持 `.pdf`、`.txt`、`.md`）。
4. 点击 **“建立 / 重建内存索引”**，等待切块与向量化完成。
5. 在底部聊天框提问。每次回答上方都会有一个可展开的 **“🔍 查看本次检索到的参考段落”** 面板，显示命中的文件名、页码、相似度分数和原文内容。

## 3. 代码里的四个核心步骤

打开 `rag_demo.py`，整个 RAG 流程完全透明：

1. **读取与切块（`extract_pages` / `chunk_text`）**：提取每页文字并记录文件名与页码，按 `chunk_size` 和 `chunk_overlap` 切成小段。
2. **向量化并存入内存（`get_embeddings`）**：调用 `client.embeddings.create(...)` 把每块文字变成向量，连同元数据存在 `st.session_state.rag_index`。
3. **余弦相似度检索（`cosine_similarity` / `retrieve_top_k`）**：用**同一个** Embedding 模型把问题变成向量，计算和每个文本块的余弦相似度（越接近 `1.0` 越相关），取出前 `top_k` 段。
4. **增强生成**：把检索到的段落拼进提示词发给大模型，要求它只依据参考资料作答并标明出处；资料里没有时诚实说明不知道。

## 4. 课堂 / 课后可以动手试的实验

- **调 `chunk_size` 和 `chunk_overlap`**：改完后重新点击“建立 / 重建内存索引”，对比块太大和块太小对检索段落完整度的影响。
- **调 `top_k`**：试试给模型 1 段 vs 5 段参考资料，看回答细节有什么变化。
- **切换 Embedding 模型**：试试 `text-embedding-3-small` 和 `text-embedding-3-large`（注意：切换后必须重建索引，保证建索引和检索使用同一个模型）。
- **测试拒答兜底**：问一个文档里根本没有的问题，观察模型是否会诚实回答“资料库里没有找到相关内容”。

## 5. 常见问题

- **提示“没有提取到文字”**：该 PDF 可能是扫描版图片，纯文本提取器读不出来，需要换可复制文字的 PDF 或先做 OCR。
- **刷新页面后索引消失了**：这是内存索引版（数据存在 `st.session_state`），刷新浏览器会清空，重新上传并建索引即可；如果需要长期保存海量文档，可换成 Chroma 等持久化向量数据库。
