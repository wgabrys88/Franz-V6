import base64
import http.server
import json
import logging
import queue
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse


SENTINEL: str = "NONE"


@dataclass(frozen=True)
class _Config:
    host: str = "127.0.0.1"
    port: int = 1236
    vlm_url: str = "http://127.0.0.1:1235/v1/chat/completions"
    annotate_timeout: float = 3.0
    vlm_timeout: float = 360.0
    sse_keepalive_interval: float = 25.0
    max_sse_queue_size: int = 256
    log_file: str = "panel.txt"


CFG: _Config = _Config()
WIN32_PATH: Path = Path(__file__).resolve().parent / "win32.py"
PANEL_HTML: Path = Path(__file__).resolve().parent / "panel.html"
HERE: Path = Path(__file__).resolve().parent


class _PlainFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        if not isinstance(record.msg, dict):
            ts: str = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
            ms: int = int(time.time() * 1000) % 1000
            return f"{ts}.{ms:03d} | raw | msg={record.msg}"
        d: dict[str, Any] = dict(record.msg)
        event: str = d.pop("event", "unknown")
        t: float = d.pop("ts", time.time())
        iso: str = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t))
        ms_val: int = int(t * 1000) % 1000
        pairs: str = " | ".join(f"{k}={v}" for k, v in sorted(d.items()))
        if pairs:
            return f"{iso}.{ms_val:03d} | {event} | {pairs}"
        return f"{iso}.{ms_val:03d} | {event}"


_log_handler: logging.FileHandler = logging.FileHandler(HERE / CFG.log_file, encoding="utf-8")
_log_handler.setFormatter(_PlainFormatter())
_logger: logging.Logger = logging.getLogger("panel")
_logger.setLevel(logging.DEBUG)
_logger.addHandler(_log_handler)

_pending: dict[str, dict[str, Any]] = {}
_pending_lock: threading.Lock = threading.Lock()

_sse_lock: threading.Lock = threading.Lock()
_sse_queues: list[queue.Queue[bytes | None]] = []

_agent_sse_lock: threading.Lock = threading.Lock()
_agent_sse_queues: dict[str, list[queue.Queue[bytes | None]]] = {}

_startup_region: str = SENTINEL
_startup_scale: float = 1.0


class CaptureError(Exception):
    pass


def _envelope(
    event: str, request_id: str, agent: str, model: str,
    request_text: str = SENTINEL, text: str = SENTINEL,
    raw_b64: str = SENTINEL, annotated_b64: str = SENTINEL,
    overlays: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "event": event,
        "request_id": request_id,
        "agent": agent,
        "model": model,
        "request_text": request_text,
        "text": text,
        "raw_b64": raw_b64,
        "annotated_b64": annotated_b64,
        "overlays": overlays if overlays is not None else [],
    }


def _log(event: str, **extra: Any) -> None:
    entry: dict[str, Any] = {"event": event, "ts": time.time()}
    entry.update(extra)
    _logger.debug(entry)


def _push_to_queues(
    queues: list[queue.Queue[bytes | None]],
    lock: threading.Lock,
    event: str,
    data: dict[str, Any],
) -> None:
    chunk: bytes = f"event: {event}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n".encode()
    with lock:
        dead: list[queue.Queue[bytes | None]] = []
        for q in queues:
            try:
                q.put_nowait(chunk)
            except queue.Full:
                dead.append(q)
                _log("sse_queue_full")
        for q in dead:
            queues.remove(q)


def _sse_push(event: str, data: dict[str, Any]) -> None:
    _push_to_queues(_sse_queues, _sse_lock, event, data)


def _agent_sse_push(agent: str, event: str, data: dict[str, Any]) -> None:
    with _agent_sse_lock:
        queues: list[queue.Queue[bytes | None]] = _agent_sse_queues.get(agent, [])
    if queues:
        _push_to_queues(queues, _agent_sse_lock, event, data)


def _capture(region: str, w: int, h: int, request_id: str, agent: str) -> str:
    cmd: list[str] = [sys.executable, str(WIN32_PATH), "capture",
                      "--region", region, "--width", str(w), "--height", str(h)]
    proc: subprocess.CompletedProcess[bytes] = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0:
        _log("capture_failed", request_id=request_id, agent=agent,
             returncode=proc.returncode, stderr=proc.stderr.decode(errors="replace"))
        raise CaptureError(f"capture subprocess failed: rc={proc.returncode}")
    if not proc.stdout:
        _log("capture_empty", request_id=request_id, agent=agent)
        raise CaptureError("capture subprocess returned empty stdout")
    return base64.b64encode(proc.stdout).decode("ascii")


