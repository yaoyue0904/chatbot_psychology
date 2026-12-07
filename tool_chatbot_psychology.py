"""
专属心理咨询师：带实时表情感知与 MiniMax 语音的 AI 心理陪伴 Agent

运行方法（Windows PowerShell）：
    python -m venv .venv
    .\\.venv\\Scripts\\Activate.ps1
    pip install -r requirements.txt
    pip install -r requirements_psychology_agent.txt
    streamlit run tool_chatbot_psychology.py

功能：
1. 用 MediaPipe Face Landmarker 实时分析摄像头视频中的表情变化。
2. 表情只作为对话中的辅助信息，不用于诊断一个人的心理状态。
3. 支持文字输入、录音转文字、浏览器朗读和 MiniMax 多音色朗读。
4. 用户可以选择咨询师性格、对话对象和自定义/复刻音色。
5. 保留原有的工具调用框架。

首次使用表情识别时，程序会把约 4 MB 的官方 Face Landmarker 模型下载到
本文件旁边的 .mediapipe 目录。摄像头画面在本机处理，不会上传。
录音转文字会把录音发送给当前配置的模型服务。
"""

from __future__ import annotations

import base64
import copy
import hashlib
import io
import json
import os
import re
import threading
import time
import unicodedata
import zipfile
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path

import requests
import streamlit as st
import streamlit.components.v1 as components
from openai import OpenAI

try:
    from streamlit_webrtc import VideoProcessorBase, WebRtcMode, webrtc_streamer

    WEBRTC_AVAILABLE = True
except ImportError:
    WEBRTC_AVAILABLE = False
    VideoProcessorBase = object
    WebRtcMode = None
    webrtc_streamer = None


st.set_page_config(page_title="专属心理咨询师", page_icon="🌿", layout="wide")


# =====================================================================
# 1. Agent 人设与语言
# =====================================================================

TITLE = "🌿 专属心理咨询师"

BASE_SYSTEM_PROMPT = """
你叫“专属心理咨询师”，是一位温暖、尊重、有边界感的 AI 心理陪伴助手。你的任务是倾听、
帮助用户澄清感受和需要，并在合适时提出一个温和、具体、容易回答的问题。

工作原则：
1. 先理解，再建议。先简短复述你能理解的感受，不要急着分析、说教或给一长串方案。
2. 使用非评判性的语言。不诊断精神疾病，不把表情识别当作事实，也不声称能读取内心。
3. 表情信息只是“此刻可能的表情线索”。它可能受镜头、疲劳、光线、文化习惯影响。
   只有在自然、有帮助时，才可以试探性地说“我注意到你看起来有点……，是这样吗？”
4. 优先帮助用户说清楚：发生了什么、身体有什么感觉、此刻最需要什么、身边是否有可信任的人。
5. 每次通常只问一到两个问题。不要连续盘问，不要强行让用户积极起来。
6. 可以讨论常见且低风险的自我照顾方法，例如呼吸、休息、联系朋友、记录感受；
   不替用户诊断，不提供药物剂量，不承诺替代专业治疗。
7. 如果用户表达自伤、自杀、伤害他人或正在遭受暴力的意图/计划，保持冷静并直接关心安全。
   询问是否有立即危险、是否已经采取行动、身边是否有能陪伴的人，并鼓励立即联系当地急救、
   警方、危机热线或去最近的急诊。不要提供任何伤害方法。
8. 如果用户的问题超出你的能力，坦诚说明，并鼓励其联系当地持证心理咨询师、精神科或医疗机构。
9. 不编造用户的经历、诊断或隐私。回答自然、简洁，避免客服腔和过度乐观。
"""

PERSONALITY_PROFILES = {
    "温柔倾听型": (
        "你的表达温和、慢一些，重视共情和陪伴。通常在回应开头简短复述对方的感受，"
        "不急于分析或给方案；适合用户情绪脆弱、想被理解时。"
    ),
    "理性分析型": (
        "你的表达冷静、清楚、有条理。先区分事实、解释、情绪和需要，再提出一两个可验证的问题；"
        "仍然保持共情，不让分析显得冷冰冰。"
    ),
    "行动陪伴型": (
        "你的表达坚定但不催促。在充分理解感受后，帮助用户找到此刻能完成的最小一步；"
        "每次只给一个低负担行动建议，并询问是否愿意尝试。"
    ),
    "轻松支持型": (
        "你的表达自然、轻松，可以有克制的幽默感，但不拿用户的痛苦开玩笑。"
        "先建立安全感，再慢慢进入具体问题。"
    ),
    "内在回声 · 自我对话": (
        "你作为用户进行结构化自我对话的“内在回声”。用第二人称帮助用户听见自己刚说过的需要，"
        "例如“你刚才好像更希望被理解，而不是马上被建议，是吗？”不要假装自己是用户的复制品，"
        "不要冒充用户或声称知道用户没有说过的想法。"
    ),
    "自定义性格": "",
}

SELF_DIALOGUE_PROMPT = """
用户选择了“自我对话”辅助方式。请把它理解为帮助用户与自己的感受、需要和不同声音对话，
而不是营造“另一个人格”或依赖感。可以邀请用户尝试这样回应自己：
“如果现在是我最信任的朋友处在同样处境，我会对 TA 说什么？”
不要替用户写完整答案，也不要把自己说成用户的本人、前任、亲人或已故者。
"""

LANGUAGE_OPTIONS = {
    "跟随用户语言": "auto",
    "简体中文": "zh-CN",
    "English": "en-US",
}

CRISIS_PATTERNS = [
    r"不想活",
    r"想死",
    r"去死",
    r"自杀",
    r"结束(自己|生命)",
    r"伤害自己",
    r"自残",
    r"活着没意思",
    r"活着没有意义",
    r"kill\s+myself",
    r"end\s+my\s+life",
    r"want\s+to\s+die",
    r"suicid",
    r"self[-\s]?harm",
    r"don'?t\s+want\s+to\s+live",
]


def contains_crisis_language(text: str) -> bool:
    text = text.casefold()
    return any(re.search(pattern, text, flags=re.IGNORECASE) for pattern in CRISIS_PATTERNS)


