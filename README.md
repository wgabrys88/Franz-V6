

```markdown
# Franz Swarm Plumbing System

## Overview

Three independent plumbing files forming a transparent request-response pipeline between AI brains and a VLM (Vision Language Model) server. The system captures screens, renders overlays in Chrome, dispatches physical actions to Windows, and routes messages between agents.

The plumbing is a state machine. Correct input always produces correct output. Incorrect input produces failure. There are no fallbacks, no defaults, no silent recovery. Every field in every message is always explicitly set.

**Plumbing files:**
- `win32.py` — Windows 11 screen capture and input automation subprocess
- `panel.py` — HTTP server, SSE event bus, VLM proxy, annotation coordinator
- `panel.html` — Browser-based dashboard and canvas annotation renderer

**Example brain files (chess):**
- `chess_eye.py` — Captures board with grid overlay, asks VLM for best move
- `chess_mind.py` — Receives raw VLM text, re-asks VLM for clean JSON extraction
- `chess_hand.py` — Receives clean move JSON, executes drag action on screen

---

## Architecture

The plumbing does not know what brains exist or what they do. Brains are external consumers of the plumbing HTTP and SSE APIs. The chess brain files are one example of a multi-agent system built on top of the plumbing.

**Sentinel:** Every field in every message is always set. Fields with no payload carry the string `NONE`. There are no empty strings, no nulls, no implicit defaults anywhere in the protocol.

---

## Independent Usage

### win32.py (standalone)

Runs as a CLI subprocess. No imports from panel.py or panel.html. Requires Windows 11 and Python 3.13.

```
python win32.py capture --region NONE --width 640 --height 640 > screenshot.png
python win32.py click --pos 500,500 --region NONE
python win32.py type_text --text "hello"
python win32.py press_key --key enter
python win32.py hotkey --keys ctrl+c
python win32.py scroll_up --pos 500,500 --region NONE --clicks 3
python win32.py scroll_down --pos 500,500 --region NONE --clicks 3
python win32.py double_click --pos 500,500 --region NONE
python win32.py right_click --pos 500,500 --region NONE
python win32.py drag --from_pos 400,400 --to_pos 600,600 --region NONE
python win32.py cursor_pos --region NONE
python win32.py select_region
```

Every command requires ALL its arguments. No optional arguments exist. `--region NONE` means full screen. Exit code 0 means success. Any nonzero exit code means failure with explanation on stderr.

### panel.py (standalone server)

Runs as an HTTP server. Requires panel.html in the same directory for the `/` endpoint. Requires win32.py in the same directory for capture and action dispatch.

```
python panel.py
```

Interactive startup: prompts for region selection and scale reference via win32.py select_region. After startup, launches any brain files found in the same directory (chess_eye.py, chess_mind.py, chess_hand.py) with `--region` and `--scale` arguments.

Or as library:

```python
import panel
server = panel.start(host="127.0.0.1", port=1236)
```

### panel.html (standalone page)

Can be opened directly as a file in Chrome (`file:///path/to/panel.html`) for development. When opened as file, connects to `http://127.0.0.1:1236`. When served by panel.py, connects to the serving origin. Renders all state from SSE events. Makes no assumptions about what agents exist. Creates panes dynamically.

---

## Protocol Constants

| Constant | Value | Meaning |
|----------|-------|---------|
| `SENTINEL` | `"NONE"` | Field has no payload for this message |
| `NORM` | `1000` | Normalized coordinate space (0-1000) |
| `EXIT_OK` | `0` | Subprocess success |
| `EXIT_CANCEL` | `2` | User cancelled region selection |

---

## Win32 CLI Protocol

Panel.py spawns win32.py as a subprocess. Communication is via command-line arguments (input), stdout (output), stderr (errors), and exit code (status).

### Command Table

| Command | Required Arguments | Stdout Output | Exit 0 | Exit nonzero |
|---------|-------------------|---------------|--------|-------------|
| `capture` | `--region` `--width` `--height` | PNG bytes | Success | stderr: reason |
| `click` | `--pos` `--region` | (none) | Success | stderr: reason |
| `double_click` | `--pos` `--region` | (none) | Success | stderr: reason |
| `right_click` | `--pos` `--region` | (none) | Success | stderr: reason |
| `type_text` | `--text` | (none) | Success | stderr: reason |
| `press_key` | `--key` | (none) | Success | stderr: reason |
| `hotkey` | `--keys` | (none) | Success | stderr: reason |
| `scroll_up` | `--pos` `--region` `--clicks` | (none) | Success | stderr: reason |
| `scroll_down` | `--pos` `--region` `--clicks` | (none) | Success | stderr: reason |
| `drag` | `--from_pos` `--to_pos` `--region` | (none) | Success | stderr: reason |
| `cursor_pos` | `--region` | `x,y\n` norm coords | Success | stderr: reason |
| `select_region` | (none) | `x1,y1,x2,y2\n` or `NONE` | Success | exit 2: cancelled |

### Argument Formats

- `--pos`: `x,y` where x and y are 0-1000 normalized integers
- `--region`: `x1,y1,x2,y2` normalized or `NONE` for full screen
- `--from_pos` / `--to_pos`: same as `--pos`
- `--width` / `--height`: positive integers (pixel dimensions)
- `--clicks`: positive integer
- `--text`: arbitrary string
- `--key`: key name from VK_MAP (e.g., `enter`, `f5`, `a`, `1`)
- `--keys`: key combination with `+` separator (e.g., `ctrl+shift+a`)

---

## Brain-to-Panel HTTP Protocol

### POST /v1/chat/completions

**All 7 fields required. No defaults. Missing field returns 400.**

#### Request Body

```json
{
    "region": "100,200,800,900",
    "agent": "scout",
    "capture_size": [640, 640],
    "recipients": ["thinker"],
    "scale": 0.7,
    "model": "qwen-vl-2b",
    "messages": [
        {
            "role": "system",
            "content": "You are a screen analyzer."
        },
        {
            "role": "user",
            "content": [
                {
                    "type": "image_url",
                    "image_url": {"url": ""}
                },
                {
                    "type": "text",
                    "text": "What do you see?"
                },
                {
                    "type": "actions",
                    "actions": [
                        {"type": "click", "x": 500, "y": 500},
                        {"type": "overlay", "points": [[100,100],[900,100],[900,900],[100,900]], "closed": true, "stroke": "#ff0000", "stroke_width": 2, "fill": "rgba(255,0,0,0.1)"}
                    ]
                }
            ]
        }
    ]
}
```

| Field | Type | Required | Values |
|-------|------|----------|--------|
| `region` | string | YES | `"x1,y1,x2,y2"` or `"NONE"` |
| `agent` | string | YES | Agent name identifier |
| `capture_size` | [int, int] | YES | `[width, height]` pixels |
| `recipients` | string[] | YES | Agent names to route to, `[]` if none |
| `scale` | float | YES | Scale factor (stripped before VLM forward) |
| `model` | string | YES | Model identifier for VLM |
| `messages` | array | YES | OpenAI-compatible messages array |

#### Action Object Schemas

| Action Type | Required Fields |
|-------------|----------------|
| `click` | `type`, `x`, `y` |
| `double_click` | `type`, `x`, `y` |
| `right_click` | `type`, `x`, `y` |
| `drag` | `type`, `x1`, `y1`, `x2`, `y2` |
| `type_text` | `type`, `text` |
| `press_key` | `type`, `key` |
| `hotkey` | `type`, `keys` |
| `scroll_up` | `type`, `x`, `y`, `clicks` |
| `scroll_down` | `type`, `x`, `y`, `clicks` |
| `cursor_pos` | `type` |
| `overlay` | `type`, `points` (optional: `closed`, `stroke`, `stroke_width`, `fill`) |

