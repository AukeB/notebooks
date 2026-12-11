# Notebooks

Stand-alone [marimo](https://marimo.io) notebooks, each one a small tool of its own.

## Notebooks

- [`speech_to_text`](notebooks/speech_to_text.ipynb): 🎙️ Turns recordings into transcripts that show who said what, with a timestamp per paragraph. [Whisper](https://github.com/openai/whisper) writes down what is said and [pyannote](https://github.com/pyannote/pyannote-audio) finds who speaks when. The input is every audio file in `data/input/` or a YouTube video, and the output is one `.txt` or `.md` per recording in `data/output/`. The notebook starts with its own setup and usage instructions.

- `image_to_text`: 🖼️ Automates OCR extraction from image files, saves the recognized text to a .txt file, and optionally converts the results into a PDF document.

## Layout

```
notebooks/   the marimo notebooks (.py), each with a Jupyter export (.ipynb) next to it
data/        input and output files of the notebooks (not tracked in git)
scripts/     helper scripts, e.g. extract_audio.py to get the audio out of a video
```

## Usage

Install [uv](https://docs.astral.sh/uv/), then install the dependencies from the repository's root folder:

```
uv sync
```

Open a notebook in marimo:

```
uv run marimo edit notebooks/speech_to_text.py
```

Some notebooks need more setup, such as ffmpeg or a Hugging Face token. Each notebook explains its own setup at the top.

## Jupyter exports

marimo is the development format. Each notebook is also exported to a Jupyter notebook (`.ipynb`) next to it, because GitHub shows `.ipynb` files in the browser and the code is easier to read there than in the marimo `.py` files. The exports have no outputs, since creating outputs would mean running the notebooks.

To update the exports after changing a notebook:

```
make ipynb
```

## Development

The makefile has the checks: `make ruff`, `make pyright`, `make ty` and `make deptry`. `make all` runs every check, exports the notebooks, and then commits and pushes.