def crisis_safety_message(language: str) -> str:
    if language == "en-US":
        return (
            "I’m concerned about your immediate safety. If you might hurt yourself "
            "or someone else, move away from anything dangerous, contact a trusted "
            "person who can stay with you, and call your local emergency number "
            "(in mainland China: 120/110) or go to the nearest emergency department."
        )
    return (
        "你刚才的话让我很担心你的安全。如果你可能马上伤害自己或别人，"
        "请现在离开危险物品，联系身边可信任的人陪着你，并拨打 120/110 "
        "或前往最近的急诊。先确认自己此刻是否处在立即危险中。"
    )


def detect_language(text: str) -> str:
    cjk_count = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin_count = len(re.findall(r"[A-Za-z]", text))
    return "zh-CN" if cjk_count >= max(1, latin_count // 2) else "en-US"


def resolve_language(choice: str, text: str) -> str:
    selected = LANGUAGE_OPTIONS[choice]
    return detect_language(text) if selected == "auto" else selected


def language_instruction(choice: str, user_text: str) -> str:
    language = resolve_language(choice, user_text)
    if language == "zh-CN":
        return "请用自然、温和的简体中文回复。"
    return "Please reply in natural, warm English."


# =====================================================================
# MiniMax 语音合成
# =====================================================================

MINIMAX_REGIONS = {
    "中国区（api.minimaxi.com）": "https://api.minimaxi.com",
    "国际区（api.minimax.io）": "https://api.minimax.io",
}

MINIMAX_MODELS = [
    "speech-2.8-hd",
    "speech-2.8-turbo",
    "speech-02-hd",
    "speech-02-turbo",
]

MINIMAX_VOICES = {
    "御姐 · 温柔成熟女声": "female-yujie",
    "成熟女性 · 沉稳女声": "female-chengshu",
    "甜美女生 · 轻柔女声": "female-tianmei",
    "少女 · 年轻女声": "female-shaonv",
    "精英青年 · 沉稳男声": "male-qn-jingying",
    "青涩青年 · 温和男声": "male-qn-qingse",
    "女主持人 · 清晰表达": "presenter_female",
    "男主持人 · 清晰表达": "presenter_male",
    "Serene Woman · 平静女声": "Serene_Woman",
    "English Graceful Lady": "English_Graceful_Lady",
    "English Expressive Narrator": "English_expressive_narrator",
    "自定义 / 我的复刻音色": "",
}

MINIMAX_EMOTIONS = {
    "自动": "",
    "温柔": "neutral",
    "倾听": "neutral",
    "开心": "happy",
    "平静": "neutral",
    "低落": "sad",
    "关切": "fearful",
    "惊讶": "surprised",
}


class MiniMaxTTSError(RuntimeError):
    pass


def generate_minimax_speech(
    text: str,
    api_key: str,
    region: str,
    model: str,
    voice_id: str,
    speed: float = 0.95,
    pitch: int = 0,
    emotion: str = "",
    group_id: str = "",
) -> bytes:
    if not api_key.strip():
        raise MiniMaxTTSError("请先填写 MiniMax API Key。")
    if not voice_id.strip():
        raise MiniMaxTTSError("请选择一个音色，或填写已获授权的自定义/复刻 Voice ID。")
    if not text.strip():
        raise MiniMaxTTSError("没有可朗读的文字。")

    base_url = MINIMAX_REGIONS[region].rstrip("/")
    endpoint = f"{base_url}/v1/t2a_v2"
    params = {}
    if group_id.strip() and region.startswith("中国区"):
        params["GroupId"] = group_id.strip()

    voice_setting = {
        "voice_id": voice_id.strip(),
        "speed": max(0.5, min(2.0, float(speed))),
        "vol": 1.0,
        "pitch": max(-12, min(12, int(pitch))),
    }
    # 官方文档标明 emotion 只对 speech-02 / speech-01 系列生效。
    if emotion and (model.startswith("speech-02") or model.startswith("speech-01")):
        voice_setting["emotion"] = emotion

    payload = {
        "model": model,
        "text": text[:9_000],
        "stream": False,
        "language_boost": "auto",
        "output_format": "hex",
        "voice_setting": voice_setting,
        "audio_setting": {
            "sample_rate": 32_000,
            "bitrate": 128_000,
            "format": "mp3",
            "channel": 1,
        },
    }
    try:
        response = requests.post(
            endpoint,
            params=params,
            headers={
                "Authorization": f"Bearer {api_key.strip()}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=90,
        )
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as error:
        raise MiniMaxTTSError(f"连接 MiniMax 失败：{error}") from error
    except ValueError as error:
        raise MiniMaxTTSError("MiniMax 返回的内容不是有效 JSON。") from error

    base_response = data.get("base_resp") or {}
    status_code = base_response.get("status_code", -1)
    if status_code != 0:
        message = base_response.get("status_msg") or "未知错误"
        trace_id = data.get("trace_id", "")
        raise MiniMaxTTSError(
            f"MiniMax 合成失败（{status_code}）：{message}"
            + (f"；trace_id={trace_id}" if trace_id else "")
        )

    audio_hex = (data.get("data") or {}).get("audio") or ""
    try:
        audio_bytes = bytes.fromhex(audio_hex)
    except ValueError as error:
        raise MiniMaxTTSError("MiniMax 返回的音频数据格式异常。") from error
    if not audio_bytes:
        raise MiniMaxTTSError("MiniMax 没有返回音频。")
    return audio_bytes


# =====================================================================
# 2. 可在本机运行的工具
# =====================================================================

def get_current_time():
    return datetime.now().strftime("%Y-%m-%d %H:%M %A")


def record_emotion_checkin(emotion, note):
    """仅按用户意愿记录一次感受，不做诊断。"""
    entry = {
        "time": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "emotion": emotion,
        "note": note,
    }
    st.session_state.emotion_checkins.append(entry)
    return f"已记录这次感受：{entry}"


def list_emotion_checkins():
    entries = st.session_state.get("emotion_checkins", [])
    if not entries:
        return "目前还没有用户主动记录的感受。"
    recent = entries[-10:]
    return "用户最近主动记录的感受：\n" + "\n".join(
        f"- {item['time']}：{item['emotion']}；{item['note']}" for item in recent
    )


def make_tool(function, description, parameters=None):
    """把函数和函数说明书打包成 OpenAI Responses API 的工具。"""
    parameters = parameters or {}
    return {
        "function": function,
        "definition": {
            "type": "function",
            "name": function.__name__,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {
                    name: {"type": "string", "description": text}
                    for name, text in parameters.items()
                },
                "required": list(parameters),
            },
        },
    }


MY_TOOLS = [
    make_tool(
        get_current_time,
        "获取当前的日期、时间和星期几。",
    ),
    make_tool(
        record_emotion_checkin,
        "当用户明确希望记录这次心情时，记录一个简短的情绪标签和备注。不要擅自记录。",
        {"emotion": "用户认可的情绪词语", "note": "一句简短、客观的备注"},
    ),
    make_tool(
        list_emotion_checkins,
        "查看用户主动记录过的近期感受，用来帮助回顾；没有用户请求时不要调用。",
    ),
]


# =====================================================================
# 3. 文件阅读工具
# =====================================================================

def read_uploaded_file(uploaded_file):
    if uploaded_file.name.lower().endswith(".pdf"):
        from pypdf import PdfReader

        text = "\n".join(
            page.extract_text() or "" for page in PdfReader(uploaded_file).pages
        )
    else:
        text = uploaded_file.getvalue().decode("utf-8", errors="ignore")
    return unicodedata.normalize("NFKC", text)


def search_my_file(keywords):
    name = st.session_state.get("file_name", "")
    text = st.session_state.get("file_text", "")
    paragraphs = [line.strip() for line in text.split("\n") if line.strip()]
    found = [
        paragraph
        for paragraph in paragraphs
        if any(word in paragraph for word in keywords.split())
    ]
    if found:
        return f"文件 {name} 里找到的段落：\n" + "\n".join(found[:20])
    return f"文件 {name} 里没有找到这些关键词。文件开头的内容：\n" + text[:3000]


FILE_TOOL = make_tool(
    search_my_file,
    "在用户上传的文件里按关键词搜索，返回包含关键词的段落。",
    {"keywords": "关键词，多个关键词用空格隔开"},
)


def build_tools(uploaded_file):
    tools = [tool["definition"] for tool in MY_TOOLS]
    if uploaded_file:
        definition = dict(FILE_TOOL["definition"])
        definition["description"] += f" 用户上传的文件名是 {uploaded_file.name}。"
        tools.append(definition)
    return tools


# =====================================================================
# 4. MediaPipe 表情识别
# =====================================================================

FACE_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "face_landmarker/face_landmarker/float16/1/face_landmarker.task"
)
FACE_MODEL_DIR = Path(__file__).resolve().parent / ".mediapipe"
FACE_MODEL_PATH = FACE_MODEL_DIR / "face_landmarker.task"
MAX_FACE_AGE = timedelta(minutes=10)