#### Success Response (200)

```json
{
    "request_id": "uuid-string",
    "choices": [
        {
            "message": {
                "content": "I see a chess board with pieces..."
            }
        }
    ]
}
```

#### Action-Only Response (200)

When messages contain only actions and no forwardable content:

```json
{
    "request_id": "uuid-string",
    "choices": [
        {
            "message": {
                "content": "NONE"
            }
        }
    ]
}
```

#### Error Responses

| Code | Condition | Body |
|------|-----------|------|
| 400 | Missing required field | `{"error": "missing required field: region"}` |
| 400 | Malformed JSON | `{"error": "bad json"}` |
| 502 | Capture subprocess failed | `{"request_id": "...", "error": "capture subprocess failed: rc=1"}` |
| 502 | VLM unreachable or error | `{"request_id": "...", "error": "..."}` |
| 504 | Annotation timeout (3s) | `{"request_id": "...", "error": "annotate timeout"}` |

### POST /result

Used by panel.html to return annotated images.

```json
{
    "request_id": "uuid-string",
    "annotated_b64": "iVBORw0KGgo..."
}
```

`annotated_b64` is `"NONE"` when no image was provided.

### POST /panel-log

Used by panel.html to send client-side log entries.

```json
{
    "level": "info",
    "msg": "sse_connected",
    "ts": 1718625296789
}
```

### GET /

Returns panel.html file.

### GET /ready

```json
{
    "ok": true,
    "region": "100,200,800,900",
    "scale": 0.7
}
```

### GET /events

SSE stream for the dashboard. All events carry the 9-field envelope.

### GET /agent-events?agent=NAME

Per-agent SSE stream for brain-to-brain routing. Same envelope format.

---

## SSE Envelope

Every SSE event from panel.py uses this exact schema. No exceptions. No extra fields. No missing fields.

```json
{
    "event": "vlm_done",
    "request_id": "uuid-string",
    "agent": "scout",
    "model": "qwen-vl-2b",
    "request_text": "What do you see?",
    "text": "I see a chess board.",
    "raw_b64": "NONE",
    "annotated_b64": "iVBORw0KGgo...",
    "overlays": []
}
```

| Field | Type | Always Present | Sentinel |
|-------|------|---------------|----------|
| `event` | string | YES | (always meaningful) |
| `request_id` | string | YES | `"NONE"` |
| `agent` | string | YES | `"NONE"` |
| `model` | string | YES | `"NONE"` |
| `request_text` | string | YES | `"NONE"` |
| `text` | string | YES | `"NONE"` |
| `raw_b64` | string | YES | `"NONE"` |
| `annotated_b64` | string | YES | `"NONE"` |
| `overlays` | array | YES | `[]` |

String fields use `NONE` as sentinel. List fields use `[]` as sentinel. Both are explicit. No field is ever missing or undefined.

### SSE Event Types

| Event | Source | Destination | Meaning |
|-------|--------|-------------|---------|
| `connected` | panel.py | /events, /agent-events | SSE stream established |
| `annotate` | panel.py | /events (panel.html) | Request to render overlays on image |
| `vlm_done` | panel.py | /events (panel.html) | VLM response complete |
| `routed_request` | panel.py | /agent-events (brain) | Request forwarded to recipient agent |
| `routed_response` | panel.py | /agent-events (brain) | Response forwarded to recipient agent |

---

## Log Format

File: `panel.txt` (plain text, pipe-delimited)

```
2025-06-17T12:34:56.789 | request_start | agent=scout | model=qwen-vl | recipients=['thinker'] | request_id=abc-123
2025-06-17T12:34:56.823 | capture_done | agent=scout | request_id=abc-123 | size=48232
2025-06-17T12:34:56.830 | action_dispatch | action_type=click | agent=scout | request_id=abc-123
2025-06-17T12:34:57.100 | annotate_sent | agent=scout | has_image=True | overlays=2 | request_id=abc-123
2025-06-17T12:34:57.200 | annotate_received | agent=scout | request_id=abc-123
2025-06-17T12:34:59.500 | request_done | agent=scout | duration_ms=2711 | model=qwen-vl | request_id=abc-123 | text_len=45
```

Format: `ISO_TIMESTAMP | EVENT_NAME | key=value | key=value | ...`

Keys are sorted alphabetically within each line. Any tool, AI, or grep can parse this format.

### Log Events

| Event | When | Key Fields |
|-------|------|-----------|
| `startup` | Server starts | `region`, `scale` |
| `server_start` | HTTP server binds | `host`, `port` |
| `brain_launched` | Brain subprocess spawned | `file`, `pid` |
| `select_region_prompt` | Interactive region prompt | |
| `select_region_done` | Region selected | `region` |
| `select_region_empty` | No region selected | |
| `select_region_failed` | Subprocess failed | `returncode`, `stderr` |
| `select_scale_prompt` | Interactive scale prompt | |
| `select_scale_done` | Scale computed | `scale` |
| `select_scale_empty` | No scale selected | |
| `sse_connect` | SSE client connects | `client` |
| `sse_disconnect` | SSE client disconnects | `client` |
| `sse_queue_full` | SSE consumer buffer overflow | |
| `request_start` | Brain sends request | `request_id`, `agent`, `model`, `recipients` |
| `missing_required_field` | Request missing field | `field` |
| `json_parse_error` | Malformed JSON body | `error` |
| `capture_done` | Screenshot captured | `request_id`, `agent`, `size` |
| `capture_failed` | Capture subprocess error | `request_id`, `agent`, `returncode`, `stderr` |
| `capture_empty` | Capture returned no data | `request_id`, `agent` |
| `request_capture_error` | Capture failure aborts request | `request_id`, `agent`, `error` |
| `action_dispatch` | Physical action sent to win32 | `request_id`, `agent`, `action_type` |
| `win32_action_failed` | Win32 subprocess error | `request_id`, `agent`, `args`, `returncode`, `stderr` |
| `annotate_sent` | Annotation request pushed to SSE | `request_id`, `agent`, `overlays`, `has_image` |
| `annotate_timeout` | Chrome did not respond in 3s | `request_id`, `agent` |
| `annotate_received` | Chrome returned annotated image | `request_id`, `agent` |
| `result_received` | /result POST accepted | `request_id`, `annotated_size` |
| `result_unknown_rid` | /result POST for unknown request | `request_id` |
| `routed_request` | Request forwarded to recipient | `request_id`, `agent`, `recipient` |
| `routed_response` | Response forwarded to recipient | `request_id`, `agent`, `recipient` |
| `request_action_only` | No forwardable content | `request_id`, `agent` |
| `request_timeout` | Annotation timeout aborts request | `request_id`, `agent` |
| `request_done` | Full request cycle complete | `request_id`, `agent`, `model`, `duration_ms`, `text_len` |
| `request_vlm_error` | VLM call failed | `request_id`, `agent`, `error` |
| `server_handler_error` | Unhandled exception in handler | `error`, `client` |
| `panel_js` | Client-side log from panel.html | (varies) |

---

## Data Transparency

The plumbing performs exactly these transformations on data, and no others:

| Transformation | Where | Reason |
|----------------|-------|--------|
| BGRA to PNG encoding | win32.py `_bgra_to_png` | Screen buffer to standard format |
| BGRA crop | win32.py `_crop_bgra` | Region extraction |
| BGRA stretch | win32.py `_stretch_bgra` | Resize to requested dimensions (always applied) |
| PNG to base64 | panel.py `_capture` | Binary to HTTP-safe encoding |
| Overlay rendering onto image | panel.html `renderAnnotated` | Explicitly requested by brain via overlay actions |
| Action stripping from messages | panel.py `_process_content_parts` | Actions are dispatched, not forwarded to VLM |
| Action stripping from response | panel.py `_process_response_actions` | Response actions dispatched, not returned to brain |
| request_id injection into response | panel.py do_POST | Tracking field added to VLM response |
| Image URL replacement (empty to capture) | panel.py `_process_content_parts` | Empty URL filled with captured screenshot |
| Image URL replacement (raw to annotated) | panel.py do_POST | Raw screenshot replaced with annotated version for VLM |
| VLM response JSON re-serialization | panel.py do_POST | Required due to action stripping and request_id injection. Semantic equivalence guaranteed. Key order, float format, whitespace may differ from VLM output. |
| Plumbing fields stripped before VLM forward | panel.py do_POST | `region`, `agent`, `capture_size`, `recipients`, `scale` removed from body before sending to VLM |
| Multiple text parts joined for SSE display | panel.py `_process_response_actions` | SSE `text` field joins text parts with `\n`. HTTP response to brain preserves original VLM content structure. |

**No other transformations occur.** No truncation, no slicing, no character filtering, no re-encoding of text content.

---

## Chess Brain Pipeline

The chess brain files demonstrate a 3-agent pipeline built on top of the plumbing. The plumbing knows nothing about chess. The brains are domain-specific.

### Agent Roles

| Agent | File | Trigger | Action | Routes To |
|-------|------|---------|--------|-----------|
| `chess_eye` | chess_eye.py | Timer (6s loop) | Capture board + grid overlay + ask VLM for best move | `chess_mind` |
| `chess_mind` | chess_mind.py | SSE `routed_response` from eye | Re-ask VLM to extract clean JSON from raw response text | `chess_hand` |
| `chess_hand` | chess_hand.py | SSE `routed_response` from mind | Convert grid coords to norm coords, execute drag | (none) |

### Self-Swarm Adaptive Awareness

The mind agent exists to clean VLM output without Python regex or string parsing. The eye asks the VLM to analyze a chess board. The VLM may respond with markdown, extra text, or malformed JSON. Instead of parsing this in Python, the mind sends the raw text back to the VLM as a text-only prompt, asking it to extract the move into exact JSON format.

Two VLM passes for reliability:
1. **Eye pass:** VLM sees the annotated board image and produces analysis (possibly messy)
2. **Mind pass:** VLM sees only text and produces clean structured output

If the second pass also fails, `json.loads` in the hand raises an exception, the hand does nothing, and the next 6-second eye cycle starts a fresh capture. Natural recovery through the loop cycle, not through Python error handling.

### No Python Data Parsing in Brains

- Eye: sends image + prompt, receives VLM text, routes it unchanged
- Mind: sends text + prompt, receives VLM text, routes it unchanged
- Hand: does `json.loads(text)` on VLM-produced JSON (deserialization, not parsing) and coordinate arithmetic (grid position to normalized position)

No regex. No string slicing. No error correction in Python. The VLM corrects its own output through agent collaboration.

---

## Complete System Diagram

