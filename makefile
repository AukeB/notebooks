# Default project folder
PROJECT_NAME = notebooks

# Check for missing, unused, and transitive dependencies with deptry
deptry:
	uv run deptry .
	@echo "📦 Successfully executed deptry."

# Format and lint code with Ruff
ruff:
	uv run ruff check $(PROJECT_NAME) --fix
	uv run ruff format $(PROJECT_NAME)
	@echo "🔧 Successfully executed ruff."

format-docstrings:
	uv run docstring_tailor format $(PROJECT_NAME)
	@echo "🔧 Successfully executed docstring-tailor."

# Static type-check code with pyright (same engine as Pylance in VS Code).
pyright:
	uv run pyright $(PROJECT_NAME)
	@echo "🔍 Successfully executed pyright."

# Static type-check code with ty.
ty:
	uv run ty check $(PROJECT_NAME)
	@echo "🔍 Successfully executed ty."

# Export every marimo notebook to a Jupyter notebook next to it, so it can be read on GitHub.
# Without outputs: exporting with outputs runs the notebook, which for speech_to_text means
# loading the models and transcribing everything in data/input.
ipynb:
	for nb in notebooks/*.py; do \
		out="$${nb%.py}.ipynb"; \
		echo "Exporting $$nb to $$out"; \
		uv run marimo export ipynb "$$nb" -o "$$out" --sort top-down --force; \
	done
	@echo "📓 Successfully exported notebooks to ipynb."

# Remove caches and temporary files
clean:
	@find . -type d \( \
		-name '__pycache__' -o \
		-name '.ruff_cache' -o \
		-name '.mypy_cache' -o \
		-name '.pytest_cache' \
	\) -exec rm -rf {} +
	@rm -f .coverage .python-version
	@rm -rf artifacts
	@echo "🧹 Successfully cleaned project."

# Commit and push everything to git
git:
	git add -A
	git commit -m "Updated"
	git push
	@echo "📤 Successfully executed git."

# Run full workflow: format, type-check, test, clean, commit
all:
	make deptry
	make ruff
	make format-docstrings
	make pyright
	make ty
	make ipynb
	make clean
	make git
	@echo "⚡ Successfully executed all tasks."