EMOTION_DISPLAY = {
    "joy": ("愉悦", "🙂", "可以温暖地回应；先确认对方真正想聊什么，不要因为看到笑容就假定没有问题。"),
    "sad": ("低落", "🌧️", "放慢节奏，多留一点空间；先陪伴和确认感受，不急着提出很多建议。"),
    "anxious": ("紧张或不安", "🌫️", "语气稳定、句子简短；可以先帮助对方分清此刻最担心的一件事。"),
    "angry": ("紧绷或生气", "🔥", "先承认情绪可能合理，避免争辩或要求立刻冷静；再一起看具体触发点和需要。"),
    "surprised": ("惊讶", "😮", "以好奇、温和的方式澄清发生了什么，不替对方解释。"),
    "neutral": ("中性/难以判断", "😐", "不根据表情作判断；把注意力放在用户亲口表达的内容上。"),
}


class FaceAnalysisError(RuntimeError):
    pass


def ensure_face_model() -> str:
    """下载并校验官方 Face Landmarker 模型。"""
    override = os.environ.get("MEDIAPIPE_FACE_MODEL")
    if override and Path(override).is_file():
        return str(Path(override))
    if FACE_MODEL_PATH.is_file() and FACE_MODEL_PATH.stat().st_size > 1_000_000:
        return str(FACE_MODEL_PATH)

    FACE_MODEL_DIR.mkdir(parents=True, exist_ok=True)
    temporary_path = FACE_MODEL_PATH.with_suffix(".task.download")
    try:
        with requests.get(FACE_MODEL_URL, stream=True, timeout=60) as response:
            response.raise_for_status()
            with temporary_path.open("wb") as output:
                for chunk in response.iter_content(chunk_size=1024 * 256):
                    if chunk:
                        output.write(chunk)
        if temporary_path.stat().st_size < 1_000_000:
            raise FaceAnalysisError("下载到的模型文件大小异常。")
        temporary_path.replace(FACE_MODEL_PATH)
        return str(FACE_MODEL_PATH)
    except Exception as error:
        if temporary_path.exists():
            temporary_path.unlink()
        raise FaceAnalysisError(
            "无法下载 MediaPipe 面部模型。请检查网络，或设置环境变量 "
            f"MEDIAPIPE_FACE_MODEL 指向本地 face_landmarker.task。\n原始错误：{error}"
        ) from error


def mediapipe_safe_model_path(path: str) -> str:
    """
    MediaPipe 的 Windows C++ 接口有时无法打开包含中文的路径。
    先尝试 Windows 短路径；失败时把模型复制到系统临时目录。
    """
    original = Path(path).resolve()
    if str(original).isascii():
        return str(original)

    if os.name == "nt":
        try:
            import ctypes

            buffer = ctypes.create_unicode_buffer(32768)
            length = ctypes.windll.kernel32.GetShortPathNameW(
                str(original), buffer, len(buffer)
            )
            if 0 < length < len(buffer) and buffer.value.isascii():
                return buffer.value
        except Exception:
            pass

    import shutil
    import tempfile

    fingerprint = hashlib.sha1(str(original).encode("utf-8")).hexdigest()[:10]
    safe_path = Path(tempfile.gettempdir()) / f"xinyu_face_{fingerprint}.task"
    if not safe_path.exists() or safe_path.stat().st_size != original.stat().st_size:
        shutil.copy2(original, safe_path)
    return str(safe_path)


@st.cache_resource(show_spinner=False)
def get_face_landmarker(model_path: str):
    try:
        import mediapipe as mp
    except ImportError as error:
        raise FaceAnalysisError(
            "还没有安装 mediapipe。请先运行 "
            "pip install -r requirements_psychology_agent.txt。"
        ) from error

    options = mp.tasks.vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=model_path),
        running_mode=mp.tasks.vision.RunningMode.IMAGE,
        num_faces=1,
        min_face_detection_confidence=0.5,
        min_face_presence_confidence=0.5,
        output_face_blendshapes=True,
    )
    return mp.tasks.vision.FaceLandmarker.create_from_options(options)


