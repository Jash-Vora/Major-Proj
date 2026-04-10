# ============================================================
# LOCAL BACKEND - API CLIENT MODE
# Connects to Kaggle GPU via ngrok URL for processing
# No local model loading - all inference happens on Kaggle
# FIXED: CORS headers + ngrok-skip-browser-warning on all requests
# ============================================================

import numpy as np
import torch
from PIL import Image
import cv2
import time
import os
from io import BytesIO
import base64
import json
import warnings
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
warnings.filterwarnings("ignore")

# Flask and API dependencies
from flask import Flask, request, jsonify
from flask_cors import CORS
from flask_socketio import SocketIO, emit

# ============================================================
# CONFIGURATION
# ============================================================

KAGGLE_API_URL = os.environ.get("KAGGLE_API_URL", "https://xyz.ngrok-free.app") # <-- REPLACE with your actual ngrok URL if not set in env

device = torch.device('cpu')
print(f"\n[System] Local device: {device}")
print(f"[System] Kaggle API endpoint: {KAGGLE_API_URL}")

# ============================================================
# KAGGLE API CLIENT
# ============================================================

class KaggleAPIClient:
    """Client to communicate with Kaggle GPU backend"""

    # Headers to include on every request to ngrok-tunnelled backend
    NGROK_HEADERS = {
        "ngrok-skip-browser-warning": "true"
    }

    def __init__(self, base_url):
        self.base_url = base_url.rstrip('/')
        self.session = self._create_session()
        self._test_connection()

    def _create_session(self):
        session = requests.Session()
        retry_strategy = Retry(
            total=3,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504],
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        session.mount("http://", adapter)
        session.mount("https://", adapter)
        # Attach ngrok header to every request made by this session
        session.headers.update(self.NGROK_HEADERS)
        return session

    def _test_connection(self):
        try:
            response = self.session.get(f"{self.base_url}/health", timeout=10)
            if response.status_code == 200:
                print(f"[API] ✓ Connected to Kaggle GPU backend")
                data = response.json()
                print(f"[API] Backend status: {data.get('status')}")
                print(f"[API] Backend device: {data.get('device')}")
            else:
                print(f"[API] ⚠ Connection issue: HTTP {response.status_code}")
        except Exception as e:
            print(f"[API] ✗ Cannot connect to Kaggle backend: {e}")

    def analyze_image(self, image, mode='comprehensive', detail_level='detailed',
                     conf_threshold=0.12, return_depth_map=False):
        if not isinstance(image, Image.Image):
            image = Image.fromarray(image)
        buffered = BytesIO()
        image.save(buffered, format="JPEG", quality=85)
        img_base64 = base64.b64encode(buffered.getvalue()).decode('utf-8')
        payload = {
            'image_data': img_base64,
            'mode': mode,
            'detail_level': detail_level,
            'conf_threshold': conf_threshold,
            'return_depth_map': return_depth_map
        }
        try:
            response = self.session.post(f"{self.base_url}/analyze/image", json=payload, timeout=30)
            if response.status_code == 200:
                return response.json()
            else:
                return {'error': f"Kaggle API returned {response.status_code}", 'details': response.text}
        except Exception as e:
            return {'error': f"API request failed: {str(e)}"}

    def analyze_video(self, video_path, duration_sec=None, analyses_per_video=10, detail_level='detailed'):
        try:
            with open(video_path, 'rb') as f:
                files = {'video': f}
                data = {
                    'duration_sec': duration_sec if duration_sec else '',
                    'analyses_per_video': analyses_per_video,
                    'detail_level': detail_level
                }
                response = self.session.post(
                    f"{self.base_url}/analyze/video",
                    files=files, data=data, timeout=120
                )
            if response.status_code == 200:
                return response.json()
            else:
                return {'error': f"Kaggle API returned {response.status_code}", 'details': response.text}
        except Exception as e:
            return {'error': f"Video upload failed: {str(e)}"}

    def answer_question(self, image, question):
        if not isinstance(image, Image.Image):
            image = Image.fromarray(image)
        buffered = BytesIO()
        image.save(buffered, format="JPEG", quality=85)
        img_base64 = base64.b64encode(buffered.getvalue()).decode('utf-8')
        payload = {'image_data': img_base64, 'question': question}
        try:
            response = self.session.post(f"{self.base_url}/vqa", json=payload, timeout=20)
            if response.status_code == 200:
                return response.json()
            else:
                return {'error': f"Kaggle API returned {response.status_code}", 'details': response.text}
        except Exception as e:
            return {'error': f"VQA request failed: {str(e)}"}

    def transcribe_audio(self, audio_bytes, audio_format='webm'):
        try:
            files = {'audio': (f'recording.{audio_format}', audio_bytes, f'audio/{audio_format}')}
            response = self.session.post(
                f"{self.base_url}/transcribe",
                files=files,
                timeout=30
            )
            if response.status_code == 200:
                return response.json()
            else:
                return {'error': f"Kaggle API returned {response.status_code}", 'details': response.text}
        except Exception as e:
            return {'error': f"Transcription request failed: {str(e)}"}

    def extract_text(self, image, with_regions=False):
        if not isinstance(image, Image.Image):
            image = Image.fromarray(image)
        buffered = BytesIO()
        image.save(buffered, format="JPEG", quality=85)
        img_base64 = base64.b64encode(buffered.getvalue()).decode('utf-8')
        payload = {'image_data': img_base64, 'with_regions': with_regions}
        try:
            response = self.session.post(f"{self.base_url}/ocr", json=payload, timeout=20)
            if response.status_code == 200:
                return response.json()
            else:
                return {'error': f"Kaggle API returned {response.status_code}", 'details': response.text}
        except Exception as e:
            return {'error': f"OCR request failed: {str(e)}"}