def _win32(args: list[str], request_id: str, agent: str) -> None:
    cmd: list[str] = [sys.executable, str(WIN32_PATH)] + args
    proc: subprocess.CompletedProcess[bytes] = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0:
        _log("win32_action_failed", request_id=request_id, agent=agent,
             args=args, returncode=proc.returncode,
             stderr=proc.stderr.decode(errors="replace"))


def _dispatch_physical(act: dict[str, Any], region: str, request_id: str, agent: str) -> None:
    t: str = act["type"]
    _log("action_dispatch", request_id=request_id, agent=agent, action_type=t)
    match t:
        case "drag":
            _win32(["drag",
                    "--from_pos", f"{act['x1']},{act['y1']}",
                    "--to_pos", f"{act['x2']},{act['y2']}",
                    "--region", region], request_id, agent)
        case "click":
            _win32(["click", "--pos", f"{act['x']},{act['y']}",
                    "--region", region], request_id, agent)
        case "double_click":
            _win32(["double_click", "--pos", f"{act['x']},{act['y']}",
                    "--region", region], request_id, agent)
        case "right_click":
            _win32(["right_click", "--pos", f"{act['x']},{act['y']}",
                    "--region", region], request_id, agent)
        case "type_text":
            _win32(["type_text", "--text", act["text"]], request_id, agent)
        case "press_key":
            _win32(["press_key", "--key", act["key"]], request_id, agent)
        case "hotkey":
            _win32(["hotkey", "--keys", act["keys"]], request_id, agent)
        case "scroll_up":
            _win32(["scroll_up", "--pos", f"{act['x']},{act['y']}",
                    "--region", region, "--clicks", str(act["clicks"])],
                   request_id, agent)
        case "scroll_down":
            _win32(["scroll_down", "--pos", f"{act['x']},{act['y']}",
                    "--region", region, "--clicks", str(act["clicks"])],
                   request_id, agent)
        case "cursor_pos":
            _win32(["cursor_pos", "--region", region], request_id, agent)


def _process_content_parts(
    messages: list[Any], region: str, capture_size: list[int],
    request_id: str, agent: str,
) -> tuple[list[dict[str, Any]], str, str, bool]:
    overlays: list[dict[str, Any]] = []
    raw_b64: str = SENTINEL
    request_text: str = SENTINEL
    has_forwardable: bool = False
    for msg in messages:
        content: Any = msg.get("content", "")
        if isinstance(content, str):
            if msg.get("role") in ("user", "system") and request_text == SENTINEL:
                request_text = content
            if content.strip():
                has_forwardable = True
            continue
        if not isinstance(content, list):
            continue
        stripped: list[dict[str, Any]] = []
        for part in content:
            if part.get("type") == "image_url":
                url: str = part.get("image_url", {}).get("url", "")
                if url == "":
                    raw_b64 = _capture(region, capture_size[0], capture_size[1], request_id, agent)
                    part["image_url"]["url"] = f"data:image/png;base64,{raw_b64}"
                    _log("capture_done", request_id=request_id, agent=agent, size=len(raw_b64))
                else:
                    raw_b64 = url.split(",", 1)[1]
                stripped.append(part)
                has_forwardable = True
            elif part.get("type") == "actions":
                for act in part.get("actions", []):
                    if act.get("type") == "overlay":
                        overlays.append(act)
                    else:
                        _dispatch_physical(act, region, request_id, agent)
            else:
                stripped.append(part)
                if part.get("type") == "text" and part.get("text", "").strip():
                    has_forwardable = True
                    if request_text == SENTINEL:
                        request_text = part.get("text", SENTINEL)
        msg["content"] = stripped
    return overlays, raw_b64, request_text, has_forwardable