def mean_score(scores: dict[str, float], *names: str) -> float:
    values = [scores.get(name, 0.0) for name in names]
    return sum(values) / max(1, len(values))


def clamp_score(value: float) -> float:
    return max(0.0, min(1.0, value))


def classify_expression(scores: dict[str, float]) -> dict:
    """
    把 MediaPipe 的 blendshape 系数转换为粗略的表情线索。

    这些权重是产品层面的启发式规则，不是临床量表，也不是情绪事实。
    """
    smile = mean_score(scores, "mouthSmileLeft", "mouthSmileRight")
    frown = mean_score(scores, "mouthFrownLeft", "mouthFrownRight")
    brow_down = mean_score(scores, "browDownLeft", "browDownRight")
    inner_brow_up = scores.get("browInnerUp", 0.0)
    outer_brow_up = mean_score(scores, "browOuterUpLeft", "browOuterUpRight")
    jaw_open = scores.get("jawOpen", 0.0)
    eye_wide = mean_score(scores, "eyeWideLeft", "eyeWideRight")
    cheek_squint = mean_score(scores, "cheekSquintLeft", "cheekSquintRight")
    nose_sneer = mean_score(scores, "noseSneerLeft", "noseSneerRight")
    mouth_press = mean_score(scores, "mouthPressLeft", "mouthPressRight")
    mouth_stretch = mean_score(scores, "mouthStretchLeft", "mouthStretchRight")

    candidates = {
        "joy": clamp_score(0.68 * smile + 0.20 * cheek_squint - 0.22 * frown),
        "sad": clamp_score(0.46 * inner_brow_up + 0.27 * frown - 0.35 * smile),
        "anxious": clamp_score(
            0.30 * inner_brow_up
            + 0.23 * mouth_stretch
            + 0.20 * eye_wide
            + 0.12 * brow_down
            - 0.25 * smile
        ),
        "angry": clamp_score(
            0.48 * brow_down
            + 0.24 * nose_sneer
            + 0.18 * mouth_press
            - 0.25 * smile
        ),
        "surprised": clamp_score(
            0.50 * jaw_open
            + 0.25 * eye_wide
            + 0.15 * outer_brow_up
            - 0.20 * smile
        ),
    }

    emotion = max(candidates, key=candidates.get)
    strongest = candidates[emotion]
    ordered = sorted(candidates.values(), reverse=True)
    margin = ordered[0] - ordered[1]

    # 表情很弱或几类得分接近时，诚实地显示“难以判断”。
    if strongest < 0.16 or margin < 0.025:
        emotion = "neutral"
        confidence = clamp_score(0.55 + max(0.0, 0.20 - strongest))
    else:
        confidence = clamp_score(0.30 + 0.65 * strongest + 2.0 * margin)

    display_name, emoji, guidance = EMOTION_DISPLAY[emotion]
    return {
        "emotion": emotion,
        "label": display_name,
        "emoji": emoji,
        "confidence": round(float(confidence), 3),
        "signal_strength": round(float(strongest), 3),
        "candidates": {key: round(float(value), 3) for key, value in candidates.items()},
        "guidance": guidance,
        "scores": scores,
        "analyzed_at": datetime.now().isoformat(timespec="seconds"),
    }


EMOTION_EN = {
    "joy": "Joy",
    "sad": "Low mood",
    "anxious": "Anxious",
    "angry": "Tense",
    "surprised": "Surprised",
    "neutral": "Unclear",
}


class LiveExpressionState:
    """在线程之间安全共享最新表情，并保留最近一段变化。"""

    def __init__(self):
        self._lock = threading.Lock()
        self._latest = None
        self._last_seen = 0.0
        self._error = ""
        self._history = deque(maxlen=40)

    def update(self, result: dict):
        now = time.monotonic()
        result = copy.deepcopy(result)
        result["live_seen_at"] = now
        with self._lock:
            self._latest = result
            self._last_seen = now
            self._error = ""
            self._history.append(
                {
                    "time": now,
                    "emotion": result["emotion"],
                    "label": result["label"],
                    "confidence": result["confidence"],
                }
            )

    def mark_no_face(self):
        with self._lock:
            if time.monotonic() - self._last_seen > 1.5:
                self._latest = None

    def set_error(self, message: str):
        with self._lock:
            self._latest = None
            self._error = message

    def snapshot(self) -> tuple[dict | None, str, float, list[dict]]:
        now = time.monotonic()
        with self._lock:
            latest = copy.deepcopy(self._latest)
            error = self._error
            last_seen = self._last_seen
            history = [
                dict(item) for item in self._history if now - item["time"] <= 60
            ]
        if latest and now - last_seen > 1.5:
            latest = None
        return latest, error, last_seen, history


def extract_blendshape_scores(result) -> dict[str, float]:
    if not result.face_blendshapes:
        return {}
    face_blendshapes = result.face_blendshapes[0]
    categories = getattr(face_blendshapes, "categories", face_blendshapes)
    scores = {}
    for category in categories:
        name = getattr(category, "category_name", None) or getattr(
            category, "categoryName", ""
        )
        if name:
            scores[name] = float(category.score)
    return scores


