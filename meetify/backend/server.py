from __future__ import annotations

import logging
import sys
import threading
from typing import Any, Dict, Optional

from flask import Flask, jsonify, request
from flask_cors import CORS

from .assistant import LiveAssistantService
from .config import load_app_config, load_env_sources
from .modelslab_gateway import ModelslabGateway
from .skills import MeetifyAgent


app = Flask(__name__)
CORS(app)

agent: Optional[MeetifyAgent] = None
assistant_service: Optional[LiveAssistantService] = None
agent_init_error: Optional[str] = None
stop_thread: Optional[threading.Thread] = None
latest_stop_result: Dict[str, Any] = {}


def _initialize_agent() -> None:
    global agent, assistant_service, agent_init_error
    try:
        load_env_sources()
        agent = MeetifyAgent()
        assistant_service = LiveAssistantService()
        agent_init_error = None
    except Exception as exc:
        agent = None
        assistant_service = None
        agent_init_error = str(exc)
        print(f"Failed to initialize MeetifyAgent: {exc}")


def _agent_or_error():
    if agent is None:
        return None, (jsonify({"ready": False, "error": agent_init_error or "Agent not initialized"}), 500)
    return agent, None


def _assistant_or_error():
    if assistant_service is None:
        return None, (jsonify({"ready": False, "error": agent_init_error or "Assistant not initialized"}), 500)
    return assistant_service, None


_initialize_agent()


@app.route("/api/health", methods=["GET"])
def health_check():
    return jsonify(
        {
            "ok": agent is not None,
            "ready": agent is not None and agent.ready,
            "assistant_ready": assistant_service is not None,
            "agent_error": agent_init_error,
            "state": agent.get_run_state() if agent else {"state": "error"},
        }
    )


@app.route('/api/status', methods=['GET'])
def get_status():
    active_agent, err = _agent_or_error()
    if err:
        return err

    state = active_agent.get_run_state()
    return jsonify(
        {
            "status": state.get("state", "idle"),
            "meeting_id": state.get("meeting_id"),
            "ready": state.get("ready", False),
        }
    )


@app.route('/api/run-state', methods=['GET'])
def run_state():
    active_agent, err = _agent_or_error()
    if err:
        return err
    return jsonify(active_agent.get_run_state())


@app.route('/api/start', methods=['POST'])
def start_meeting():
    active_agent, err = _agent_or_error()
    if err:
        return err

    data = request.json or {}
    topic = data.get("topic", "Ad-hoc Meeting")
    join_method = data.get("join_method", "auto")
    meeting_link = data.get("meeting_link")
    simulate = bool(data.get("simulate", False))

    if active_agent.current_meeting_id:
        return jsonify({"error": "A meeting is already in progress. Stop it first."}), 400

    try:
        meeting_id = active_agent.start_meeting(
            topic=topic,
            join_method=join_method,
            meeting_link=meeting_link,
            simulate=simulate,
        )
        return jsonify({"message": "Meeting started successfully", "meeting_id": meeting_id})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


def _stop_worker(active_agent: MeetifyAgent) -> None:
    global latest_stop_result
    try:
        latest_stop_result = active_agent.stop_meeting()
    except Exception as exc:
        latest_stop_result = {"ok": False, "error": str(exc)}


@app.route('/api/stop', methods=['POST'])
def stop_meeting():
    global stop_thread

    active_agent, err = _agent_or_error()
    if err:
        return err

    if not active_agent.current_meeting_id:
        return jsonify({"error": "No active meeting found."}), 400

    if stop_thread and stop_thread.is_alive():
        return jsonify({"message": "Meeting stop already in progress."}), 202

    try:
        stop_thread = threading.Thread(target=_stop_worker, args=(active_agent,), daemon=True)
        stop_thread.start()
        return jsonify({"message": "Meeting stop triggered. Post-processing in progress."}), 202
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route('/api/stop-result', methods=['GET'])
def stop_result():
    return jsonify(latest_stop_result)


@app.route('/api/transcript', methods=['GET'])
def get_transcript():
    active_agent, err = _agent_or_error()
    if err:
        return err

    if not active_agent.current_meeting_id:
        return jsonify({"transcript": active_agent.last_transcript or "No active meeting."})

    transcript = active_agent.db.get_full_transcript(active_agent.current_meeting_id)
    return jsonify({"transcript": transcript})


@app.route('/api/latest-summary', methods=['GET'])
def latest_summary():
    active_agent, err = _agent_or_error()
    if err:
        return err
    return jsonify(active_agent.get_latest_summary())


@app.route('/api/latest-artifact', methods=['GET'])
def latest_artifact():
    active_agent, err = _agent_or_error()
    if err:
        return err
    return jsonify(active_agent.get_latest_artifact())


@app.route('/api/modelslab/health', methods=['GET'])
def modelslab_health():
    try:
        report = ModelslabGateway().build_health_report()
        return jsonify(report)
    except Exception as exc:
        return jsonify({"final_auth_ok": False, "error": str(exc)}), 500


@app.route('/api/assistant/config', methods=['POST'])
def assistant_config():
    assistant, err = _assistant_or_error()
    if err:
        return err

    payload = request.json or {}
    try:
        updated = assistant.update_config(payload)
        return jsonify({"ok": True, "config": updated})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.route('/api/assistant/query', methods=['POST'])
def assistant_query():
    assistant, err = _assistant_or_error()
    if err:
        return err

    payload = request.json or {}
    text = str(payload.get("text") or "").strip()
    context = payload.get("meeting_context") or {}
    if not text:
        return jsonify({"ok": False, "error": "text is required"}), 400

    try:
        result = assistant.query(text, context)
        return jsonify({"ok": True, "result": result})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.route('/api/assistant/events', methods=['GET'])
def assistant_events():
    assistant, err = _assistant_or_error()
    if err:
        return err
    return jsonify({"ok": True, "events": assistant.get_events()})


def run_server(port: int = 5000):
    logging.getLogger("werkzeug").setLevel(logging.INFO)
    print(f"Starting Meetify Backend Server on port {port}...")
    print("SERVER_READY")
    app.run(host='127.0.0.1', port=port, debug=True, use_reloader=False)


if __name__ == "__main__":
    cfg = load_app_config()
    cli_port = int(sys.argv[1]) if len(sys.argv) > 1 else cfg.app_port
    run_server(port=cli_port)