```mermaid
%%{init: {'theme': 'dark', 'themeVariables': {'primaryColor': '#4a9eff', 'primaryTextColor': '#e8e8f0', 'primaryBorderColor': '#2a2a35', 'lineColor': '#6b6b80', 'secondaryColor': '#16161a', 'tertiaryColor': '#1e1e24', 'edgeLabelBackground': '#0d0d0f', 'clusterBkg': '#16161a', 'clusterBorder': '#2a2a35', 'titleColor': '#e8e8f0', 'nodeTextColor': '#e8e8f0'}}}%%
flowchart TB
    subgraph EXTERNAL["EXTERNAL SYSTEMS"]
        VLM["VLM Server<br/>http://127.0.0.1:1235<br/>/v1/chat/completions<br/>OpenAI-compatible"]
        CHROME["Google Chrome<br/>Renders panel.html<br/>Canvas annotation"]
        SCREEN["Windows 11 Desktop<br/>Screen pixels + input devices"]
    end

    subgraph BRAINS["BRAIN PROCESSES (chess example)"]
        EYE["chess_eye.py<br/>Timer: 6s loop<br/>agent: chess_eye<br/>recipients: chess_mind"]
        MIND["chess_mind.py<br/>SSE listener: routed_response<br/>agent: chess_mind<br/>recipients: chess_hand"]
        HAND["chess_hand.py<br/>SSE listener: routed_response<br/>agent: chess_hand<br/>recipients: none"]
    end

    subgraph PANEL_PY["panel.py HTTP Server :1236"]
        direction TB
        ENTRY["do_POST /v1/chat/completions<br/>Validate 7 required fields:<br/>region, agent, capture_size,<br/>recipients, scale, model, messages"]
        VALIDATE{{"All 7 fields<br/>present?"}}
        STRIP["Strip plumbing fields:<br/>region, agent, capture_size,<br/>recipients, scale<br/>Body now has only model + messages<br/>+ any OpenAI-compatible fields"]
        PARSE_CONTENT["_process_content_parts()<br/>Single pass over messages:<br/>1. Extract overlays<br/>2. Dispatch physical actions<br/>3. Capture screen if url=empty<br/>4. Track request_text<br/>5. Determine has_forwardable"]
        CAPTURE_SUB["_capture()<br/>subprocess: win32.py capture<br/>--region --width --height<br/>Returns base64 PNG<br/>or raises CaptureError"]
        DISPATCH["_dispatch_physical()<br/>subprocess: win32.py command<br/>All args explicit<br/>--region always passed"]
        CHECK_FWD{{"has_forwardable?"}}
        ACTION_ONLY["Return 200<br/>content: NONE<br/>SSE: vlm_done<br/>Route NONE to recipients"]
        ANNOTATE_REQ["_annotate_via_chrome()<br/>1. Create pending slot with ts<br/>2. SSE push annotate event<br/>3. Wait 3s for /result POST<br/>4. Return annotated_b64 or None"]
        ANNOTATE_CHECK{{"Annotation<br/>returned?"}}
        TIMEOUT_RESP["Return 504<br/>annotate timeout"]
        REPLACE_IMG["Replace image URLs<br/>in messages with<br/>annotated base64"]
        FWD_VLM["Forward to VLM<br/>urllib POST to vlm_url<br/>timeout: 360s<br/>Body: model + messages only"]
        VLM_CHECK{{"VLM OK?"}}
        PROC_RESP["_process_response_actions()<br/>Strip action parts<br/>Dispatch physical actions<br/>Collect response overlays<br/>Join text parts for SSE"]
        RESP_OVERLAY{{"Response<br/>overlays?"}}
        RESP_ANNOTATE["Second _annotate_via_chrome()<br/>Re-annotate with response overlays"]
        FINAL_SSE["SSE push vlm_done<br/>text + annotated_b64<br/>Route to recipients"]
        FINAL_RESP["Return 200<br/>VLM response + request_id"]
        VLM_ERR["Return 502<br/>SSE vlm_done ERROR text"]

        RESULT_EP["do_POST /result<br/>Pop pending slot<br/>Cleanup stale slots >30s<br/>Set result, signal event"]
        PANEL_LOG_EP["do_POST /panel-log<br/>Forward to _log()"]
        EVENTS_EP["do_GET /events<br/>SSE stream for dashboard<br/>_serve_sse with keepalive"]
        AGENT_EVENTS_EP["do_GET /agent-events?agent=NAME<br/>Per-agent SSE stream<br/>_serve_sse with keepalive"]
        READY_EP["do_GET /ready<br/>region + scale JSON"]
        HTML_EP["do_GET /<br/>panel.html bytes"]

        SSE_PUSH["_sse_push()<br/>_push_to_queues()<br/>Envelope to all /events queues"]
        AGENT_SSE_PUSH["_agent_sse_push()<br/>_push_to_queues()<br/>Envelope to /agent-events<br/>for specific agent"]
        LOG["_log()<br/>panel.txt<br/>ISO_TS | EVENT | key=value"]
    end

    subgraph WIN32_PY["win32.py Subprocess"]
        direction TB
        W32_MAIN["main()<br/>SetProcessDpiAwareness<br/>_setup_bindings<br/>Parse command + all required args"]
        W32_CAPTURE["_do_capture()<br/>1. BitBlt full screen<br/>2. crop if region!=NONE<br/>3. stretch always<br/>4. BGRA to PNG<br/>5. stdout"]
        W32_CLICK["_click_at() helper<br/>SetCursorPos + mouse_event<br/>Used by click, double_click,<br/>right_click"]
        W32_TYPE["_do_type_text()<br/>VkKeyScanW per char<br/>keybd_event down/up<br/>Fails on unmappable char"]
        W32_KEY["_do_press_key()<br/>VK_MAP lookup<br/>Fails on unknown key"]
        W32_HOTKEY["_do_hotkey()<br/>Parse combo, resolve all VKs<br/>Fails on unknown component"]
        W32_SCROLL["_do_scroll()<br/>SetCursorPos + MOUSE_WHEEL"]
        W32_DRAG["_do_drag()<br/>Interpolated cursor movement<br/>LEFT_DOWN steps LEFT_UP"]
        W32_CURSOR["_do_cursor_pos()<br/>GetCursorPos to norm"]
        W32_SELECT["_do_select_region()<br/>Win32 overlay window<br/>Mouse drag selection"]
        W32_ERR["_err()<br/>stderr + exit(1)<br/>Every failure path"]
    end

    subgraph PANEL_HTML["panel.html Browser"]
        direction TB
        HTML_ES["EventSource /events<br/>Listens: connected,<br/>annotate, vlm_done"]
        HTML_ANNOTATE["annotate handler<br/>1. getOrCreatePane<br/>2. raw_b64!=NONE + overlays:<br/>   renderAnnotated (canvas)<br/>3. raw_b64!=NONE no overlays:<br/>   passthrough raw<br/>4. raw_b64==NONE:<br/>   post NONE result"]
        HTML_RENDER["renderAnnotated()<br/>OffscreenCanvas<br/>drawImage + drawPolygon<br/>convertToBlob PNG<br/>Return base64"]
        HTML_VLM_DONE["vlm_done handler<br/>Update pane text/image<br/>Add history chip<br/>Duration calculation"]
        HTML_POST["postResult()<br/>POST /result<br/>request_id + annotated_b64<br/>Error logged via plog"]
        HTML_PLOG["plog()<br/>POST /panel-log"]
        HTML_PANES["Dynamic pane grid<br/>One pane per agent<br/>Auto-created on first event"]
    end

    EYE -- "POST /v1/chat/completions<br/>{region, agent, capture_size,<br/>recipients:[chess_mind],<br/>scale, model, messages<br/>with image_url+grid overlays+prompt}" --> ENTRY
    MIND -- "POST /v1/chat/completions<br/>{region, agent, capture_size:[1,1],<br/>recipients:[chess_hand],<br/>scale, model, messages<br/>text-only prompt}" --> ENTRY
    HAND -- "POST /v1/chat/completions<br/>{region, agent, capture_size:[1,1],<br/>recipients:[],<br/>scale, model, messages<br/>action-only: drag}" --> ENTRY

    MIND -. "GET /agent-events?agent=chess_mind<br/>SSE: routed_response" .-> AGENT_EVENTS_EP
    HAND -. "GET /agent-events?agent=chess_hand<br/>SSE: routed_response" .-> AGENT_EVENTS_EP

    ENTRY --> VALIDATE
    VALIDATE -- "NO: 400" --> LOG
    VALIDATE -- "YES" --> STRIP
    STRIP --> PARSE_CONTENT

    PARSE_CONTENT -- "url==empty" --> CAPTURE_SUB
    PARSE_CONTENT -- "physical action" --> DISPATCH
    CAPTURE_SUB -- "subprocess" --> W32_MAIN
    W32_MAIN --> W32_CAPTURE
    W32_CAPTURE -- "PNG stdout or _err" --> CAPTURE_SUB
    CAPTURE_SUB -- "CaptureError" --> LOG
    DISPATCH -- "subprocess" --> W32_MAIN
    W32_MAIN --> W32_CLICK
    W32_MAIN --> W32_TYPE
    W32_MAIN --> W32_KEY
    W32_MAIN --> W32_HOTKEY
    W32_MAIN --> W32_SCROLL
    W32_MAIN --> W32_DRAG
    W32_MAIN --> W32_CURSOR

    W32_CAPTURE -- "BitBlt" --> SCREEN
    W32_CLICK -- "SetCursorPos+mouse_event" --> SCREEN
    W32_TYPE -- "keybd_event" --> SCREEN
    W32_KEY -- "keybd_event" --> SCREEN
    W32_HOTKEY -- "keybd_event" --> SCREEN
    W32_SCROLL -- "mouse_event WHEEL" --> SCREEN
    W32_DRAG -- "SetCursorPos+mouse_event" --> SCREEN
    W32_CURSOR -- "GetCursorPos" --> SCREEN

    W32_CLICK --> W32_ERR
    W32_TYPE --> W32_ERR
    W32_KEY --> W32_ERR
    W32_HOTKEY --> W32_ERR
    W32_CAPTURE --> W32_ERR

    PARSE_CONTENT --> CHECK_FWD
    CHECK_FWD -- "NO" --> ACTION_ONLY
    ACTION_ONLY --> SSE_PUSH
    ACTION_ONLY --> AGENT_SSE_PUSH
    ACTION_ONLY --> FINAL_RESP

    CHECK_FWD -- "YES" --> ANNOTATE_REQ
    ANNOTATE_REQ -- "SSE annotate" --> SSE_PUSH
    SSE_PUSH -- "chunk" --> EVENTS_EP
    EVENTS_EP -- "SSE stream" --> HTML_ES

    HTML_ES --> HTML_ANNOTATE
    HTML_ANNOTATE -- "overlays" --> HTML_RENDER
    HTML_RENDER --> HTML_POST
    HTML_ANNOTATE -- "passthrough" --> HTML_POST
    HTML_ANNOTATE -- "no image" --> HTML_POST
    HTML_POST -- "POST /result" --> RESULT_EP
    RESULT_EP -- "signal event" --> ANNOTATE_REQ

    ANNOTATE_REQ --> ANNOTATE_CHECK
    ANNOTATE_CHECK -- "None (3s)" --> TIMEOUT_RESP
    ANNOTATE_CHECK -- "b64" --> REPLACE_IMG

    REPLACE_IMG --> FWD_VLM
    FWD_VLM -- "POST model+messages" --> VLM
    VLM -- "JSON response" --> FWD_VLM
    FWD_VLM --> VLM_CHECK
    VLM_CHECK -- "Exception" --> VLM_ERR
    VLM_ERR --> SSE_PUSH
    VLM_ERR --> LOG

    VLM_CHECK -- "OK" --> PROC_RESP
    PROC_RESP -- "response actions" --> DISPATCH
    PROC_RESP --> RESP_OVERLAY
    RESP_OVERLAY -- "YES" --> RESP_ANNOTATE
    RESP_ANNOTATE --> FINAL_SSE
    RESP_OVERLAY -- "NO" --> FINAL_SSE
    FINAL_SSE --> SSE_PUSH
    FINAL_SSE --> AGENT_SSE_PUSH
    FINAL_SSE --> FINAL_RESP

    SSE_PUSH --> EVENTS_EP
    AGENT_SSE_PUSH --> AGENT_EVENTS_EP
    EVENTS_EP -- "SSE" --> HTML_ES
    HTML_ES --> HTML_VLM_DONE
    HTML_VLM_DONE --> HTML_PANES

    HTML_ANNOTATE --> HTML_PLOG
    HTML_VLM_DONE --> HTML_PLOG
    HTML_PLOG -- "POST /panel-log" --> PANEL_LOG_EP
    PANEL_LOG_EP --> LOG

    SCREEN -- "pixels" --> W32_SELECT
    W32_SELECT -- "norm coords" --> W32_MAIN

    CHROME -- "GET /" --> HTML_EP
    HTML_EP -- "panel.html" --> CHROME
    CHROME -- "GET /ready" --> READY_EP

    FINAL_RESP -- "200 JSON" --> EYE
    FINAL_RESP -- "200 JSON" --> MIND
    FINAL_RESP -- "200 JSON" --> HAND
    TIMEOUT_RESP -- "504" --> EYE
    VLM_ERR -- "502" --> EYE
```

