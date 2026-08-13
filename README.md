# 👁️ VLM Accessibility Assistant

An AI-powered accessibility system for visually impaired users that provides real-time scene understanding, voice-driven visual Q&A, and video analysis — all running on a split architecture: a **lightweight local backend** relayed through **Kaggle GPU** for heavy inference.

---

## 🎥 Demo

<img width="720" height="328" alt="demo" src="https://github.com/user-attachments/assets/38531e4b-592f-4afd-b4a6-7cd8a74c70ab" />

*Voice-driven VQA in action — ask a question, get a spoken answer in real time.*

## 🏗️ Architecture Overview

```
Frontend (React/TypeScript)
        │
        ▼
Local Flask Backend  ──────►  Kaggle GPU Backend (via ngrok)
 (API Client Mode)               YOLO + SAM2 + Florence-2
  localhost:5000                 Qwen2-VL + DepthAnythingV2
                                     + Whisper
```

All heavy model inference happens on a free Kaggle GPU. The local backend acts purely as a relay and handles WebSocket connections, video preprocessing, and CORS.

---

## ✨ Features

- **🎥 Real-time Scene Description** — Captures frames from a live camera feed and narrates the scene aloud every 2 seconds using Florence-2
- **🎤 Voice Q&A (VQA)** — Ask a question verbally; the system captures a frame, transcribes your speech, queries Qwen2-VL, and speaks the answer back
- **📹 Video Analysis** — Upload or record a video and get timestamped frame-by-frame scene descriptions with object detection
- **🧭 Spatial Navigation** — Objects are described with distance estimates and directional cues (e.g., "person 1.2m ahead, slightly left")
- **📝 OCR** — Extract text from images using Florence-2
- **🔊 Text-to-Speech** — All answers are read aloud via the Web Speech API

---

## 🤖 Models Used

| Model | Task | Runs On |
|---|---|---|
| [Florence-2-Large](https://huggingface.co/microsoft/Florence-2-large) | Scene description, OCR, navigation captions | Kaggle GPU |
| [Qwen2-VL-2B-Instruct](https://huggingface.co/Qwen/Qwen2-VL-2B-Instruct) | Visual question answering | Kaggle GPU |
| [YOLO11n](https://docs.ultralytics.com/) | Object detection | Kaggle GPU |
| [SAM2-Tiny](https://github.com/facebookresearch/segment-anything-2) | Instance segmentation masks | Kaggle GPU |
| [Depth-Anything-V2-Small](https://huggingface.co/depth-anything/Depth-Anything-V2-Small-hf) | Monocular depth estimation | Kaggle GPU |
| [Whisper Medium](https://github.com/openai/whisper) | Speech-to-text transcription | Kaggle GPU |

---

## 📁 Project Structure

```
├── backend_local.py        # Local Flask relay server (API client mode)
├── kaggle_backend.py       # Kaggle GPU server (all model inference)
└── frontend/
    ├── VideoAnalyzer.tsx   # Video upload + real-time recording UI
    └── VQAPage.tsx         # Voice-driven visual Q&A interface
```

---

## 🚀 Setup & Usage

### 1. Kaggle Backend

Run `kaggle_backend.py` in a Kaggle notebook with GPU accelerator enabled.

**Required libraries:**
```bash
pip install flask flask-cors ultralytics transformers qwen-vl-utils openai-whisper pyngrok
```

**Add your ngrok auth token** as a Kaggle Secret named `NGROK_AUTH_TOKEN`, then run the notebook. Copy the printed public ngrok URL.

### 2. Local Backend

```bash
pip install flask flask-cors flask-socketio requests pillow opencv-python torch
```

Set your Kaggle ngrok URL:
```bash
export KAGGLE_API_URL="https://your-ngrok-url.ngrok-free.app"
python backend_local.py
```

The local server starts on `http://localhost:5000`.

### 3. Frontend

Set the API URL in the UI to `http://localhost:5000` (or your ngrok URL if accessing remotely).

---

## 🔌 API Endpoints

All endpoints are available on both the local backend (relay) and the Kaggle backend directly.

| Endpoint | Method | Description |
|---|---|---|
| `/health` | GET | Health check for both local and Kaggle backend |
| `/analyze/image` | POST | Full scene analysis (detection + description) |
| `/analyze/video` | POST | Frame-by-frame video analysis |
| `/analyze/frame` | POST | Single frame analysis for real-time streaming |
| `/vqa` | POST | Visual question answering (image + text question) |
| `/vqa/whisper` | POST | VQA with audio question (transcribed via Whisper) |
| `/ocr` | POST | Text extraction from image |
| `/transcribe` | POST | Audio-only transcription via Whisper |

### Example: Image Analysis

```bash
curl -X POST http://localhost:5000/analyze/image \
  -H "Content-Type: application/json" \
  -d '{"image_data": "<base64>", "mode": "comprehensive", "detail_level": "detailed"}'
```

### Example: VQA

```bash
curl -X POST http://localhost:5000/vqa \
  -H "Content-Type: application/json" \
  -d '{"image_data": "<base64>", "question": "Is there a chair I can sit on?"}'
```

---

## 🧩 Frontend Pages

### VideoAnalyzer
- Upload a local video file or record directly from webcam
- Configurable duration and number of frames to analyze
- Real-time frame streaming with live spoken predictions while recording
- Results shown in Summary, Frame Analysis, and Raw JSON tabs

### VQAPage
- Minimal dark-mode UI with live camera preview
- Press the mic button → speak your question → hear the answer
- Full Q&A log with image snapshots per question
- Works entirely hands-free

---

## ⚙️ Configuration

| Variable | Default | Description |
|---|---|---|
| `KAGGLE_API_URL` | `https://xyz.ngrok-free.app` | ngrok URL of the Kaggle backend |
| `port` | `5000` | Local Flask server port |
| Whisper model size | `medium` | Change in `kaggle_backend.py` for speed/accuracy tradeoff |
| YOLO model | `yolo11n.pt` | Swap for larger model if GPU allows |
| Frame interval (streaming) | `2000ms` | Adjust in `VideoAnalyzer.tsx` → `startFrameStreaming` |

---

## 📝 Notes

- The ngrok free tier generates a new URL each session — update `KAGGLE_API_URL` each time you restart the Kaggle notebook
- Kaggle free GPU sessions are limited to ~12 hours; models reload on restart
- The `ngrok-skip-browser-warning` header is set on all requests to bypass the ngrok browser interstitial
- Speech recognition uses the browser's Web Speech API — works best in Chrome or Edge
- For production use, consider a persistent GPU deployment instead of ngrok tunnelling

---

## 📄 License

MIT