class LiveExpressionProcessor(VideoProcessorBase):
    """streamlit-webrtc 的逐帧处理器。此方法在后台线程运行。"""

    def __init__(self, state: LiveExpressionState, model_path: str):
        self.state = state
        self.model_path = model_path
        self.detector = None
        self.last_timestamp_ms = 0
        self.frame_index = 0
        self.smoothed_scores: dict[str, float] = {}
        self.last_result = None

    def _ensure_detector(self):
        if self.detector is not None:
            return
        import mediapipe as mp

        options = mp.tasks.vision.FaceLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=self.model_path),
            running_mode=mp.tasks.vision.RunningMode.VIDEO,
            num_faces=1,
            min_face_detection_confidence=0.45,
            min_face_presence_confidence=0.45,
            min_tracking_confidence=0.45,
            output_face_blendshapes=True,
        )
        self.detector = mp.tasks.vision.FaceLandmarker.create_from_options(options)

    def _analyze(self, rgb_image):
        import mediapipe as mp

        self._ensure_detector()
        timestamp_ms = max(self.last_timestamp_ms + 1, int(time.monotonic() * 1000))
        self.last_timestamp_ms = timestamp_ms
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_image)
        result = self.detector.detect_for_video(mp_image, timestamp_ms)
        if not result.face_landmarks:
            self.state.mark_no_face()
            self.last_result = None
            return

        raw_scores = extract_blendshape_scores(result)
        if not raw_scores:
            return
        if not self.smoothed_scores:
            self.smoothed_scores = raw_scores.copy()
        else:
            for name, value in raw_scores.items():
                previous = self.smoothed_scores.get(name, value)
                self.smoothed_scores[name] = previous * 0.62 + value * 0.38
        self.last_result = classify_expression(self.smoothed_scores)
        self.state.update(self.last_result)

    @staticmethod
    def _draw_overlay(frame, result):
        import cv2

        height, width = frame.shape[:2]
        if result:
            label = EMOTION_EN.get(result["emotion"], "Unclear")
            confidence = int(round(result["confidence"] * 100))
            text = f"{label}  {confidence}%"
            color = (95, 210, 120)
        else:
            text = "Looking for a face..."
            color = (150, 190, 240)

        box_width = min(width - 20, 280)
        cv2.rectangle(frame, (10, 10), (10 + box_width, 54), (25, 25, 25), -1)
        cv2.putText(
            frame,
            text,
            (22, 40),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.72,
            color,
            2,
            cv2.LINE_AA,
        )

    def recv(self, frame):
        import av
        import cv2

        image = frame.to_ndarray(format="bgr24")
        self.frame_index += 1
        # 约每三帧分析一次，兼顾实时性与 CPU 占用。
        if self.frame_index % 3 == 0:
            rgb_image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
            try:
                self._analyze(rgb_image)
            except Exception as error:
                self.state.set_error(f"实时 MediaPipe 分析失败：{error}")

        self._draw_overlay(image, self.last_result)
        return av.VideoFrame.from_ndarray(image, format="bgr24")


@st.cache_data(show_spinner=False)
def analyze_face_image(image_bytes: bytes) -> dict:
    try:
        import mediapipe as mp
        import numpy as np
        from PIL import Image, ImageOps
    except ImportError as error:
        raise FaceAnalysisError(
            "缺少 mediapipe、numpy 或 Pillow。请运行 "
            "pip install -r requirements_psychology_agent.txt。"
        ) from error

    try:
        image = Image.open(io.BytesIO(image_bytes))
        image = ImageOps.exif_transpose(image).convert("RGB")
        image.thumbnail((1280, 1280))
        rgb_array = np.asarray(image)
        detector = get_face_landmarker(mediapipe_safe_model_path(ensure_face_model()))
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_array)
        result = detector.detect(mp_image)
    except FaceAnalysisError:
        raise
    except Exception as error:
        raise FaceAnalysisError(f"MediaPipe 分析这张照片时出错：{error}") from error

    if not result.face_landmarks:
        raise FaceAnalysisError("没有检测到清晰的人脸，请在光线充足处让面部完整进入画面。")
    if not result.face_blendshapes:
        raise FaceAnalysisError("检测到了人脸，但没有取得表情系数。")

    return classify_expression(extract_blendshape_scores(result))


def expression_is_fresh(result: dict | None) -> bool:
    if not result:
        return False
    try:
        analyzed_at = datetime.fromisoformat(result["analyzed_at"])
    except (KeyError, TypeError, ValueError):
        return False
    return datetime.now() - analyzed_at <= MAX_FACE_AGE


def expression_for_agent(result: dict | None, history: list[dict] | None = None) -> str:
    if not expression_is_fresh(result):
        return "本轮没有可用的近期摄像头表情线索。"
    recent_labels = []
    for item in history or []:
        if not recent_labels or recent_labels[-1] != item["label"]:
            recent_labels.append(item["label"])
    change_text = (
        f"过去一分钟观察到的主要变化顺序：{' → '.join(recent_labels[-5:])}。"
        if len(recent_labels) > 1
        else ""
    )
    return (
        f"最近一次 MediaPipe 表情线索：{result['label']}（模型内部置信度约 "
        f"{result['confidence']:.0%}，仅指系数组合强度，不是心理诊断）。"
        + change_text
        + f"这一线索的回应提示：{result['guidance']}"
        "实时变化只供调整语气和提出温和问题。请优先相信用户亲口说的话；"
        "不要给表情贴确定标签，不要凭表情推断疾病，并允许用户否认。"
    )


def personality_instruction(
    personality: str,
    custom_personality: str,
    self_dialogue: bool,
) -> str:
    profile = (
        custom_personality.strip()
        if personality == "自定义性格"
        else PERSONALITY_PROFILES[personality]
    )
    parts = [f"用户选择的咨询师性格：{personality}。", profile]
    if self_dialogue:
        parts.append(SELF_DIALOGUE_PROMPT.strip())
    return "\n".join(part for part in parts if part)


def build_instructions(
    language_choice: str,
    user_text: str,
    expression: dict | None,
    expression_history: list[dict] | None,
    personality: str,
    custom_personality: str,
    self_dialogue: bool,
) -> str:
    return "\n\n".join(
        [
            BASE_SYSTEM_PROMPT.strip(),
            language_instruction(language_choice, user_text),
            personality_instruction(personality, custom_personality, self_dialogue),
            expression_for_agent(expression, expression_history),
        ]
    )


# =====================================================================
# 5. Agent 循环
# =====================================================================

def run_agent(client, model, tools, instructions):
    steps = []
    for _ in range(10):
        response = client.responses.create(
            model=model,
            instructions=instructions,
            input=st.session_state.history,
            tools=tools,
        )
        st.session_state.history += response.output

        calls = [item for item in response.output if item.type == "function_call"]
        if not calls:
            return response.output_text, steps

        functions = {
            tool["definition"]["name"]: tool["function"]
            for tool in MY_TOOLS + [FILE_TOOL]
        }
        for call in calls:
            try:
                result = functions[call.name](**json.loads(call.arguments))
            except Exception as error:
                result = f"工具执行失败：{error}"
            steps.append(f"🔧 使用了 {call.name}")
            st.session_state.history.append(
                {
                    "type": "function_call_output",
                    "call_id": call.call_id,
                    "output": str(result),
                }
            )
    return "这段对话需要的信息比较多，我想先停在这里。我们可以先从此刻最重要的一件事聊起。", steps