---

## Request Lifecycle State Machine

Every request through `/v1/chat/completions` follows exactly one path. No loops, no retries, no fallbacks.

```mermaid
%%{init: {'theme': 'dark', 'themeVariables': {'primaryColor': '#4a9eff', 'primaryTextColor': '#e8e8f0', 'primaryBorderColor': '#2a2a35', 'lineColor': '#6b6b80', 'secondaryColor': '#16161a', 'tertiaryColor': '#1e1e24', 'edgeLabelBackground': '#0d0d0f', 'nodeTextColor': '#e8e8f0'}}}%%
stateDiagram-v2
    [*] --> VALIDATE: POST /v1/chat/completions
    VALIDATE --> REJECT_400: Missing field
    VALIDATE --> PARSE_JSON: All 7 present

    PARSE_JSON --> REJECT_400_JSON: Bad JSON
    PARSE_JSON --> STRIP_FIELDS: Valid JSON

    STRIP_FIELDS --> PROCESS_CONTENT: region agent capture_size recipients scale removed

    PROCESS_CONTENT --> CAPTURE: image_url with empty url
    PROCESS_CONTENT --> DISPATCH_ACTIONS: action parts found
    PROCESS_CONTENT --> CHECK_FWD: processing complete

    CAPTURE --> CAPTURE_FAIL: subprocess nonzero
    CAPTURE --> CHECK_FWD: base64 PNG

    CAPTURE_FAIL --> REJECT_502_CAPTURE: CaptureError

    DISPATCH_ACTIONS --> CHECK_FWD: actions dispatched

    CHECK_FWD --> ACTION_ONLY: no images no text
    CHECK_FWD --> ANNOTATE: has forwardable

    ACTION_ONLY --> SSE_DONE_ACTION: vlm_done NONE
    SSE_DONE_ACTION --> ROUTE_ACTION: to recipients
    ROUTE_ACTION --> RESPOND_200_ACTION: content NONE
    RESPOND_200_ACTION --> [*]

    ANNOTATE --> SSE_ANNOTATE: push annotate event
    SSE_ANNOTATE --> WAIT_CHROME: 3s timeout

    WAIT_CHROME --> TIMEOUT: no /result POST
    WAIT_CHROME --> GOT_ANNOTATION: /result received

    TIMEOUT --> REJECT_504: annotate timeout
    REJECT_504 --> [*]

    GOT_ANNOTATION --> REPLACE_URL: swap raw with annotated

    REPLACE_URL --> FORWARD_VLM: POST model+messages to VLM

    FORWARD_VLM --> VLM_FAIL: exception
    FORWARD_VLM --> VLM_OK: 200

    VLM_FAIL --> SSE_ERROR: vlm_done ERROR
    SSE_ERROR --> REJECT_502_VLM: 502
    REJECT_502_VLM --> [*]

    VLM_OK --> PROCESS_RESP: strip actions extract text

    PROCESS_RESP --> HAS_RESP_OVERLAYS: overlays in response
    PROCESS_RESP --> FINAL: no overlays

    HAS_RESP_OVERLAYS --> RE_ANNOTATE: second annotation
    RE_ANNOTATE --> FINAL: done

    FINAL --> SSE_DONE: vlm_done text+annotated
    SSE_DONE --> ROUTE_RESP: to recipients
    ROUTE_RESP --> RESPOND_200: VLM response + request_id
    RESPOND_200 --> [*]

    REJECT_400 --> [*]
    REJECT_400_JSON --> [*]
    REJECT_502_CAPTURE --> [*]
```

---

## Annotation Rendezvous Sequence

The annotation cycle is the only bidirectional exchange in the system. Panel.py sends an SSE event to Chrome, then blocks waiting for Chrome to POST the result back.

```mermaid
%%{init: {'theme': 'dark', 'themeVariables': {'primaryColor': '#4a9eff', 'primaryTextColor': '#e8e8f0', 'primaryBorderColor': '#2a2a35', 'lineColor': '#6b6b80', 'secondaryColor': '#16161a', 'tertiaryColor': '#1e1e24', 'edgeLabelBackground': '#0d0d0f', 'nodeTextColor': '#e8e8f0'}}}%%
sequenceDiagram
    participant Brain
    participant Panel as panel.py
    participant Chrome as panel.html
    participant Win32 as win32.py
    participant VLM as VLM Server
    participant Screen as Windows Desktop

    Brain->>Panel: POST /v1/chat/completions<br/>{7 required fields + messages}
    Panel->>Panel: Validate + strip plumbing fields

    rect rgb(30,30,40)
        Note over Panel,Win32: Physical Actions (0..N)
        Panel->>Win32: subprocess: click --pos --region
        Win32->>Screen: SetCursorPos + mouse_event
        Win32-->>Panel: exit 0 or exit 1 + stderr
    end

    rect rgb(30,30,40)
        Note over Panel,Win32: Screen Capture
        Panel->>Win32: subprocess: capture --region --width --height
        Win32->>Screen: BitBlt
        Win32->>Win32: crop + stretch + PNG encode
        Win32-->>Panel: PNG bytes stdout
        Panel->>Panel: base64 encode
    end

    rect rgb(25,35,30)
        Note over Panel,Chrome: Annotation (3s timeout)
        Panel->>Chrome: SSE annotate {raw_b64, overlays}
        alt overlays present
            Chrome->>Chrome: OffscreenCanvas draw+render
        else no overlays
            Chrome->>Chrome: passthrough raw_b64
        end
        Chrome->>Panel: POST /result {request_id, annotated_b64}
        Panel->>Panel: Signal pending event
    end

    Panel->>Panel: Replace image URLs with annotated_b64

    rect rgb(35,25,30)
        Note over Panel,VLM: VLM Forward (360s timeout)
        Panel->>VLM: POST model + messages (annotated image)
        VLM-->>Panel: {choices: [{message: {content}}]}
    end

    Panel->>Panel: Strip response actions, dispatch physical

    opt Response has overlays
        rect rgb(25,35,30)
            Note over Panel,Chrome: Second Annotation
            Panel->>Chrome: SSE annotate {prev annotated + new overlays}
            Chrome->>Panel: POST /result
        end
    end

    Panel->>Chrome: SSE vlm_done {text, annotated_b64}
    Chrome->>Chrome: Update pane

    Panel-->>Brain: 200 {request_id, choices}

    opt recipients specified
        Panel->>Panel: SSE routed_response to each
    end
```

---

## Chess Pipeline Sequence

