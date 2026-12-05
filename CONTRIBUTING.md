# Contributing to My Open-Source AI

Thanks for your interest in improving My Open-Source AI! Bug reports, ideas, documentation fixes and code are all welcome.

## Ways to contribute

- **Report a bug** – open an issue with clear steps to reproduce it.
- **Suggest a feature** – open an issue and explain the use case.
- **Improve the prompts** – better system prompts in `server.py` can greatly improve model quality.
- **Improve the docs** – fix typos, add examples, translate the README.
- **Submit code** – see the workflow below.

## Reporting bugs

Please include:

1. Your OS, Python version, Blender version and Ollama version.
2. The models you use (`HANI_CHAT_MODEL`, `HANI_3D_MODEL`, `HANI_VISION_MODEL`).
3. The prompt you typed and what you expected to happen.
4. The error text shown in the UI or the terminal.
5. The generated `projects/<id>/script.py`, if the problem is a bad model.

## Development setup

```bash
git clone https://github.com/hanicore/ofline-ai-agent.git
cd ofline-ai-agent

python -m venv .venv
# Windows:  .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate

pip install -r requirements.txt

ollama pull llama3.2
ollama pull qwen2.5-coder:3b

python -m uvicorn server:app --reload --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>. Blender 4.x must be installed (or set `BLENDER_PATH`).

## Pull request workflow

1. Fork the repository and create a branch from `main`:

   ```bash
   git checkout -b feature/short-description
   ```

2. Make your change. Keep each pull request focused on one thing.
3. Test it manually (see the checklist below).
4. Commit with a clear message, for example `Fix STL export on Blender 4.2`.
5. Push your branch and open a pull request. Describe what changed and why, and add screenshots for UI changes.

## Manual test checklist

There is no automated test suite yet, so please check the following before opening a PR:

- [ ] The server starts and `/api/health` reports Ollama and Blender correctly.
- [ ] A simple prompt ("a red cube, 30 mm") builds a model and shows the preview.
- [ ] A follow-up prompt ("make it taller") modifies the existing model.
- [ ] STL and GLB downloads open correctly.
- [ ] Chat mode still answers normally.
- [ ] If you changed the UI: both light and dark themes still look right.

Adding automated tests (for example with `pytest` and FastAPI's `TestClient`) would be a very welcome contribution.

## Code style

- **Python:** follow [PEP 8](https://peps.python.org/pep-0008/). Keep functions short and readable.
- **Frontend:** `static/index.html` is a single file with no build step. Keep it dependency-free.
- **Prompts:** the LLM-facing system prompt is written in English even though users may write Arabic. Keep it strict and add a short example for each new rule.
- **Offline first:** do not add features that need an internet connection at runtime, and do not load scripts, fonts or images from a CDN.
- **Local only:** nothing should leave the user's machine.

## Security

The model writes Python code that Blender executes on the user's computer. Please keep that in mind when changing `server.py`:

- Do not bind the server to `0.0.0.0` by default.
- Do not weaken the rules that forbid external files, add-ons and network access in generated scripts.

If you find a security problem, please report it privately to the maintainer instead of opening a public issue.

## Dependencies and licensing

- Keep dependencies minimal. Explain why a new package is needed in your PR.
- By contributing, you agree that your contributions are licensed under the project's [MIT License](LICENSE).
- Only submit code you wrote or have the right to share.

## Code of conduct

Be kind and respectful. Assume good intent, give constructive feedback, and welcome beginners. Harassment and discrimination are not tolerated.
