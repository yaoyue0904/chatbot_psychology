# `rag_local_demo.py` 使用指南：本地持久化 + 多模态 RAG 知识库

和内存版 `rag_demo.py`（刷新即清空）不同，`rag_local_demo.py` 会把建好的向量索引**持久化保存到本地文件**（默认 `./local_rag_index/index.json`），下次重启直接秒加载；同时采用**模态加载器（Dataset Loader）插件结构**，可以轻松把不同模态的资料（文字、图片、音频，甚至自定义视频/表格）放进同一个知识库里检索。

## 1. 启动方式

完成仓库根目录 [readme.md](../readme.md) 的环境安装并激活虚拟环境后，在终端运行：

```bash
streamlit run rag_local_demo.py
```

## 2. 快速上手步骤

1. 在 `LLMtools` 目录下新建一个 `my_dataset/` 文件夹（或者点一次“扫描并重建本地索引”，程序会自动帮你建好空文件夹）。
2. 往 `my_dataset/` 里放进你想测试的资料——可以混放：
   - 📄 文字：`.pdf`、`.txt`、`.md`
   - 🖼️ 图片：`.png`、`.jpg`、`.jpeg`、`.webp`
   - 🎧 音频：`.mp3`、`.wav`、`.m4a`
3. 在左侧边栏粘贴 CloseAI **API Key**，勾选要扫描的模态，点击 **“扫描并重建本地索引”**。
4. 建完后会在本地生成 `./local_rag_index/index.json`（你可以直接用编辑器打开，亲眼看看向量库里到底存了哪些字段）。
5. 提问！如果命中了图片或音频，展开回答上方的 **“🔍 查看本次检索到的本地资料”** 面板，界面会直接显示**原图**或**音频播放器**。

## 3. 为什么容易换成不同 Modality 的 Dataset？

打开 `rag_local_demo.py` 的 **第 2 部分**，你会看到所有模态都遵循同一份标准结构：

```python
{
    "modality": "text" | "image" | "audio",
    "source": "文件名",
    "location": "第 3 页 / 图片描述 / 音频转写",
    "searchable_text": "用于生成向量的内容",
    "asset_path": "本地原文件路径",
}
```

并在 `DATASET_LOADERS` 字典里统一注册：

- **换资料**：替换 `my_dataset/` 里的文件，点一次“扫描并重建本地索引”（自动覆盖旧索引文件，不会混入旧资料）。
- **加新模态**（例如 CSV 表格或视频抽帧）：照着 `load_image_dataset` 写一个新函数，注册到 `DATASET_LOADERS` 即可，检索和聊天界面无需修改。
- **换原生多模态 Embedding 模型**（例如开源 CLIP 图文模型或本地中文向量模型）：只需替换第 3 部分的 `embed_texts()`，并保持建索引与检索使用同一个模型。

## 4. 和 `rag_demo.py`（内存版）怎么选？

- **快速演示、临时传 1 份 PDF 试效果** → 用 `rag_demo.py`（内存版）。
- **做课程设计项目原型、资料库需要长期保存、或包含图片/音频等多模态素材** → 用 `rag_local_demo.py`（本地持久化版）。