```mermaid
%%{init: {'theme': 'dark', 'themeVariables': {'primaryColor': '#4a9eff', 'primaryTextColor': '#e8e8f0', 'primaryBorderColor': '#2a2a35', 'lineColor': '#6b6b80', 'secondaryColor': '#16161a', 'tertiaryColor': '#1e1e24', 'edgeLabelBackground': '#0d0d0f', 'nodeTextColor': '#e8e8f0'}}}%%
sequenceDiagram
    participant Eye as chess_eye
    participant Panel as panel.py
    participant VLM as VLM Server
    participant Chrome as panel.html
    participant Mind as chess_mind
    participant Hand as chess_hand
    participant Screen as Windows Desktop

    loop Every 6 seconds
        Eye->>Panel: POST {image_url+grid overlays+prompt}<br/>recipients: [chess_mind]
        Panel->>Screen: win32.py capture (BitBlt+crop+stretch+PNG)
        Screen-->>Panel: PNG bytes
        Panel->>Chrome: SSE annotate (raw image + grid overlays)
        Chrome->>Chrome: Render grid on OffscreenCanvas
        Chrome->>Panel: POST /result (annotated_b64)
        Panel->>VLM: POST model+messages (annotated board image)
        VLM-->>Panel: Raw analysis text (possibly messy)
        Panel-->>Eye: 200 {request_id, choices}
        Panel->>Mind: SSE routed_response {text: raw VLM output}

        Mind->>Panel: POST {text-only: extract move from raw text}<br/>recipients: [chess_hand]
        Panel->>VLM: POST model+messages (text-only cleanup prompt)
        VLM-->>Panel: Clean JSON: {"from_x":C,"from_y":R,"to_x":C,"to_y":R}
        Panel-->>Mind: 200 {request_id, choices}
        Panel->>Hand: SSE routed_response {text: clean JSON}

        Hand->>Panel: POST {action-only: drag}<br/>recipients: []
        Panel->>Screen: win32.py drag (SetCursorPos + mouse events)
        Panel-->>Hand: 200 {request_id, content: NONE}
    end
```

---

## Design Principles

**The pipe does not validate input.** Correct input produces correct output. Incorrect input produces failure. This is by design.

**The pipe does not have defaults.** Every field in every message at every boundary is explicitly set. There are no optional parameters. There are no fallback values. If a field has no semantic payload, it carries the sentinel `NONE`.

**The pipe fails loud.** win32.py writes to stderr and exits nonzero. panel.py returns HTTP error codes and logs every failure. panel.html logs via plog. No silent recovery anywhere.

**The pipe is transparent.** Data passes through unchanged except for explicitly documented transformations. The plumbing never inspects, filters, truncates, or modifies user content, VLM responses, or image data beyond what the protocol requires.

**The pipe is stateless.** No request depends on any previous request. Each request carries all the information needed to process it. The only server state is the pending annotation slots (ephemeral, cleaned up after 30 seconds) and SSE queue registrations.

**Brains are external.** The plumbing makes no assumptions about what brains exist, what they do, how many there are, or what domain they operate in. The chess brains are one example. Any agent system can use the same plumbing.
```




```


# Claude Opus 4 Prompts

---

## Prompt 1: Code Review of the System

```
You are reviewing the Franz Swarm plumbing system. This is a Windows 11 + Python 3.13 + Chrome system that forms a transparent request-response pipeline between AI brains and a VLM server. The system has three plumbing files (win32.py, panel.py, panel.html) and three example chess brain files (chess_eye.py, chess_mind.py, chess_hand.py).

SYSTEM PHILOSOPHY:
- The plumbing is a pipe. Correct input always produces correct output. Incorrect input produces failure. No fallbacks, no defaults, no silent recovery.
- Every field in every message is always explicitly set. Fields with no payload carry the sentinel string "NONE". No empty strings, no nulls, no implicit defaults.
- The pipe does not validate input. The pipe does not protect users from themselves.
- All 7 fields required on every POST /v1/chat/completions: region, agent, capture_size, recipients, scale, model, messages.
- All win32.py CLI arguments are required. No optional arguments exist.
- SSE envelope always has exactly 9 fields: event, request_id, agent, model, request_text, text, raw_b64, annotated_b64, overlays.
- String sentinel: "NONE". List sentinel: []. No field is ever missing.
- _log() is the only logging interface. Log file is panel.txt, plain text pipe-delimited.
- win32.py reports errors via stderr + nonzero exit code. _err() always terminates.

REVIEW CHECKLIST - examine every line of every file for:

1. SENTINEL CONSISTENCY
   - Every string comparison that should check against "NONE" actually does
   - No residual empty string checks ("", not field, field or default)
   - No place where SENTINEL string "NONE" could be confused with actual user data containing the word "NONE"
   - Verify _envelope() default parameters all use SENTINEL

2. REQUIRED FIELDS ENFORCEMENT
   - panel.py validates all 7 required fields before processing
   - win32.py get_arg() has no default parameter, always calls _err() on missing
   - Brain files always send all 7 fields in every request
   - No code path where a field could be absent or None

3. ERROR PROPAGATION
   - Every win32.py failure calls _err() which writes stderr and exits nonzero
   - panel.py _capture() raises CaptureError on subprocess failure
   - panel.py _win32() logs on subprocess failure
   - panel.py _dispatch_physical() uses dict key access (not .get()) so missing action fields raise KeyError
   - No try/except that catches too broadly and swallows useful errors
   - The only broad except in panel.py is the VLM call (justified: network errors are diverse)

4. DATA TRANSPARENCY
   - No place where Python code modifies, truncates, slices, or transforms image data beyond documented transformations
   - win32.py always stretches (no conditional skip when dimensions match)
   - panel.py strips exactly 5 plumbing fields (region, agent, capture_size, recipients, scale) before VLM forward
   - VLM response JSON re-serialization is the only data-format-changing transformation
   - _process_response_actions preserves list type for message.content (never replaces list with string)
   - Multiple text parts joined with \n only for SSE text field, not for brain HTTP response

5. DUPLICATE CODE
   - _sse_push and _agent_sse_push both use _push_to_queues (no duplicate queue iteration)
   - _serve_sse is used by both /events and /agent-events (no duplicate SSE loop)
   - _parse_body is used by all POST endpoints (no duplicate JSON parsing)
   - _click_at is used by click, double_click, right_click (no duplicate mouse pattern)
   - _parse_region handles NONE sentinel (no duplicate region fallback logic)

6. DEAD CODE
   - No function, branch, variable, or import that is never reached
   - No config field that is defined but never read
   - No endpoint that is defined but never called
   - Brain configs contain only fields the brain actually uses

7. LOGGING COMPLETENESS
   - Every code path that can fail produces a log entry
   - Every data path produces a log entry (capture, dispatch, annotate, VLM forward, result, route)
   - _log() is the only logging interface (no direct _logger calls except from _log)
   - SSE connect/disconnect logged
   - SSE queue full logged
   - Brain launch logged
   - All log entries in a request lifecycle share request_id

8. INDEPENDENCE
   - panel.py makes no assumptions about panel.html internal behavior
   - panel.html makes no assumptions about what agents exist (creates panes dynamically)
   - win32.py makes no assumptions about who calls it or why
   - No file imports from another file (except panel.py spawning win32.py as subprocess)
   - No hardcoded chess, agent names, or domain logic in plumbing files

9. SSE ENVELOPE UNIFORMITY
   - Every _sse_push and _agent_sse_push call uses _envelope()
   - connected event uses _envelope("connected", SENTINEL, SENTINEL, SENTINEL)
   - All 9 fields present in every SSE event
   - panel.html checks fields against SENTINEL ("!== 'NONE'") not truthiness

10. PROTOCOL COMPLIANCE
    - Brain action objects have all required fields for their type (no .get() with defaults)
    - win32.py capture always receives --region --width --height
    - win32.py action commands always receive --region
    - type_text and press_key commands receive their payload arguments
    - scroll commands receive --clicks

11. THREAD SAFETY
    - _pending_lock protects _pending dict
    - _sse_lock protects _sse_queues list
    - _agent_sse_lock protects _agent_sse_queues dict
    - Pending slot cleanup happens inside _pending_lock
    - No race between _annotate_via_chrome timeout and /result handler

12. BRAIN FILE QUALITY (chess_eye, chess_mind, chess_hand)
    - All requests include all 7 required fields
    - SSE listeners filter for exactly the event they need
    - No Python regex or string parsing of VLM output (mind uses VLM for cleanup)
    - Hand does only json.loads (deserialization) and coordinate arithmetic
    - Busy lock prevents concurrent processing
    - Config dataclasses contain only fields the brain uses

For each finding state:
1. File and line context
2. What the issue is
3. The specific fix
4. Severity: critical (breaks system), important (degrades reliability), minor (code quality)

Output as a numbered list sorted by severity then file order.

I will now send you the files one at a time.
```