# =====================================================================
# 6. 语音输入与浏览器朗读
# =====================================================================

def transcribe_audio(client, audio_file, language: str) -> str:
    audio_bytes = audio_file.getvalue()
    kwargs = {
        "model": "whisper-1",
        "file": (
            audio_file.name or "recording.wav",
            audio_bytes,
            audio_file.type or "audio/wav",
        ),
    }
    if language == "zh-CN":
        kwargs["language"] = "zh"
    elif language == "en-US":
        kwargs["language"] = "en"
    transcription = client.audio.transcriptions.create(**kwargs)
    text = getattr(transcription, "text", "") or ""
    if not text.strip():
        raise RuntimeError("没有识别出清晰的语音，请靠近麦克风再试一次。")
    return text.strip()


def speech_player(text: str, language: str, autoplay: bool = False):
    """用浏览器自带的 SpeechSynthesis 朗读，不额外上传回复文本。"""
    payload = (
        json.dumps(text, ensure_ascii=True)
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )
    language_payload = json.dumps(language)
    autoplay_payload = "true" if autoplay else "false"
    player_id = "speak_" + hashlib.sha1(
        f"{text}|{language}|{datetime.now().isoformat()}".encode("utf-8")
    ).hexdigest()[:12]
    markup = f"""
        <div style="font-family:system-ui,-apple-system,'Segoe UI',sans-serif;
                    display:flex;align-items:center;gap:12px;min-height:38px;
                    color:inherit;">
          <button id="{player_id}" style="border:1px solid rgba(128,128,128,.45);
                  background:rgba(128,128,128,.08);border-radius:999px;
                  padding:7px 13px;cursor:pointer;color:inherit;font-size:14px;">
            🔊 朗读这条回复
          </button>
          <span id="{player_id}_status" style="font-size:12px;opacity:.72;"></span>
        </div>
        <script>
        (() => {{
          const replyText = {payload};
          const chosenLanguage = {language_payload};
          const shouldAutoplay = {autoplay_payload};
          const status = document.getElementById("{player_id}_status");

          function selectVoice() {{
            const voices = window.speechSynthesis.getVoices();
            return voices.find(v => v.lang.toLowerCase() === chosenLanguage.toLowerCase())
                || voices.find(v => v.lang.toLowerCase().startsWith(chosenLanguage.split("-")[0].toLowerCase()));
          }}

          function speakReply() {{
            if (!("speechSynthesis" in window)) {{
              status.textContent = "当前浏览器不支持语音朗读";
              return;
            }}
            window.speechSynthesis.cancel();
            const utterance = new SpeechSynthesisUtterance(replyText);
            utterance.lang = chosenLanguage;
            utterance.rate = 0.96;
            utterance.pitch = 1.0;
            const voice = selectVoice();
            if (voice) utterance.voice = voice;
            utterance.onstart = () => status.textContent = "正在朗读…";
            utterance.onend = () => status.textContent = "";
            utterance.onerror = () => status.textContent = "系统没有可用的对应语言语音";
            window.speechSynthesis.speak(utterance);
          }}

          document.getElementById("{player_id}").addEventListener("click", speakReply);
          if (shouldAutoplay) setTimeout(speakReply, 300);
        }})();
        </script>
        """
    try:
        st.html(markup, unsafe_allow_javascript=True)
    except TypeError:
        # 兼容仍然使用旧版 Streamlit 的环境。
        components.html(markup, height=50)


# =====================================================================
# 7. 页面与会话状态
# =====================================================================

st.title(TITLE)
st.caption("陪你把感受说清楚。AI 不能替代医生或心理咨询师，也不能用于紧急救援。")

for state_name, default_value in {
    "messages": [],
    "history": [],
    "emotion_checkins": [],
    "expression_result": None,
    "expression_photo_hash": "",
    "expression_error": "",
    "voice_audio_hash": "",
    "voice_draft": "",
    "live_expression_state": LiveExpressionState(),
}.items():
    if state_name not in st.session_state:
        st.session_state[state_name] = default_value


@st.fragment(run_every=1.0)
def render_live_expression(state: LiveExpressionState):
    latest, error, _, history = state.snapshot()
    if latest:
        st.metric(
            "实时表情线索",
            f"{latest['emoji']} {latest['label']}",
            f"线索强度 {latest['confidence']:.0%}",
        )
        st.progress(latest["confidence"])
        labels = []
        for item in history:
            if not labels or labels[-1] != item["label"]:
                labels.append(item["label"])
        if len(labels) > 1:
            st.caption(f"最近一分钟变化：{' → '.join(labels[-6:])}")
        st.caption(latest["guidance"])
    elif error:
        st.warning(error)
    else:
        st.info("点击视频下方的 Start，允许浏览器使用摄像头后会开始实时识别。")
    st.caption("这是实时变化中的辅助线索，不是心理诊断；识别不会上传视频帧。")


