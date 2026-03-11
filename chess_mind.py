import json
import sys
import threading
import time
import urllib.request
from dataclasses import dataclass
from typing import Any


SENTINEL: str = "NONE"


@dataclass(frozen=True, slots=True)
class MindConfig:
    panel_url: str = "http://127.0.0.1:1236/v1/chat/completions"
    sse_url: str = "http://127.0.0.1:1236/agent-events?agent=chess_mind"
    model: str = "qwen3.5-vl"
    agent: str = "chess_mind"
    region: str = SENTINEL
    scale: float = 1.0
    capture_width: int = 1
    capture_height: int = 1
    temperature: float = 0.1
    max_tokens: int = 40
    request_timeout: float = 60.0
    sse_reconnect_delay: float = 1.0
    recipient: str = "chess_hand"


SYSTEM_PROMPT: str = """You extract chess moves from text. Output raw JSON only. No markdown. No backticks. No explanation."""

USER_PROMPT_TEMPLATE: str = """The following text contains a chess move. Extract it and reply ONLY with: {{"from_x":C,"from_y":R,"to_x":C,"to_y":R}} where C is column 0-7 and R is row 0-7. Text: {vlm_text}"""


def _parse_args() -> MindConfig:
    cfg: MindConfig = MindConfig()
    args: list[str] = sys.argv[1:]
    region: str = cfg.region
    scale: float = cfg.scale
    for i in range(len(args)):
        if args[i] == "--region" and i + 1 < len(args):
            region = args[i + 1]
        if args[i] == "--scale" and i + 1 < len(args):
            scale = float(args[i + 1])
    return MindConfig(
        panel_url=cfg.panel_url, sse_url=cfg.sse_url,
        model=cfg.model, agent=cfg.agent,
        region=region, scale=scale,
        capture_width=cfg.capture_width, capture_height=cfg.capture_height,
        temperature=cfg.temperature, max_tokens=cfg.max_tokens,
        request_timeout=cfg.request_timeout,
        sse_reconnect_delay=cfg.sse_reconnect_delay,
        recipient=cfg.recipient,
    )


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
    cfg: MindConfig = _parse_args()
    print(f"chess_mind started region={cfg.region} scale={cfg.scale}")
    busy: threading.Lock = threading.Lock()

    def handle_response(data: dict[str, Any]) -> None:
        text: str = data.get("text", SENTINEL)
        if text == SENTINEL:
            return
        if not busy.acquire(blocking=False):
            print("chess_mind busy, skipping")
            return
        try:
            print(f"chess_mind received raw: {text[:100]}")
            user_prompt: str = USER_PROMPT_TEMPLATE.format(vlm_text=text)
            body: dict[str, Any] = {
                "model": cfg.model,
                "agent": cfg.agent,
                "region": cfg.region,
                "scale": cfg.scale,
                "capture_size": [cfg.capture_width, cfg.capture_height],
                "recipients": [cfg.recipient],
                "temperature": cfg.temperature,
                "max_tokens": cfg.max_tokens,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
            }
            req: urllib.request.Request = urllib.request.Request(
                cfg.panel_url,
                data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=cfg.request_timeout) as resp:
                resp_data: dict[str, Any] = json.loads(resp.read())
                print(f"chess_mind cleaned request_id={resp_data.get('request_id', SENTINEL)}")
        except Exception as e:
            print(f"chess_mind error: {e}")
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