---

## Prompt 2: Automatic Test Suite Generation

```
You are creating a comprehensive single-file Python 3.13 test suite for the Franz Swarm plumbing system. The test file must be completely self-contained and runnable with `python test_franz.py`.

SYSTEM UNDER TEST:
- win32.py: Windows 11 screen capture and input automation CLI subprocess
- panel.py: HTTP server on :1236, SSE event bus, VLM proxy, annotation coordinator
- panel.html: Browser dashboard that receives SSE events and POSTs annotation results

ARCHITECTURE:
- Brains POST to panel.py /v1/chat/completions with 7 required fields: region, agent, capture_size, recipients, scale, model, messages
- Panel strips plumbing fields (region, agent, capture_size, recipients, scale) and forwards model+messages to VLM at http://127.0.0.1:1235/v1/chat/completions
- Panel dispatches physical actions via win32.py subprocess
- Panel sends SSE events to /events and /agent-events
- Sentinel value "NONE" used for all empty string fields. [] for empty lists.
- All win32.py CLI arguments are required. No defaults.

TEST INFRASTRUCTURE TO BUILD INSIDE THE FILE:

1. FAKE LM STUDIO (FakeVLM)
   Build a threading HTTP server on :1235 that implements POST /v1/chat/completions.
   - Accepts any valid OpenAI-compatible request
   - Returns configurable responses (set via a class variable or queue)
   - Default response: {"choices":[{"message":{"content":"test response"}}]}
   - Tracks all received requests in a list for assertion
   - Verifies received body does NOT contain plumbing fields (region, agent, capture_size, recipients, scale)
   - Verifies received body DOES contain model and messages
   - Can be configured to return errors (500, timeout, malformed JSON)
   - Can be configured to return structured content (list with text+actions parts)

2. FAKE BROWSER (FakeChrome)
   Build an SSE client thread that connects to panel /events endpoint.
   - Parses SSE events
   - When receiving "annotate" event, automatically POSTs to /result with the raw_b64 as annotated_b64 (passthrough, no actual rendering)
   - Tracks all received events for assertion
   - Validates every received event has exactly 9 envelope fields

3. TEST IMAGE
   Generate a 32x32 pixel PNG image programmatically in Python (solid red square, RGBA).
   Use this as a known test image that can be base64 encoded and asserted against.
   The image must be created purely in Python (struct+zlib, matching win32.py's _bgra_to_png approach).

TEST CATEGORIES:

CATEGORY A: PROTOCOL VALIDATION (no LM Studio needed, no human interaction)
- A1: POST with missing "region" field returns 400 with error message
- A2: POST with missing "agent" field returns 400
- A3: POST with missing "capture_size" field returns 400
- A4: POST with missing "recipients" field returns 400
- A5: POST with missing "scale" field returns 400
- A6: POST with missing "model" field returns 400
- A7: POST with missing "messages" field returns 400
- A8: POST with malformed JSON returns 400
- A9: POST with all 7 fields returns 200 (using FakeVLM + FakeChrome)
- A10: Verify plumbing fields stripped from VLM request (check FakeVLM received body)
- A11: Verify request_id is UUID format in response
- A12: Verify SSE envelope has exactly 9 fields on vlm_done event
- A13: Verify SSE envelope field values match (agent, model from request)
- A14: GET /ready returns JSON with ok, region, scale fields
- A15: GET / returns HTML content
- A16: GET /nonexistent returns 404
- A17: POST /nonexistent returns 404
- A18: POST /result with unknown request_id returns 404
- A19: POST /panel-log accepts arbitrary JSON and returns 200

CATEGORY B: DATA FLOW (FakeVLM required, no human interaction)
- B1: Text-only request (no image_url): verify FakeVLM receives messages unchanged
- B2: Action-only request (only actions, no image/text): verify returns content "NONE", no VLM call
- B3: Request with recipients: verify SSE routed_request and routed_response events emitted on agent-events
- B4: VLM returns error (500): verify panel returns 502 and SSE vlm_done has ERROR text
- B5: FakeVLM returns structured content with actions: verify actions stripped, text preserved
- B6: Annotation timeout (FakeChrome does not respond): verify 504 returned
- B7: Request with pre-supplied image (base64 in url field): verify image passes through to VLM
- B8: Multiple concurrent requests: verify each gets unique request_id
- B9: SSE connected event has 9 envelope fields with NONE sentinel values
- B10: Verify scale field is stripped (not present in FakeVLM received body)

CATEGORY C: WIN32 SUBPROCESS (requires Windows, no human interaction)
- C1: win32.py capture --region NONE --width 32 --height 32 produces valid PNG on stdout
- C2: win32.py capture with valid region produces valid PNG
- C3: win32.py with missing --pos argument exits nonzero with stderr
- C4: win32.py with missing --region argument exits nonzero with stderr
- C5: win32.py press_key with unknown key name exits nonzero with stderr
- C6: win32.py cursor_pos --region NONE returns x,y format on stdout
- C7: Captured PNG can be decoded and has correct dimensions

CATEGORY D: MOUSE AND KEYBOARD (requires human region selection)
Print instructions: "Select MS Paint canvas region for mouse tests"
Use _tandem_select equivalent (subprocess win32.py select_region twice).
- D1: click at center of region (verify no crash)
- D2: double_click at center (verify no crash)
- D3: right_click at center (verify no crash)
- D4: drag from (250,250) to (750,750) in region (verify no crash)
- D5: scroll_up at center with 3 clicks (verify no crash)
- D6: scroll_down at center with 3 clicks (verify no crash)

Print instructions: "Select Notepad++ text area for keyboard tests"
Use select_region again.
- D7: type_text "hello" then assert by capturing and... actually just verify no crash
- D8: press_key enter (verify no crash)
- D9: hotkey ctrl+a (verify no crash)

CATEGORY E: INTEGRATION WITH REAL LM STUDIO (requires LM Studio running on :1235)
Skip these tests if LM Studio is not reachable (try connect, skip on failure).
- E1: Full pipeline: send request with 32x32 test image, verify VLM response received
- E2: Full pipeline with grid overlays: verify annotated image returned in SSE

TEST FRAMEWORK:
- Use no external dependencies (no pytest, no unittest). Plain assert statements.
- Each test is a function named test_XX_description().
- Runner collects all test_* functions, runs them, prints PASS/FAIL with timing.
- Category D tests are skipped unless --interactive flag is passed.
- Category E tests are skipped unless LM Studio is reachable.
- Setup: start FakeVLM on :1235 (unless real LM Studio detected), start panel.py server via panel.start(), start FakeChrome SSE listener.
- Teardown: stop all servers.
- Print summary: X passed, Y failed, Z skipped.

OUTPUT FORMAT:
Generate the complete test_franz.py file. Every test must have a clear assert statement. Include the 32x32 PNG generation code. Include the FakeVLM server. Include the FakeChrome SSE client. Include the test runner. The file must be runnable as-is on Windows 11 with Python 3.13.

I will now send you the system files for reference.
```

