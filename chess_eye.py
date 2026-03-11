import json
import sys
import time
import urllib.request
from dataclasses import dataclass


SENTINEL: str = "NONE"
NORM: int = 1000


@dataclass(frozen=True, slots=True)
class EyeConfig:
    panel_url: str = "http://127.0.0.1:1236/v1/chat/completions"
    model: str = "qwen3.5-vl"
    agent: str = "chess_eye"
    region: str = SENTINEL
    scale: float = 1.0
    capture_width: int = 640
    capture_height: int = 640
    temperature: float = 0.3
    max_tokens: int = 60
    loop_delay: float = 6.0
    request_timeout: float = 120.0
    grid_size: int = 8
    grid_color: str = "rgba(0,255,200,0.95)"
    grid_stroke_width: int = 4
    recipient: str = "chess_mind"


SYSTEM_PROMPT: str = """You output raw JSON only. No markdown. No backticks. No explanation."""

USER_PROMPT: str = """Grid has 8 columns (0=left to 7=right) and 8 rows (0=top to 7=bottom). What is the best move? Reply ONLY: {"from_x":C,"from_y":R,"to_x":C,"to_y":R}"""


def _parse_args() -> EyeConfig:
    cfg: EyeConfig = EyeConfig()
    args: list[str] = sys.argv[1:]
    region: str = cfg.region
    scale: float = cfg.scale
    for i in range(len(args)):
        if args[i] == "--region" and i + 1 < len(args):
            region = args[i + 1]
        if args[i] == "--scale" and i + 1 < len(args):
            scale = float(args[i + 1])
    return EyeConfig(
        panel_url=cfg.panel_url, model=cfg.model, agent=cfg.agent,
        region=region, scale=scale,
        capture_width=cfg.capture_width, capture_height=cfg.capture_height,
        temperature=cfg.temperature, max_tokens=cfg.max_tokens,
        loop_delay=cfg.loop_delay, request_timeout=cfg.request_timeout,
        grid_size=cfg.grid_size, grid_color=cfg.grid_color,
        grid_stroke_width=cfg.grid_stroke_width, recipient=cfg.recipient,
    )


def _make_grid_overlays(grid_size: int, color: str, stroke_width: int) -> list[dict]:
    overlays: list[dict] = []
    step: int = NORM // grid_size
    for i in range(grid_size + 1):
        pos: int = i * step
        overlays.append({
            "type": "overlay",
            "points": [[pos, 0], [pos, NORM]],
            "closed": False,
            "stroke": color,
            "stroke_width": stroke_width,
        })
        overlays.append({
            "type": "overlay",
            "points": [[0, pos], [NORM, pos]],
            "closed": False,
            "stroke": color,
            "stroke_width": stroke_width,
        })
    return overlays


def main() -> None:
    cfg: EyeConfig = _parse_args()
    print(f"chess_eye started region={cfg.region} scale={cfg.scale}")
    grid_overlays: list[dict] = _make_grid_overlays(cfg.grid_size, cfg.grid_color, cfg.grid_stroke_width)
    while True:
        body: dict = {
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
                {"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": ""}},
                    {"type": "actions", "actions": grid_overlays},
                    {"type": "text", "text": USER_PROMPT},
                ]},
            ],
        }
        try:
            req: urllib.request.Request = urllib.request.Request(
                cfg.panel_url,
                data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=cfg.request_timeout) as resp:
                resp_data: dict = json.loads(resp.read())
                print(f"chess_eye request_id={resp_data.get('request_id', SENTINEL)}")
        except Exception as e:
            print(f"chess_eye error: {e}")
        time.sleep(cfg.loop_delay)


if __name__ == "__main__":
    main()
