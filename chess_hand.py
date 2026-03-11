import json
import sys
import threading
import time
import urllib.request
from dataclasses import dataclass
from typing import Any


SENTINEL: str = "NONE"
NORM: int = 1000


@dataclass(frozen=True, slots=True)
class HandConfig:
    panel_url: str = "http://127.0.0.1:1236/v1/chat/completions"
    sse_url: str = "http://127.0.0.1:1236/agent-events?agent=chess_hand"
    model: str = "qwen3.5-vl"
    agent: str = "chess_hand"
    region: str = SENTINEL
    scale: float = 1.0
    grid_size: int = 8
    capture_width: int = 1
    capture_height: int = 1
    request_timeout: float = 30.0
    sse_reconnect_delay: float = 1.0


def _parse_args() -> HandConfig:
    cfg: HandConfig = HandConfig()
    args: list[str] = sys.argv[1:]
    region: str = cfg.region
    scale: float = cfg.scale
    for i in range(len(args)):
        if args[i] == "--region" and i + 1 < len(args):
            region = args[i + 1]
        if args[i] == "--scale" and i + 1 < len(args):
            scale = float(args[i + 1])
    return HandConfig(
        panel_url=cfg.panel_url, sse_url=cfg.sse_url,
        model=cfg.model, agent=cfg.agent,
        region=region, scale=scale,
        grid_size=cfg.grid_size,
        capture_width=cfg.capture_width, capture_height=cfg.capture_height,
        request_timeout=cfg.request_timeout,
        sse_reconnect_delay=cfg.sse_reconnect_delay,
    )


def _grid_to_norm(col: int, row: int, grid_size: int) -> tuple[int, int]:
    step: int = NORM // grid_size
    return col * step + step // 2, row * step + step // 2


def _sse_listen(url: str, event_name: str, callback: Any, reconnect_delay: float) -> None:
    while True:
        try:
            with urllib.request.urlopen(url, timeout=6000.0) as resp:
                current_event: str = ""
                for raw_line in resp:
                    line: str = raw_line.decode().rstrip("\r\n")
                    if line.startswith("event: "):
                        current_event = line[7:]
                    elif line.startswith("data: "):
                        if current_event == event_name:
                            try:
                                callback(json.loads(line[6:]))
                            except Exception:
                                pass
                        current_event = ""
        except Exception:
            time.sleep(reconnect_delay)


def main() -> None:
    cfg: HandConfig = _parse_args()
    print(f"chess_hand started region={cfg.region} scale={cfg.scale}")
    busy: threading.Lock = threading.Lock()

    def handle_response(data: dict[str, Any]) -> None:
        text: str = data.get("text", SENTINEL)
        if text == SENTINEL:
            return
        if not busy.acquire(blocking=False):
            print("chess_hand busy, skipping")
            return
        try:
            move: dict[str, Any] = json.loads(text)
            from_col: int = int(move["from_x"])
            from_row: int = int(move["from_y"])
            to_col: int = int(move["to_x"])
            to_row: int = int(move["to_y"])
            from_x, from_y = _grid_to_norm(from_col, from_row, cfg.grid_size)
            to_x, to_y = _grid_to_norm(to_col, to_row, cfg.grid_size)
            print(f"chess_hand drag: ({from_col},{from_row})->({to_col},{to_row}) norm: ({from_x},{from_y})->({to_x},{to_y})")
            body: dict[str, Any] = {
                "model": cfg.model,
                "agent": cfg.agent,
                "region": cfg.region,
                "scale": cfg.scale,
                "capture_size": [cfg.capture_width, cfg.capture_height],
                "recipients": [],
                "messages": [{"role": "user", "content": [{"type": "actions", "actions": [{
                    "type": "drag",
                    "x1": from_x, "y1": from_y,
                    "x2": to_x, "y2": to_y,
                }]}]}],
            }
            req: urllib.request.Request = urllib.request.Request(
                cfg.panel_url,
                data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=cfg.request_timeout) as resp:
                resp_data: dict[str, Any] = json.loads(resp.read())
                print(f"chess_hand executed request_id={resp_data.get('request_id', SENTINEL)}")
        except Exception as e:
            print(f"chess_hand error: {e}")
        finally:
            busy.release()

    threading.Thread(
        target=_sse_listen,
        args=(cfg.sse_url, "routed_response", handle_response, cfg.sse_reconnect_delay),
        daemon=True,
    ).start()
    while True:
        time.sleep(3600.0)


if __name__ == "__main__":
    main()