# ============================================================
# LOCAL VIDEO PROCESSING
# ============================================================

class LocalVideoProcessor:
    def __init__(self):
        self.temp_dir = "temp_uploaded_videos"
        self.ensure_temp_directory()

    def ensure_temp_directory(self):
        if not os.path.exists(self.temp_dir):
            os.makedirs(self.temp_dir)

    def save_uploaded_video(self, video_bytes, filename="uploaded_video.mp4"):
        filepath = os.path.join(self.temp_dir, filename)
        try:
            with open(filepath, 'wb') as f:
                f.write(video_bytes)
            cap = cv2.VideoCapture(filepath)
            if not cap.isOpened():
                os.remove(filepath)
                raise Exception("Invalid video file")
            fps = int(cap.get(cv2.CAP_PROP_FPS)) or 30
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            duration = total_frames / fps if total_frames > 0 else 0
            cap.release()
            return {
                'filepath': filepath, 'filename': filename,
                'duration': duration, 'fps': fps, 'total_frames': total_frames
            }
        except Exception as e:
            raise Exception(f"Failed to save video: {str(e)}")

    def cleanup_temp_files(self):
        try:
            if os.path.exists(self.temp_dir):
                for file in os.listdir(self.temp_dir):
                    file_path = os.path.join(self.temp_dir, file)
                    if os.path.isfile(file_path):
                        os.remove(file_path)
        except Exception as e:
            print(f"[Video] Cleanup warning: {e}")

# ============================================================
# ACCESSIBILITY ASSISTANT
# ============================================================

class EnhancedAccessibilityAssistant:
    def __init__(self, kaggle_url):
        print("\n" + "="*60)
        print("ACCESSIBILITY ASSISTANT - API CLIENT MODE")
        print("="*60)
        self.kaggle_client = KaggleAPIClient(kaggle_url)
        self.video_processor = LocalVideoProcessor()
        print(f"[System] ✓ Assistant ready (API mode)")
        print("="*60 + "\n")

    def analyze_scene(self, image, mode='comprehensive', detail_level='detailed', provide_audio=False):
        print(f"[Analysis] Sending image to Kaggle ({mode} mode)...")
        start_time = time.time()
        result = self.kaggle_client.analyze_image(
            image=image, mode=mode, detail_level=detail_level, return_depth_map=False
        )
        elapsed = time.time() - start_time
        if 'error' not in result:
            print(f"[Analysis] ✓ Completed in {elapsed:.2f}s")
        else:
            print(f"[Analysis] ✗ Error: {result.get('error')}")
        return result

    def process_video(self, video_path, duration=None, target_analyses=8, detail_level='detailed'):
        print(f"[Video] Uploading to Kaggle: {video_path}")
        start_time = time.time()
        result = self.kaggle_client.analyze_video(
            video_path=video_path, duration_sec=duration,
            analyses_per_video=target_analyses, detail_level=detail_level
        )
        elapsed = time.time() - start_time
        if 'error' not in result:
            print(f"[Video] ✓ Processing completed in {elapsed:.2f}s")
        else:
            print(f"[Video] ✗ Error: {result.get('error')}")
        return result

    def answer_question(self, image, question):
        return self.kaggle_client.answer_question(image, question)

    def extract_text(self, image, with_regions=False):
        return self.kaggle_client.extract_text(image, with_regions)

    def transcribe_audio(self, audio_bytes, audio_format='webm'):
        print(f"[Whisper] Sending audio for transcription ({audio_format}, {len(audio_bytes)} bytes)...")
        start_time = time.time()
        result = self.kaggle_client.transcribe_audio(audio_bytes, audio_format)
        elapsed = time.time() - start_time
        if 'error' not in result:
            print(f"[Whisper] ✓ Transcribed in {elapsed:.2f}s: {result.get('text', '')[:80]}")
        else:
            print(f"[Whisper] ✗ Error: {result.get('error')}")
        return result