---

## Prompt 3: Deep Code Review for Plumbing Purity, Agent Architecture, and Chess Scenario

```
You are performing a deep architectural review of the Franz Swarm system. This review goes beyond code quality into system design, plumbing purity, agent collaboration patterns, and the chess scenario as a prototype for the agent swarm framework.

SYSTEM FILES:
- win32.py: Windows 11 screen capture and input automation subprocess
- panel.py: HTTP server, SSE event bus, VLM proxy, annotation coordinator
- panel.html: Browser dashboard and canvas annotation renderer
- chess_eye.py: Captures board + grid overlay, asks VLM for best move, routes to chess_mind
- chess_mind.py: Receives raw VLM text, re-asks VLM for clean JSON, routes to chess_hand
- chess_hand.py: Receives clean JSON, converts grid coords to norm coords, executes drag

DESIGN PRINCIPLES TO EVALUATE AGAINST:
- Plumbing is a pipe: correct input -> correct output, wrong input -> failure
- No defaults, no fallbacks, no silent recovery
- Sentinel "NONE" for all empty string fields, [] for empty lists
- Brains must not parse VLM output in Python (use VLM-to-VLM cleanup via agents)
- Self-swarm adaptive awareness: agents correct each other through the plumbing
- The plumbing is domain-agnostic. Chess is one application.

REVIEW AREAS:

AREA 1: PLUMBING PURITY AUDIT

Examine every line of panel.py for violations of pipe transparency:

1.1 Does the plumbing ever inspect message content for domain-specific meaning?
    - It should only look for structural types: "image_url", "actions", "text"
    - It should never interpret what the text says or what the image contains

1.2 Does the plumbing make routing decisions based on data content?
    - Routing should be based only on the "recipients" field
    - The plumbing should not decide where to route based on response text

1.3 Does the plumbing create synthetic data?
    - The "(action-only)" string was replaced with SENTINEL - verify this is complete
    - Are there any other places where the plumbing invents content?

1.4 Does the plumbing have any timing-dependent behavior beyond the annotation timeout?
    - Is there any sleep() or delay in the request path?
    - Is there any order dependency between SSE events?

1.5 Could the plumbing deadlock?
    - _annotate_via_chrome blocks a thread waiting for /result
    - panel.py uses ThreadingHTTPServer - can it run out of threads?
    - What happens if all handler threads are blocked in _annotate_via_chrome?

1.6 Is the annotation rendezvous the right pattern?
    - Synchronous wait with timeout introduces coupling between panel.py and Chrome
    - Could this be replaced with a fully async pattern?
    - What are the failure modes? (Chrome crash, Chrome tab closed, browser not open)

AREA 2: AGENT SWARM ARCHITECTURE

Examine the chess brain files as a prototype for a general agent framework:

2.1 AGENT PATTERNS IDENTIFIED
    - Timer agent (chess_eye): runs on a fixed interval, initiates pipeline
    - Reactor agent (chess_mind, chess_hand): listens for SSE events, processes, routes
    - Action agent (chess_hand): converts decisions into physical actions
    - Are these three patterns sufficient for any agent system?
    - What patterns are missing? (Conditional agent, aggregator agent, supervisor agent?)

2.2 AGENT-TO-AGENT COMMUNICATION
    - Currently: agent A routes to agent B via "recipients" field
    - The routed_response carries only the "text" field from the VLM response
    - Is this sufficient? What about routing images, overlays, or structured data between agents?
    - Should the envelope carry more fields through routing?

2.3 AGENT LIFECYCLE
    - Currently: panel.py __main__ launches brain files as subprocesses
    - No health monitoring, no restart on crash, no graceful shutdown signaling
    - Should the plumbing be responsible for agent lifecycle?
    - Or should there be a separate orchestrator?

2.4 AGENT DISCOVERY
    - Currently: agents are hardcoded in panel.py __main__ brain_files list
    - Agents self-identify via the "agent" field in requests
    - Should agents register themselves? Should the plumbing track active agents?

2.5 AGENT CONCURRENCY
    - chess_mind and chess_hand use busy locks to skip overlapping requests
    - What happens when chess_eye fires every 6s but VLM takes 30s?
    - Should the plumbing support request queuing per agent?
    - Should agents be able to signal "busy" to the plumbing?

2.6 ERROR RECOVERY IN SWARMS
    - Currently: if chess_mind fails, chess_hand never fires, next eye cycle starts fresh
    - No retry mechanism exists
    - Is this correct? Or should there be agent-level retry/circuit-breaker patterns?
    - Should a failed agent be able to re-request from a previous agent?

AREA 3: CHESS SCENARIO INVESTIGATION

3.1 PROMPT QUALITY
    - chess_eye asks: "What is the best move?" with grid description
    - Is this prompt optimal for 0.8B-2B Qwen3.5 VL models?
    - Does the model understand grid coordinates from an overlaid image?
    - Would row/column labels (A-H, 1-8) work better than numeric 0-7?
    - Should the prompt include the current player (white/black)?

3.2 VLM-TO-VLM CLEANUP RELIABILITY
    - chess_mind sends raw VLM output to VLM asking for JSON extraction
    - What if the raw output contains no recognizable move?
    - What if the VLM hallucinates a different move during cleanup?
    - Should the mind include the original board image for context?
    - Should there be a validation agent that checks if the move is legal?

3.3 COORDINATE SYSTEM
    - Grid: 0-7 columns, 0-7 rows
    - Norm: 0-1000 coordinate space
    - Grid to norm: col * 125 + 62, row * 125 + 62
    - Does this place the click at the center of each square?
    - What if the chess board doesn't perfectly align with the captured region?
    - Should the scale factor be used to adjust coordinates?

3.4 TIMING AND RACE CONDITIONS
    - Eye fires every 6 seconds regardless of whether previous cycle completed
    - Mind skips if busy (busy lock)
    - Hand skips if busy
    - What if the board state changes between eye capture and hand execution?
    - Is 6 seconds the right interval? Should it be adaptive?

3.5 GRID OVERLAY EFFECTIVENESS
    - Cyan grid at rgba(0,255,200,0.95) with 4px stroke
    - Does this visually help or hinder the VLM's understanding?
    - Should grid lines be thinner? Different color? Semi-transparent?
    - Should squares be labeled with coordinate text?

AREA 4: PLUMBING REDESIGN PROPOSALS

Based on findings from areas 1-3, propose specific changes:

4.1 If the annotation rendezvous pattern has fatal flaws, propose an alternative.
4.2 If agent-to-agent communication is too limited, propose envelope extensions.
4.3 If agent lifecycle management belongs in the plumbing, propose the minimal interface.
4.4 If the chess scenario reveals missing plumbing capabilities, list them.
4.5 If the SSE routing model is insufficient for complex swarms, propose alternatives.

For each proposal:
- State the problem it solves
- State the minimal code change
- State the dataflow impact
- State whether it breaks existing brain compatibility

FORMAT:
- Number every finding
- Group by area
- For code issues: file, context, issue, fix, severity
- For architecture issues: current state, problem, proposal, tradeoffs
- For chess issues: observation, impact, recommendation

Prioritize findings that would prevent the system from being used as a general-purpose agent swarm framework. The chess scenario is just the first application. The plumbing must support any number of agents with any topology.

I will now send you the system files.
```

