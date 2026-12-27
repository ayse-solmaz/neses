# Code signing policy

Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/).

## What is signed

Only release builds of neses for Windows: the installer (`neses_*_x64-setup.exe`), the app (`neses.exe`) and its bundled local server (`neses-sunucu-*.exe`). Every signed file is built by the GitHub Actions workflow in [`.github/workflows/derle.yml`](.github/workflows/derle.yml) from the source in this repository. Nothing built on a personal computer is signed.

## Team roles

- Committers and reviewers: [ayse-solmaz](https://github.com/ayse-solmaz)
- Approvers: [ayse-solmaz](https://github.com/ayse-solmaz)

All team members use multi-factor authentication on GitHub and SignPath.

## Privacy

neses runs on your computer. Your text, recordings and generated audio stay on your computer.

The app connects to the internet only when you ask it to:

- Downloading a voice or chat model connects to Hugging Face (huggingface.co) or to your local Ollama.
- Installing a voice engine downloads the `uv` installer from GitHub (github.com/astral-sh/uv) and Python packages from the Python Package Index (pypi.org, download.pytorch.org).
- Playing a sample voice in the model list streams it from Hugging Face.
- If you set a remote chat model server yourself, your messages go to the server you entered.

neses has no accounts and no telemetry. It does not send your data to the developer.