# ============================================================
# FLASK APP + CORS
# ============================================================

app = Flask(__name__)

CORS(app,
     resources={r"/*": {"origins": "*"}},
     allow_headers=["Content-Type", "Authorization", "ngrok-skip-browser-warning"],
     methods=["GET", "POST", "OPTIONS"],
     supports_credentials=False)

socketio = SocketIO(app, cors_allowed_origins="*", async_mode='threading',
                    logger=True, engineio_logger=True)

assistant = EnhancedAccessibilityAssistant(kaggle_url=KAGGLE_API_URL)
active_streams = {}

# ── Global CORS preflight + response header handlers ─────────

@app.before_request
def handle_preflight():
    if request.method == "OPTIONS":
        response = app.make_default_options_response()
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, ngrok-skip-browser-warning"
        response.headers["Access-Control-Max-Age"] = "86400"
        return response

@app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, ngrok-skip-browser-warning"
    return response

# ============================================================
# ROUTES
# ============================================================

@app.route('/')
def home():
    return jsonify({
        'message': 'Local Accessibility Assistant API (Client Mode)',
        'version': '5.1 - CORS Fixed',
        'status': 'running',
        'kaggle_backend': KAGGLE_API_URL,
        'endpoints': {
            '/': 'API information',
            '/health': 'Health check',
            '/analyze/image': 'Analyze single image (POST)',
            '/analyze/video': 'Analyze uploaded video (POST)',
            '/analyze/frame': 'Real-time frame analysis (POST)',
            '/vqa': 'Visual Question Answering - image + text question (POST)',
            '/vqa/whisper': 'Visual Question Answering - image + audio via Whisper (POST)',
            '/ocr': 'Text extraction (POST)',
        },
        'note': 'All heavy processing happens on Kaggle GPU via API calls'
    })

@app.route('/health')
def health():
    local_status = {'local_server': 'healthy', 'device': str(device)}
    try:
        kaggle_health = assistant.kaggle_client.session.get(
            f"{KAGGLE_API_URL}/health", timeout=5
        ).json()
        local_status['kaggle_backend'] = kaggle_health
    except:
        local_status['kaggle_backend'] = {'status': 'unreachable'}
    return jsonify(local_status)