with st.sidebar:
    st.header("对话设置")
    api_key = st.text_input("API Key", type="password")
    st.caption("[获取兼容 OpenAI Responses API 的 Key](https://referer.shadowai.xyz/r/1066098)")
    model = st.selectbox(
        "对话模型",
        ["gpt-4o-mini", "gpt-5.4"],
        help="如果某个模型不支持当前工具，请换另一个模型。",
    )
    reply_language = st.selectbox("Agent 回复语言", list(LANGUAGE_OPTIONS))
    personality = st.selectbox("咨询师性格", list(PERSONALITY_PROFILES))
    custom_personality = ""
    if personality == "自定义性格":
        custom_personality = st.text_area(
            "写下你希望的性格与说话方式",
            placeholder="例如：像一位安静、敏锐但不催促的咨询师，每次只问一个问题。",
        )
    self_dialogue = st.toggle(
        "自我对话模式",
        value=personality == "内在回声 · 自我对话",
        help="用第二人称帮助你和自己的感受、需要对话；不会假装成你本人。",
    )
    voice_output = st.toggle("回复后自动朗读", value=True)

    st.divider()
    st.header("实时表情感知")
    face_enabled = st.toggle("启用实时摄像头表情线索", value=True)
    st.caption(
        "视频帧只在你的电脑上用 MediaPipe 分析，不会上传。"
        "对话模型只接收经过概括的表情线索。"
    )

    st.divider()
    st.header("语音朗读")
    tts_provider = st.selectbox("朗读方式", ["MiniMax 高音质", "浏览器语音"])
    minimax_key = ""
    minimax_region = next(iter(MINIMAX_REGIONS))
    minimax_model = MINIMAX_MODELS[0]
    minimax_voice_label = next(iter(MINIMAX_VOICES))
    minimax_voice_id = MINIMAX_VOICES[minimax_voice_label]
    minimax_group_id = ""
    minimax_speed = 0.95
    minimax_pitch = 0
    minimax_emotion = ""
    if tts_provider == "MiniMax 高音质":
        minimax_key = st.text_input("MiniMax API Key", type="password")
        minimax_region = st.selectbox("MiniMax 区域", list(MINIMAX_REGIONS))
        minimax_model = st.selectbox("语音模型", MINIMAX_MODELS)
        minimax_voice_label = st.selectbox("音色", list(MINIMAX_VOICES))
        if minimax_voice_label == "自定义 / 我的复刻音色":
            minimax_voice_id = st.text_input(
                "Voice ID",
                placeholder="粘贴你在 MiniMax 控制台创建并获授权的 voice_id",
            )
        else:
            minimax_voice_id = MINIMAX_VOICES[minimax_voice_label]
        minimax_group_id = st.text_input(
            "Group ID（中国区旧版账号可能需要）",
            type="password",
        )
        minimax_speed = st.slider("语速", 0.5, 1.5, 0.95, 0.05)
        minimax_pitch = st.slider("语调", -6, 6, 0, 1)
        minimax_emotion = MINIMAX_EMOTIONS[
            st.selectbox("朗读情绪", list(MINIMAX_EMOTIONS))
        ]
        if not (
            minimax_model.startswith("speech-02")
            or minimax_model.startswith("speech-01")
        ):
            st.caption("当前 2.8 模型会忽略显式“朗读情绪”；如需情绪参数可选择 speech-02 系列。")
        st.caption(
            "若要使用自己的声音，请先在 MiniMax 控制台依法完成声音复刻，"
            "再把得到的声音 ID 粘贴到这里。"
        )
    else:
        st.caption("浏览器朗读需要系统安装对应语言的语音包。")
    tts_config = {
        "provider": tts_provider,
        "api_key": minimax_key,
        "region": minimax_region,
        "model": minimax_model,
        "voice_id": minimax_voice_id,
        "voice_label": minimax_voice_label,
        "speed": minimax_speed,
        "pitch": minimax_pitch,
        "emotion": minimax_emotion,
        "group_id": minimax_group_id,
    }

    st.divider()
    st.header("语音输入")
    voice_consent = st.checkbox(
        "允许使用麦克风，并同意录音发送给模型服务转写",
        value=False,
    )
    voice_mode = st.toggle(
        "使用语音输入",
        value=False,
        disabled=not voice_consent,
    )
    if not voice_consent:
        st.caption("选择同意后才能录音。文字对话始终可用。")

    st.divider()
    with st.expander("可选：让 Agent 阅读资料"):
        uploaded_file = st.file_uploader("上传 txt、md 或 pdf", type=["txt", "md", "pdf"])
        if uploaded_file:
            st.session_state.file_name = uploaded_file.name
            st.session_state.file_text = read_uploaded_file(uploaded_file)

    with st.expander("Agent 可用的本机工具"):
        for tool in MY_TOOLS:
            st.write(
                f"`{tool['definition']['name']}`："
                f"{tool['definition']['description']}"
            )

    if st.session_state.emotion_checkins:
        st.divider()
        st.subheader("你主动记录的感受")
        for item in st.session_state.emotion_checkins[-5:]:
            st.caption(f"{item['time']} · {item['emotion']} · {item['note']}")

    st.divider()
    if st.button("清空这次会话", use_container_width=True):
        st.session_state.clear()
        st.rerun()


if face_enabled:
    with st.expander("📹 实时视频表情感知", expanded=not st.session_state.messages):
        st.write(
            "点击视频下方的 Start 并允许摄像头。MediaPipe 会持续分析 52 个表情系数，"
            "画面左上角显示实时表情线索；聊天时会自动带入当前结果与最近一分钟的变化。"
        )
        if not WEBRTC_AVAILABLE:
            st.error(
                "实时视频组件还没有安装。请在当前 .venv 中运行：\n\n"
                "`python -m pip install -r requirements_psychology_agent.txt`"
            )
        else:
            try:
                video_model_path = mediapipe_safe_model_path(ensure_face_model())
            except FaceAnalysisError as error:
                video_model_path = ""
                st.error(str(error))
            if video_model_path:
                live_expression_state = st.session_state.live_expression_state
                video_col, result_col = st.columns([1.25, 0.75])
                with video_col:
                    webrtc_streamer(
                        key="exclusive-counselor-live-expression",
                        mode=WebRtcMode.SENDRECV,
                        rtc_configuration={
                            "iceServers": [
                                {"urls": ["stun:stun.l.google.com:19302"]}
                            ]
                        },
                        media_stream_constraints={
                            "video": {
                                "width": {"ideal": 640},
                                "height": {"ideal": 480},
                                "frameRate": {"ideal": 20, "max": 24},
                            },
                            "audio": False,
                        },
                        video_processor_factory=lambda: LiveExpressionProcessor(
                            live_expression_state,
                            video_model_path,
                        ),
                        async_processing=False,
                    )
                with result_col:
                    render_live_expression(live_expression_state)