def _process_response_actions(
    resp_obj: dict[str, Any], region: str, request_id: str, agent: str,
) -> tuple[list[dict[str, Any]], str]:
    response_overlays: list[dict[str, Any]] = []
    choices: list[Any] = resp_obj.get("choices", [])
    if not choices or not isinstance(choices[0], dict):
        return response_overlays, SENTINEL
    message: dict[str, Any] = choices[0].get("message", {})
    content: Any = message.get("content", "")
    if not isinstance(content, list):
        text_val: str = content if isinstance(content, str) else SENTINEL
        return response_overlays, text_val
    stripped: list[dict[str, Any]] = []
    text_parts: list[str] = []
    for part in content:
        if part.get("type") == "actions":
            for act in part.get("actions", []):
                if act.get("type") == "overlay":
                    response_overlays.append(act)
                else:
                    _dispatch_physical(act, region, request_id, agent)
        else:
            stripped.append(part)
            if part.get("type") == "text":
                text_parts.append(part.get("text", ""))
    message["content"] = stripped
    text: str = "\n".join(text_parts) if text_parts else SENTINEL
    return response_overlays, text


def _annotate_via_chrome(
    rid: str, raw_b64: str, overlays: list[dict[str, Any]],
    model: str, agent: str, request_text: str,
) -> str | None:
    slot_ref: dict[str, Any] = {"event": threading.Event(), "result": SENTINEL, "ts": time.time()}
    with _pending_lock:
        _pending[rid] = slot_ref
    env: dict[str, Any] = _envelope("annotate", rid, agent, model, request_text=request_text, raw_b64=raw_b64, overlays=overlays)
    _sse_push("annotate", env)
    _log("annotate_sent", request_id=rid, agent=agent, overlays=len(overlays), has_image=(raw_b64 != SENTINEL))
    got_result: bool = slot_ref["event"].wait(timeout=CFG.annotate_timeout)
    if not got_result:
        _log("annotate_timeout", request_id=rid, agent=agent)
        return None
    _log("annotate_received", request_id=rid, agent=agent)
    return slot_ref["result"]


def _select_region() -> str:
    proc: subprocess.CompletedProcess[bytes] = subprocess.run(
        [sys.executable, str(WIN32_PATH), "select_region"], capture_output=True,
    )
    if proc.returncode != 0:
        _log("select_region_failed", returncode=proc.returncode,
             stderr=proc.stderr.decode(errors="replace"))
        return SENTINEL
    return proc.stdout.decode().strip()


def _tandem_select() -> tuple[str, float]:
    print("Select capture region...")
    _log("select_region_prompt")
    region: str = _select_region()
    if region == SENTINEL:
        _log("select_region_empty")
        return SENTINEL, 1.0
    print(f"Region: {region}")
    _log("select_region_done", region=region)
    print("Select horizontal scale reference...")
    _log("select_scale_prompt")
    scale_region: str = _select_region()
    if scale_region == SENTINEL:
        _log("select_scale_empty")
        return region, 1.0
    parts: list[str] = scale_region.split(",")
    x1: int = int(parts[0])
    x2: int = int(parts[2])
    scale: float = abs(x2 - x1) / 1000.0
    print(f"Scale: {scale:.4f}")
    _log("select_scale_done", scale=scale)
    return region, scale


class PanelHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_: Any) -> None:
        pass

    def _cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")

    def _json(self, code: int, data: dict[str, Any]) -> None:
        body: bytes = json.dumps(data, separators=(",", ":")).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def _parse_body(self, body: bytes) -> dict[str, Any] | None:
        try:
            return json.loads(body)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            _log("json_parse_error", error=str(exc))
            self._json(400, {"error": "bad json"})
            return None

    def _serve_sse(self, q: queue.Queue[bytes | None], on_cleanup: Any) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self._cors()
        self.end_headers()
        connected_env: dict[str, Any] = _envelope("connected", SENTINEL, SENTINEL, SENTINEL)
        self.wfile.write(f"event: connected\ndata: {json.dumps(connected_env, separators=(',', ':'))}\n\n".encode())
        self.wfile.flush()
        _log("sse_connect", client=str(self.client_address))
        try:
            while True:
                try:
                    chunk: bytes | None = q.get(timeout=CFG.sse_keepalive_interval)
                except queue.Empty:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                    continue
                if chunk is None:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        finally:
            on_cleanup()
            _log("sse_disconnect", client=str(self.client_address))

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._cors()
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:
        path: str = self.path.split("?")[0]
        if path == "/":
            body: bytes = PANEL_HTML.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self._cors()
            self.end_headers()
            self.wfile.write(body)
        elif path == "/ready":
            self._json(200, {"ok": True, "region": _startup_region, "scale": _startup_scale})
        elif path == "/events":
            q: queue.Queue[bytes | None] = queue.Queue(maxsize=CFG.max_sse_queue_size)
            with _sse_lock:
                _sse_queues.append(q)

            def cleanup() -> None:
                with _sse_lock:
                    try:
                        _sse_queues.remove(q)
                    except ValueError:
                        pass

            self._serve_sse(q, cleanup)
        elif path == "/agent-events":
            params: dict[str, list[str]] = parse_qs(urlparse(self.path).query)
            agent_name: str = params.get("agent", [SENTINEL])[0]
            if agent_name == SENTINEL:
                self._json(400, {"error": "agent parameter required"})
                return
            q_agent: queue.Queue[bytes | None] = queue.Queue(maxsize=CFG.max_sse_queue_size)
            with _agent_sse_lock:
                if agent_name not in _agent_sse_queues:
                    _agent_sse_queues[agent_name] = []
                _agent_sse_queues[agent_name].append(q_agent)

            def cleanup_agent() -> None:
                with _agent_sse_lock:
                    agent_list: list[queue.Queue[bytes | None]] = _agent_sse_queues.get(agent_name, [])
                    try:
                        agent_list.remove(q_agent)
                    except ValueError:
                        pass

            self._serve_sse(q_agent, cleanup_agent)
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self) -> None:
        path: str = self.path.split("?")[0]
        length: int = int(self.headers.get("Content-Length", 0))
        body: bytes = self.rfile.read(length) if length else b""

        if path == "/v1/chat/completions":
            req_body: dict[str, Any] | None = self._parse_body(body)
            if req_body is None:
                return

            required_fields: list[str] = ["region", "agent", "capture_size", "recipients", "scale", "model", "messages"]
            for field in required_fields:
                if field not in req_body:
                    _log("missing_required_field", field=field)
                    self._json(400, {"error": f"missing required field: {field}"})
                    return

            region: str = req_body.pop("region")
            agent: str = req_body.pop("agent")
            capture_size: list[int] = req_body.pop("capture_size")
            recipients: list[str] = req_body.pop("recipients")
            req_body.pop("scale")
            model: str = req_body["model"]

            rid: str = str(uuid.uuid4())
            t_req: float = time.time()
            messages: list[Any] = req_body["messages"]

            _log("request_start", request_id=rid, agent=agent, model=model, recipients=recipients)

            try:
                overlays, raw_b64, request_text, has_forwardable = _process_content_parts(
                    messages, region, capture_size, rid, agent
                )
            except CaptureError as exc:
                _log("request_capture_error", request_id=rid, agent=agent, error=str(exc))
                self._json(502, {"request_id": rid, "error": str(exc)})
                return

            for recipient in recipients:
                env: dict[str, Any] = _envelope("routed_request", rid, agent, model, request_text=request_text)
                _agent_sse_push(recipient, "routed_request", env)
                _log("routed_request", request_id=rid, agent=agent, recipient=recipient)

            if not has_forwardable:
                _log("request_action_only", request_id=rid, agent=agent)
                done_env: dict[str, Any] = _envelope("vlm_done", rid, agent, model)
                _sse_push("vlm_done", done_env)
                for recipient in recipients:
                    resp_env: dict[str, Any] = _envelope("routed_response", rid, agent, model)
                    _agent_sse_push(recipient, "routed_response", resp_env)
                self._json(200, {"request_id": rid, "choices": [{"message": {"content": SENTINEL}}]})
                return

            annotated_b64: str | None = _annotate_via_chrome(rid, raw_b64, overlays, model, agent, request_text)

            if annotated_b64 is None:
                _log("request_timeout", request_id=rid, agent=agent)
                self._json(504, {"request_id": rid, "error": "annotate timeout"})
                return

            if annotated_b64 != SENTINEL and raw_b64 != SENTINEL:
                for msg in messages:
                    content: Any = msg.get("content", "")
                    if not isinstance(content, list):
                        continue
                    for part in content:
                        if part.get("type") == "image_url":
                            part["image_url"]["url"] = f"data:image/png;base64,{annotated_b64}"

            fwd_body: bytes = json.dumps(req_body, separators=(",", ":")).encode()
            fwd_req: urllib.request.Request = urllib.request.Request(
                CFG.vlm_url, data=fwd_body,
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(fwd_req, timeout=CFG.vlm_timeout) as resp:
                    resp_bytes: bytes = resp.read()
                resp_obj: dict[str, Any] = json.loads(resp_bytes)

                response_overlays, text = _process_response_actions(resp_obj, region, rid, agent)

                if response_overlays and annotated_b64 != SENTINEL:
                    resp_rid: str = str(uuid.uuid4())
                    resp_annotated: str | None = _annotate_via_chrome(
                        resp_rid, annotated_b64, response_overlays, model, agent, SENTINEL,
                    )
                    if resp_annotated is not None and resp_annotated != SENTINEL:
                        annotated_b64 = resp_annotated

                duration_ms: int = round((time.time() - t_req) * 1000)
                _log("request_done", request_id=rid, agent=agent, model=model,
                     duration_ms=duration_ms, text_len=len(text))

                done_env = _envelope("vlm_done", rid, agent, model,
                                     text=text, annotated_b64=annotated_b64)
                _sse_push("vlm_done", done_env)

                for recipient in recipients:
                    resp_env = _envelope("routed_response", rid, agent, model, text=text)
                    _agent_sse_push(recipient, "routed_response", resp_env)
                    _log("routed_response", request_id=rid, agent=agent, recipient=recipient)

                resp_obj["request_id"] = rid
                self._json(200, resp_obj)
            except Exception as exc:
                _log("request_vlm_error", request_id=rid, agent=agent, error=str(exc))
                err_env: dict[str, Any] = _envelope("vlm_done", rid, agent, model,
                                                     text=f"ERROR: {exc}",
                                                     annotated_b64=annotated_b64 if annotated_b64 is not None else SENTINEL)
                _sse_push("vlm_done", err_env)
                self._json(502, {"request_id": rid, "error": str(exc)})

        elif path == "/result":
            data: dict[str, Any] | None = self._parse_body(body)
            if data is None:
                return
            rid_val: str = data.get("request_id", SENTINEL)
            annotated: str = data.get("annotated_b64", SENTINEL)
            with _pending_lock:
                slot: dict[str, Any] | None = _pending.pop(rid_val, None)
                stale: list[str] = [k for k, v in _pending.items() if time.time() - v["ts"] > 30.0]
                for k in stale:
                    _pending.pop(k)
            if slot:
                slot["result"] = annotated
                slot["event"].set()
                _log("result_received", request_id=rid_val, annotated_size=len(annotated))
                self._json(200, {"ok": True})
            else:
                _log("result_unknown_rid", request_id=rid_val)
                self._json(404, {"error": "unknown request_id"})

        elif path == "/panel-log":
            data = self._parse_body(body)
            if data is None:
                return
            _log("panel_js", **data)
            self._json(200, {"ok": True})

        else:
            self._json(404, {"error": "not found"})


def _handle_server_error(request: Any, client_address: Any) -> None:
    _log("server_handler_error", error=str(sys.exc_info()[1]),
         client=str(client_address))


def start(host: str = CFG.host, port: int = CFG.port) -> http.server.ThreadingHTTPServer:
    server: http.server.ThreadingHTTPServer = http.server.ThreadingHTTPServer((host, port), PanelHandler)
    server.handle_error = _handle_server_error
    _log("server_start", host=host, port=port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


if __name__ == "__main__":
    _startup_region, _startup_scale = _tandem_select()
    if _startup_region == SENTINEL:
        print("No region selected, exiting.")
        raise SystemExit(1)
    _log("startup", region=_startup_region, scale=_startup_scale)
    print(f"Region: {_startup_region}  Scale: {_startup_scale:.4f}")
    srv: http.server.ThreadingHTTPServer = start()
    print(f"Panel running on http://{CFG.host}:{CFG.port}")
    brain_procs: list[subprocess.Popen[bytes]] = []
    brain_files: list[str] = ["chess_eye.py", "chess_mind.py", "chess_hand.py"]
    for brain_file in brain_files:
        brain_path: Path = HERE / brain_file
        if brain_path.exists():
            proc: subprocess.Popen[bytes] = subprocess.Popen(
                [sys.executable, str(brain_path), "--region", _startup_region, "--scale", str(_startup_scale)],
            )
            _log("brain_launched", file=brain_file, pid=proc.pid)
            print(f"Launched {brain_file} pid={proc.pid}")
            brain_procs.append(proc)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for p in brain_procs:
            p.terminate()