@app.route('/analyze/image', methods=['POST', 'OPTIONS'])
def analyze_image():
    if request.method == 'OPTIONS':
        return '', 204
    try:
        data = request.get_json()
        if not data:
            return jsonify({'error': 'No JSON data provided'}), 400
        if 'image_url' in data:
            response = requests.get(data['image_url'], timeout=10)
            image = Image.open(BytesIO(response.content))
        elif 'image_data' in data:
            img_data = data['image_data']
            if ',' in img_data:
                img_data = img_data.split(',')[1]
            image = Image.open(BytesIO(base64.b64decode(img_data)))
        else:
            return jsonify({'error': 'No image_url or image_data provided'}), 400
        mode = data.get('mode', 'comprehensive')
        detail_level = data.get('detail_level', 'detailed')
        results = assistant.analyze_scene(image=image, mode=mode, detail_level=detail_level)
        if 'error' in results:
            return jsonify(results), 500
        return jsonify({'success': True, 'results': results, 'backend': 'kaggle'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/analyze/video', methods=['POST', 'OPTIONS'])
def analyze_video():
    if request.method == 'OPTIONS':
        return '', 204
    try:
        if 'video' not in request.files:
            return jsonify({'error': 'No video file provided'}), 400
        video_file = request.files['video']
        if video_file.filename == '':
            return jsonify({'error': 'No video file selected'}), 400
        duration = request.form.get('duration', type=int)
        target_analyses = request.form.get('target_analyses', 8, type=int)
        detail_level = request.form.get('detail_level', 'detailed', type=str)
        video_bytes = video_file.read()
        video_info = assistant.video_processor.save_uploaded_video(video_bytes, video_file.filename)
        results = assistant.process_video(
            video_path=video_info['filepath'], duration=duration,
            target_analyses=target_analyses, detail_level=detail_level
        )
        assistant.video_processor.cleanup_temp_files()
        if 'error' in results:
            return jsonify(results), 500
        return jsonify({'success': True, 'results': results, 'backend': 'kaggle'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/vqa', methods=['POST', 'OPTIONS'])
def visual_question_answering():
    if request.method == 'OPTIONS':
        return '', 204
    try:
        data = request.get_json()
        if not data:
            return jsonify({'error': 'No JSON data provided'}), 400
        if 'image_url' in data:
            response = requests.get(data['image_url'], timeout=10)
            image = Image.open(BytesIO(response.content))
        elif 'image_data' in data:
            img_data = data['image_data']
            if ',' in img_data:
                img_data = img_data.split(',')[1]
            image = Image.open(BytesIO(base64.b64decode(img_data)))
        else:
            return jsonify({'error': 'No image provided'}), 400
        question = (data.get('question') or '').strip() or 'What is in this image?'
        print(f"[VQA] Question received: '{question}'")
        result = assistant.answer_question(image, question)
        if 'error' in result:
            return jsonify(result), 500
        return jsonify({'success': True, 'result': result, 'backend': 'kaggle'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/vqa/whisper', methods=['POST', 'OPTIONS'])
def whisper_vqa():
    if request.method == 'OPTIONS':
        return '', 204
    try:
        image = None

        if request.content_type and 'multipart/form-data' in request.content_type:
            if 'image' in request.files:
                img_bytes = request.files['image'].read()
                image = Image.open(BytesIO(img_bytes))
            elif 'image_data' in request.form:
                img_data = request.form['image_data']
                if ',' in img_data:
                    img_data = img_data.split(',')[1]
                image = Image.open(BytesIO(base64.b64decode(img_data)))

            if 'audio' not in request.files:
                return jsonify({'error': 'No audio file provided in multipart form'}), 400

            audio_file = request.files['audio']
            audio_bytes = audio_file.read()
            filename = audio_file.filename or 'recording.webm'
            audio_format = filename.rsplit('.', 1)[-1].lower() if '.' in filename else 'webm'
            if audio_format not in ('webm', 'wav', 'mp3', 'ogg', 'm4a', 'flac'):
                audio_format = 'webm'

        elif request.content_type and 'application/json' in request.content_type:
            data = request.get_json()
            if not data:
                return jsonify({'error': 'No JSON data provided'}), 400
            if 'image_data' in data:
                img_data = data['image_data']
                if ',' in img_data:
                    img_data = img_data.split(',')[1]
                image = Image.open(BytesIO(base64.b64decode(img_data)))
            if 'audio_data' not in data:
                return jsonify({'error': 'No audio_data provided in JSON body'}), 400
            audio_b64 = data['audio_data']
            if ',' in audio_b64:
                audio_b64 = audio_b64.split(',')[1]
            audio_bytes = base64.b64decode(audio_b64)
            audio_format = data.get('audio_format', 'webm')
        else:
            return jsonify({'error': 'Unsupported content type'}), 400

        if image is None:
            return jsonify({'error': 'No image provided'}), 400

        transcription_result = assistant.transcribe_audio(audio_bytes, audio_format)
        if 'error' in transcription_result:
            return jsonify({'error': 'Transcription failed', 'details': transcription_result['error']}), 500

        question = transcription_result.get('text', '').strip()
        if not question:
            return jsonify({
                'success': False,
                'error': 'Could not transcribe audio — no speech detected',
                'transcription': '',
                'answer': ''
            }), 200

        vqa_result = assistant.answer_question(image, question)
        if 'error' in vqa_result:
            return jsonify({
                'success': False,
                'transcription': question,
                'error': f"VQA failed: {vqa_result['error']}"
            }), 500

        answer = vqa_result.get('answer', 'I could not determine an answer.')
        return jsonify({
            'success': True,
            'transcription': question,
            'answer': answer,
            'vqa_context': vqa_result.get('context', {}),
            'backend': 'kaggle',
            'whisper_model': transcription_result.get('model', 'whisper')
        })
    except Exception as e:
        print(f"[WhisperVQA] ✗ Exception: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/ocr', methods=['POST', 'OPTIONS'])
def extract_text():
    if request.method == 'OPTIONS':
        return '', 204
    try:
        data = request.get_json()
        if not data:
            return jsonify({'error': 'No JSON data provided'}), 400
        if 'image_url' in data:
            response = requests.get(data['image_url'], timeout=10)
            image = Image.open(BytesIO(response.content))
        elif 'image_data' in data:
            img_data = data['image_data']
            if ',' in img_data:
                img_data = img_data.split(',')[1]
            image = Image.open(BytesIO(base64.b64decode(img_data)))
        else:
            return jsonify({'error': 'No image provided'}), 400
        with_regions = data.get('with_regions', False)
        result = assistant.extract_text(image, with_regions)
        if 'error' in result:
            return jsonify(result), 500
        return jsonify({'success': True, 'result': result, 'backend': 'kaggle'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/analyze/frame', methods=['POST', 'OPTIONS'])
def analyze_frame():
    if request.method == 'OPTIONS':
        return '', 204
    try:
        data = request.get_json()
        if not data:
            return jsonify({'error': 'Invalid JSON'}), 400
        image_data = data.get('data')
        question = data.get('question', 'what is in the picture')
        timestamp = data.get('timestamp', time.time())
        if not image_data:
            return jsonify({'error': 'No image data provided'}), 400
        if ',' in image_data:
            image_data = image_data.split(',')[1]
        image_bytes = base64.b64decode(image_data)
        image = Image.open(BytesIO(image_bytes))
        result = assistant.answer_question(image, question)
        if 'error' in result:
            return jsonify({
                'success': False, 'timestamp': timestamp,
                'question': question, 'error': result['error']
            }), 500
        return jsonify({
            'success': True,
            'timestamp': timestamp,
            'question': question,
            'answer': result.get('answer', ''),
            'context': result.get('context', {}),
            'navigation': result.get('navigation', []),
        })
    except Exception as e:
        return jsonify({'error': f'Processing error: {str(e)}'}), 500

# ============================================================
# WEBSOCKET
# ============================================================

@socketio.on('connect')
def handle_connect():
    print(f"[WebSocket] Client connected: {request.sid}")
    emit('connected', {'status': 'connected', 'session_id': request.sid})

@socketio.on('disconnect')
def handle_disconnect():
    print(f"[WebSocket] Client disconnected: {request.sid}")
    if request.sid in active_streams:
        del active_streams[request.sid]

@socketio.on('video_chunk')
def handle_video_chunk(data):
    try:
        session_id = request.sid
        chunk_data = data.get('data')
        timestamp = data.get('timestamp', time.time())
        question = data.get('question', 'what is in the picture')
        if not chunk_data:
            emit('stream_error', {'error': 'No chunk data provided'})
            return
        if ',' in chunk_data:
            chunk_data = chunk_data.split(',')[1]
        chunk_bytes = base64.b64decode(chunk_data)
        image = Image.open(BytesIO(chunk_bytes))
        result = assistant.answer_question(image, question)
        formatted_result = {
            'timestamp': timestamp,
            'frame_number': len(active_streams.get(session_id, [])),
            'question': question
        }
        if 'error' in result:
            formatted_result['error'] = result['error']
        else:
            formatted_result['answer'] = result.get('answer', '')
            formatted_result['context'] = result.get('context', {})
        if session_id not in active_streams:
            active_streams[session_id] = []
        active_streams[session_id].append(formatted_result)
        emit('analysis_result', formatted_result)
    except Exception as e:
        emit('stream_error', {'error': f'Processing error: {str(e)}'})

# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":
    print("\n" + "="*60)
    print("LOCAL ACCESSIBILITY ASSISTANT (API CLIENT MODE)")
    print("="*60)
    print(f"Kaggle Backend: {KAGGLE_API_URL}")
    print("CORS fix: preflight + ngrok-skip-browser-warning applied")
    print("="*60 + "\n")
    socketio.run(app, host='0.0.0.0', port=5000, debug=False, allow_unsafe_werkzeug=True)