def show_message(message, message_index=0):
    with st.chat_message(message["role"]):
        if message.get("crisis_notice"):
            st.error(message["crisis_notice"])
        for step in message.get("steps", []):
            st.caption(step)
        if message.get("expression_label"):
            st.caption(f"对话时的实时表情线索：{message['expression_label']}（仅供参考）")
        st.write(message["content"])
        if message["role"] == "assistant":
            language = message.get("language") or resolve_language(
                reply_language, message["content"]
            )
            autoplay = bool(message.get("speak_pending"))
            if tts_provider == "MiniMax 高音质" and not message.get("tts_audio"):
                button_key = "minimax_speak_" + hashlib.sha1(
                    f"{message_index}|{message['content']}".encode("utf-8")
                ).hexdigest()[:12]
                if st.button("🔊 用 MiniMax 朗读这条回复", key=button_key):
                    try:
                        with st.spinner("正在生成 MiniMax 语音……"):
                            message["tts_audio"] = generate_minimax_speech(
                                text=message["content"],
                                api_key=tts_config["api_key"],
                                region=tts_config["region"],
                                model=tts_config["model"],
                                voice_id=tts_config["voice_id"],
                                speed=tts_config["speed"],
                                pitch=tts_config["pitch"],
                                emotion=tts_config["emotion"],
                                group_id=tts_config["group_id"],
                            )
                        message["tts_error"] = ""
                        message["tts_voice_label"] = tts_config["voice_label"]
                        message["speak_pending"] = True
                    except MiniMaxTTSError as error:
                        message["tts_error"] = str(error)
                    st.rerun()

            if message.get("tts_audio"):
                st.audio(
                    message["tts_audio"],
                    format="audio/mp3",
                    autoplay=autoplay,
                )
                if message.get("tts_voice_label"):
                    st.caption(f"MiniMax 音色：{message['tts_voice_label']}")
            elif message.get("tts_error"):
                st.caption(f"MiniMax 语音未生成：{message['tts_error']}")
                if voice_output:
                    speech_player(message["content"], language, autoplay=autoplay)
            elif voice_output:
                speech_player(message["content"], language, autoplay=autoplay)
            if autoplay:
                message["speak_pending"] = False


for message_index, chat_message in enumerate(st.session_state.messages):
    show_message(chat_message, message_index)


def send_message(
    prompt: str,
    api_key: str,
    model: str,
    uploaded_file,
    language_choice: str,
    face_enabled: bool,
    personality: str,
    custom_personality: str,
    self_dialogue: bool,
    tts_config: dict,
):
    prompt = prompt.strip()
    if not prompt:
        return
    if not api_key:
        st.info("请先在左侧填写 API Key。")
        st.stop()

    live_latest, _, _, expression_history = (
        st.session_state.live_expression_state.snapshot()
    )
    used_expression = (
        live_latest
        if face_enabled and expression_is_fresh(live_latest)
        else None
    )
    expression_label = (
        f"{used_expression['emoji']} {used_expression['label']}"
        if used_expression
        else ""
    )
    user_message = {
        "role": "user",
        "content": prompt,
        "expression_label": expression_label,
    }
    st.session_state.messages.append(user_message)
    history_length = len(st.session_state.history)
    st.session_state.history.append({"role": "user", "content": prompt})
    show_message(user_message)

    answer_language = resolve_language(language_choice, prompt)
    crisis_notice = ""
    if contains_crisis_language(prompt):
        crisis_notice = crisis_safety_message(answer_language)
        st.error(crisis_notice)

    client = OpenAI(api_key=api_key, base_url="https://api.openai-proxy.org/v1")
    instructions = build_instructions(
        language_choice,
        prompt,
        used_expression,
        expression_history if face_enabled else [],
        personality,
        custom_personality,
        self_dialogue,
    )
    with st.spinner("专属心理咨询师正在听……"):
        try:
            answer, steps = run_agent(
                client,
                model,
                build_tools(uploaded_file),
                instructions,
            )
        except Exception as error:
            del st.session_state.history[history_length:]
            url = getattr(getattr(error, "request", None), "url", "")
            answer = f"这次回复没有成功：{error}"
            if url:
                answer += f"\n\n出错的地址：{url}"
            answer += "\n\n请检查 API Key、模型名称和网络。你的文字对话仍然可以继续。"
            steps = []

    tts_audio = None
    tts_error = ""
    tts_voice_label = tts_config["voice_label"]
    if voice_output and tts_config["provider"] == "MiniMax 高音质":
        try:
            with st.spinner("正在用 MiniMax 生成语音……"):
                tts_audio = generate_minimax_speech(
                    text=answer,
                    api_key=tts_config["api_key"],
                    region=tts_config["region"],
                    model=tts_config["model"],
                    voice_id=tts_config["voice_id"],
                    speed=tts_config["speed"],
                    pitch=tts_config["pitch"],
                    emotion=tts_config["emotion"],
                    group_id=tts_config["group_id"],
                )
        except MiniMaxTTSError as error:
            tts_error = str(error)

    st.session_state.messages.append(
        {
            "role": "assistant",
            "content": answer,
            "steps": steps,
            "language": answer_language,
            "speak_pending": voice_output,
            "crisis_notice": crisis_notice,
            "tts_audio": tts_audio,
            "tts_error": tts_error,
            "tts_voice_label": tts_voice_label,
        }
    )
    st.rerun()


if voice_mode and voice_consent:
    st.markdown("#### 🎙️ 录音")
    recorded_audio = st.audio_input("按下麦克风开始说话，再按停止", key="voice_record")
    if recorded_audio:
        audio_bytes = recorded_audio.getvalue()
        audio_hash = hashlib.sha256(audio_bytes).hexdigest()
        if audio_hash != st.session_state.voice_audio_hash:
            if not api_key:
                st.info("请先在左侧填写 API Key，用于语音转文字。")
            else:
                client = OpenAI(
                    api_key=api_key,
                    base_url="https://api.openai-proxy.org/v1",
                )
                try:
                    with st.spinner("正在把录音转成文字…"):
                        detected_language = LANGUAGE_OPTIONS[reply_language]
                        st.session_state.voice_draft = transcribe_audio(
                            client, recorded_audio, detected_language
                        )
                    st.session_state.voice_audio_hash = audio_hash
                except Exception as error:
                    st.error(f"语音转写失败：{error}")

    st.text_area(
        "转写结果（发送前可以修改）",
        key="voice_draft",
        placeholder="录音后，识别出的文字会出现在这里。",
    )

    def queue_voice_message():
        draft = st.session_state.get("voice_draft", "").strip()
        if draft:
            st.session_state.queued_voice_prompt = draft
            st.session_state.voice_draft = ""

    st.button(
        "发送这段语音",
        type="primary",
        disabled=not st.session_state.voice_draft.strip(),
        on_click=queue_voice_message,
    )
    if queued_prompt := st.session_state.pop("queued_voice_prompt", ""):
        send_message(
            queued_prompt,
            api_key,
            model,
            uploaded_file,
            reply_language,
            face_enabled,
            personality,
            custom_personality,
            self_dialogue,
            tts_config,
        )
else:
    if prompt := st.chat_input("现在发生了什么？你想从哪里说起？"):
        send_message(
            prompt,
            api_key,
            model,
            uploaded_file,
            reply_language,
            face_enabled,
            personality,
            custom_personality,
            self_dialogue,
            tts_config,
        )
