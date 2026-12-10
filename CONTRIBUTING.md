Contributing
------------

To get started, <a href="https://cla-assistant.io/platformio/platformio-core">sign the Contributor License Agreement</a>.

1. Fork the repository on GitHub
2. Clone repository `git clone --recursive https://github.com/YourGithubUsername/platformio-core.git`
3. Install [uv](https://docs.astral.sh/uv/getting-started/installation/)
4. Go to the root of the PlatformIO Core project where `pyproject.toml` is located (``cd platformio-core``) and run `uv sync`.
   It creates a development environment in `.venv` with PlatformIO Core installed in editable mode and the development tools.
   To use another Python version, run, for example, `uv sync --python 3.11`.
5. Run commands in this environment with `uv run`, for example `uv run pio --version`, or activate it:

   * Windows: `.venv\Scripts\activate`
   * Bash/ZSH: `source .venv/bin/activate`
   * Fish: `source .venv/bin/activate.fish`

6. Make changes to code, documentation, etc.
7. Lint source code `make before-commit`
8. Run the tests `make test`
9. Commit changes to your forked repository
10. Submit a Pull Request on GitHub
