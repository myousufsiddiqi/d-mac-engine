import sys
import queue
import threading
import json
import os
from flask import Flask, request, jsonify, Response
from flask_cors import CORS
from orchestrator.pipeline import run_pipeline, run_refinement
from utils.process_utils import FLASK_PORT

app = Flask(__name__)
CORS(app)

class LogCatcher:
    def __init__(self, q):
        self.q = q
        self.stdout = sys.stdout

    def write(self, message):
        try:
            self.stdout.write(message)
        except UnicodeEncodeError:
            self.stdout.write(message.encode('ascii', 'ignore').decode('ascii'))
            
        if message.strip():
            self.q.put({"type": "log", "data": message})

    def flush(self):
        self.stdout.flush()

log_queue = queue.Queue()
is_running = False

def run_pipeline_thread(prompt):
    global is_running
    is_running = True
    
    # Clean previous artifacts to avoid confusion
    for f in ["outputs/blueprint.json", "outputs/test_report.json", "outputs/deployment_report.json", "outputs/launch_status.json"]:
        if os.path.exists(f):
            try:
                os.remove(f)
            except:
                pass

    original_stdout = sys.stdout
    sys.stdout = LogCatcher(log_queue)
    try:
        run_pipeline(prompt)
    except Exception as e:
        print(f"\n[FATAL] FATAL ERROR: {str(e)}")
    finally:
        sys.stdout = original_stdout
        log_queue.put({"type": "status", "data": "COMPLETED"})
        is_running = False

def run_refinement_thread(prompt):
    global is_running
    is_running = True

    original_stdout = sys.stdout
    sys.stdout = LogCatcher(log_queue)
    try:
        run_refinement(prompt)
    except Exception as e:
        print(f"\n[FATAL] FATAL ERROR: {str(e)}")
    finally:
        sys.stdout = original_stdout
        log_queue.put({"type": "status", "data": "COMPLETED"})
        is_running = False

@app.route('/api/status')
def status():
    return jsonify({"is_running": is_running})

@app.route('/api/reset', methods=['POST'])
def reset_project():
    global is_running
    if is_running:
        return jsonify({"error": "Cannot reset while pipeline is running"}), 400
    for f in ["outputs/blueprint.json", "outputs/test_report.json", "outputs/deployment_report.json", "outputs/launch_status.json"]:
        if os.path.exists(f):
            try:
                os.remove(f)
            except Exception:
                pass
    return jsonify({"status": "reset", "message": "Project workspace reset successfully."})

@app.route('/api/generate', methods=['POST'])
def generate():
    global is_running
    if is_running:
        return jsonify({"error": "A pipeline is already running"}), 400
    
    data = request.json or {}
    prompt = data.get("prompt")
    mode = data.get("mode", "generate")
    if not prompt:
        return jsonify({"error": "Prompt is required"}), 400
        
    # Clear queue
    while not log_queue.empty():
        try:
            log_queue.get_nowait()
        except queue.Empty:
            break
        
    is_running = True
    target_fn = run_refinement_thread if mode == "refine" else run_pipeline_thread
    thread = threading.Thread(target=target_fn, args=(prompt,))
    thread.daemon = True
    thread.start()
    
    return jsonify({"status": "started", "mode": mode})

@app.route('/api/refine', methods=['POST'])
def refine():
    global is_running
    if is_running:
        return jsonify({"error": "A pipeline is already running"}), 400

    data = request.json or {}
    prompt = data.get("prompt")
    if not prompt:
        return jsonify({"error": "Refinement prompt is required"}), 400

    while not log_queue.empty():
        try:
            log_queue.get_nowait()
        except queue.Empty:
            break

    is_running = True
    thread = threading.Thread(target=run_refinement_thread, args=(prompt,))
    thread.daemon = True
    thread.start()

    return jsonify({"status": "started", "mode": "refine"})

@app.route('/api/stream')
def stream():
    def event_stream():
        # Yield initial state
        yield f"data: {json.dumps({'type': 'status', 'data': 'STARTED'})}\n\n"
        while True:
            try:
                msg = log_queue.get(timeout=1.0)
                yield f"data: {json.dumps(msg)}\n\n"
                if msg["type"] == "status" and msg["data"] == "COMPLETED":
                    break
            except queue.Empty:
                if not is_running and log_queue.empty():
                    break
                # Keep-alive
                yield ": keep-alive\n\n"
    
    resp = Response(event_stream(), mimetype="text/event-stream")
    resp.headers["Cache-Control"] = "no-cache, no-transform"
    resp.headers["X-Accel-Buffering"] = "no"
    resp.headers["Connection"] = "keep-alive"
    return resp

@app.route('/api/artifacts')
def artifacts():
    result = {}
    try:
        with open("outputs/blueprint.json", "r") as f:
            result["blueprint"] = json.load(f)
    except: pass
    
    try:
        with open("outputs/test_report.json", "r") as f:
            result["test_report"] = json.load(f)
    except: pass
    
    try:
        with open("outputs/deployment_report.json", "r") as f:
            result["deployment_report"] = json.load(f)
    except: pass
    
    try:
        with open("outputs/launch_status.json", "r") as f:
            result["launch_status"] = json.load(f)
    except: pass

    try:
        from utils.tunnel_manager import get_active_tunnel_info
        t_info = get_active_tunnel_info(port=3000)
        ls = result.setdefault("launch_status", {"status": "LIVE", "frontend_url": "http://localhost:3000", "backend_url": "http://localhost:5000"})
        ls["public_url"] = t_info.get("public_url")
        ls["lan_url"] = t_info.get("lan_url")
        ls["is_https_tunnel"] = t_info.get("is_https_tunnel")
    except: pass
    
    return jsonify(result)

@app.route('/api/tunnel', methods=['POST'])
def create_tunnel():
    try:
        from utils.tunnel_manager import start_public_tunnel
        data = request.get_json(silent=True) or {}
        force = bool(data.get('force', True))
        info = start_public_tunnel(port=3000, wait_seconds=8, force=force)
        return jsonify(info)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == '__main__':
    print(f"D-MAC Orchestration Server starting on http://localhost:{FLASK_PORT}")
    app.run(port=FLASK_PORT, debug=False, threaded=True)
