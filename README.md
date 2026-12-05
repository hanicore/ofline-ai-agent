# My Open-Source AI

**An offline AI agent that turns a text description (or a picture) into a 3D-printable model.**

You describe an object in plain English or Arabic (Gulf dialect). A local LLM running in [Ollama](https://ollama.com) writes a [Blender](https://www.blender.org) Python script, Blender runs it in the background, and you get an STL and GLB file plus a live 3D preview. If the script fails, the error is sent back to the model so it can repair its own code.

Everything runs on your own PC. Nothing is sent to the cloud.

## Features

- **smat ai chat** – 
- **Text to 3D** – describe an simple object and get a solid, printable model in millimeters.
- **Self-repair loop** – failed scripts are fed back to the model with the Blender error (up to 3 attempts).
- **Iterative editing** – keep chatting to change the current model ("make it taller", "add a hole").
- **Image input** – attach a photo and a local vision model describes it for the 3D model builder(not very strong).
- **File input** – attach PDFs or text files and use their content in your prompt(not very strong).
- **Auto / Chat / 3D modes** – Auto decides whether you want a model or just a conversation.
- **Export** – download STL (for slicers), GLB (for viewers) and the generated Blender script.
- **Interactive viewer** – rotate and zoom the model in the browser with `<model-viewer>`.
- **Project history** – every build is saved in `projects/` and can be continued later.
- **Light and dark theme.**
- **Print-safe checks** – rejects empty, flat or face-less meshes before exporting.

## How it works

```
Your prompt ──► Ollama (LLM writes bpy script)
                    │
                    ▼
            Blender (headless) runs the script
                    │
        error? ─────┴───► send error back to the LLM (max 3 tries)
                    │
                    ▼
        model.stl + model.glb + preview.png
                    │
                    ▼
              Browser UI (FastAPI)
```

## Requirements

| Tool | Version | Notes |
|------|---------|-------|
| Python | 3.10+ | Runs the FastAPI server |
| Blender | 4.x | Must be installed; auto-detected or set `BLENDER_PATH` |
| Ollama | latest | Runs the local models |
| RAM / GPU | – | 8 GB RAM is enough for the 3B models; a GPU makes it faster |

## Installation

An internet connection is needed **once**, to download the tools and models. After that everything works offline.

1. Install [Python](https://www.python.org/downloads/), [Blender](https://www.blender.org/download/) and [Ollama](https://ollama.com/download).
2. Pull the models:

   ```bash
   ollama pull llama3.2          # chat + request classification
   ollama pull qwen2.5-coder:3b  # writes the Blender code (use :7b for better results)
   ollama pull qwen2.5vl:3b      # optional: lets the AI read images
   ```

3. Clone the repository:

   ```bash
   git clone https://github.com/hanicore/ofline-ai-agent.git
   cd ofline-ai-agent
   ```

## Running

### Windows

Double-click **`start.bat`**. It creates a virtual environment, installs the dependencies and opens <http://127.0.0.1:8000>.

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

export HANI_CHAT_MODEL=llama3.2
export HANI_3D_MODEL=qwen2.5-coder:3b

python -m uvicorn server:app --host 127.0.0.1 --port 8000
```

Then open <http://127.0.0.1:8000>.

## Configuration

Set these environment variables before starting the server (in `start.bat` on Windows).

| Variable | Default | Purpose |
|----------|---------|---------|
| `HANI_CHAT_MODEL` | `llama3.2` | Model for normal chat and for deciding chat vs. 3D |
| `HANI_3D_MODEL` | `qwen2.5-coder:3b` | Model that writes the Blender script |
| `HANI_VISION_MODEL` | `qwen2.5vl:3b` | Model that reads attached images |
| `BLENDER_PATH` | auto-detect | Full path to the Blender executable |
| `OLLAMA_URL` | `http://127.0.0.1:11434` | Address of the Ollama server |

Tip: bigger models give noticeably better 3D results, for example `HANI_3D_MODEL=qwen2.5-coder:7b`.

## Project structure

```
ofline-ai-agent/
├── server.py            # FastAPI backend: Ollama + Blender agent loop
├── start.bat            # Windows launcher
├── requirements.txt     # Python dependencies
├── static/
│   ├── index.html       # Web UI
│   └── model-viewer.min.js   # Google <model-viewer> (bundled for offline use)
├── projects/            # Generated models (created automatically, git-ignored)
├── README.md
├── CONTRIBUTING.md
└── LICENSE
```

> `server.py` serves the web UI from the `static/` folder, and `index.html` loads the viewer from `/model-viewer.min.js`, so keep both files inside `static/` with exactly those names.

## API

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/health` | Status of Ollama, installed models and Blender |
| `GET` | `/api/projects` | The 30 most recent projects |
| `POST` | `/api/chat` | Send a prompt; streams events (Server-Sent Events) |
| `GET` | `/files/<project-id>/model.stl` | Download a generated file (also `model.glb`, `preview.png`, `script.py`) |

`POST /api/chat` body:

```json
{
  "prompt": "a 60x40x30 mm box with 2 mm walls",
  "project_id": null,
  "mode": "auto",
  "history": [],
  "files": []
}
```

`mode` is `auto`, `chat` or `3d`. Attached files are sent as `{ "name": "...", "data": "<base64>" }`.

## Troubleshooting

- **"Blender not found"** – install Blender 4.x or set `BLENDER_PATH` to the executable.
- **"Cannot reach Ollama"** – start Ollama (`ollama serve`) and check `OLLAMA_URL`.
- **"Missing model"** – run `ollama pull <model-name>` for the model shown in the message.
- **Image not understood** – pull the vision model: `ollama pull qwen2.5vl:3b`.
- **Bad or broken models** – small models make mistakes. Try a larger `HANI_3D_MODEL`, or describe the object in simpler steps.
- **Blender timed out** – the limit is 180 seconds. Avoid very high subdivision levels or huge boolean operations.

## Privacy and safety

The server binds to `127.0.0.1` by default, so it is only reachable from your own computer. The LLM writes Python that Blender then executes, so do not expose the server to a network you don't trust, and do not run it as an administrator.

## Contributing

Contributions are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md) first.

## License

Released under the [MIT License](LICENSE).

## Third-party software

- [`<model-viewer>`](https://modelviewer.dev) by Google, BSD-3-Clause license (bundled as `static/model-viewer.min.js`).
- [FastAPI](https://fastapi.tiangolo.com), [Uvicorn](https://www.uvicorn.org) and [pypdf](https://pypdf.readthedocs.io).
- [Blender](https://www.blender.org) and [Ollama](https://ollama.com) are installed separately and are not part of this repository.
