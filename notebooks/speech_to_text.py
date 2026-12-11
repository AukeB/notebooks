import marimo

__generated_with = "0.23.14"
app = marimo.App()

with app.setup:
    import os
    from pathlib import Path
    from typing import NamedTuple, TypedDict

    import marimo as mo
    import torch
    import whisper
    from pyannote.audio import Pipeline
    from pyannote.audio.pipelines.speaker_diarization import DiarizeOutput
    from yt_dlp import YoutubeDL


@app.cell(hide_code=True)
def _():
    mo.md(r"""
    # Speech to text

    Turns recordings into transcripts that show who said what, with a
    timestamp at the start of each paragraph:

    ```
    [0m11.8s] Speaker 2: The watch that you wear isn't for the time. ...

    [0m50.5s] Speaker 1: Nee, dat vind ik niet. Dat vind ik totaal niet.
    ```

    ## What it does

    Each recording goes through two models, which both run on your own
    computer:

    1. [Whisper](https://github.com/openai/whisper) (OpenAI) writes down what
       is said, sentence by sentence, with start and end times.
    2. [pyannote](https://github.com/pyannote/pyannote-audio) finds who speaks
       when. It tells speakers apart, but doesn't know their names, so they
       are called "Speaker 1", "Speaker 2", and so on.

    Each sentence then gets the speaker who talks most during it, and
    sentences in a row by the same speaker become one paragraph.

    - **Input:** every audio file in `data/input/`, or a YouTube video.
    - **Output:** one transcript per recording in `data/output/`, as `.txt` or
      `.md`, named after the recording.

    ## How to run

    **One-time setup**

    1. Install [uv](https://docs.astral.sh/uv/) and
       [ffmpeg](https://ffmpeg.org/download.html). For YouTube videos, also
       install [node](https://nodejs.org) or [deno](https://deno.com).
    2. In the repository's root folder, run `uv sync` to install the Python
       packages.
    3. pyannote's model needs a free [Hugging Face](https://huggingface.co)
       account:
        1. Accept the conditions on
           [pyannote/speaker-diarization-community-1](https://huggingface.co/pyannote/speaker-diarization-community-1).
        2. Create a "Read" token on
           [huggingface.co/settings/tokens](https://huggingface.co/settings/tokens).
        3. Run `uv run hf auth login` and paste the token, or put it in the
           `HF_TOKEN` environment variable.

    **Each run**

    1. Put your recordings in `data/input/`, or set `YOUTUBE_URL` in the
       Settings section. The `data/` folders are created on the first run.
    2. Check the Settings section, especially `LANGUAGE` and `NUM_SPEAKERS`.
    3. Open the notebook with `uv run marimo edit notebooks/speech_to_text.py`
       and run all cells. Or run it without the editor:
       `uv run python notebooks/speech_to_text.py`.
    4. The transcripts are in `data/output/`.

    The first run downloads the models (a few GB). An NVIDIA GPU makes
    transcription much faster. Without one it still works, just slowly. If a
    run is slow, the GPU check at the bottom shows whether the GPU is used.
    """)
    return


@app.cell(hide_code=True)
def _():
    mo.md(r"""
    ## Settings
    """)
    return


@app.cell
def _():
    # Input: a YouTube URL to download and convert, or None to convert every
    # audio file in INPUT_DIR.
    YOUTUBE_URL: str | None = None

    # Input and output folders, inside the project root (the folder above
    # notebooks/). They are created when they don't exist yet.
    _notebook_dir = mo.notebook_dir()
    if _notebook_dir is None:
        raise RuntimeError("Can't find the folder this notebook is in")

    PROJECT_ROOT = _notebook_dir.parent
    INPUT_DIR = PROJECT_ROOT / "data" / "input"
    OUTPUT_DIR = PROJECT_ROOT / "data" / "output"

    # File types in INPUT_DIR that get converted. Any audio format that ffmpeg
    # can read works, so you can add more.
    AUDIO_EXTENSIONS = (".mp3", ".m4a", ".wav", ".flac", ".ogg", ".opus", ".webm")

    # Output file type: "txt" (plain text) or "md" (Markdown).
    OUTPUT_FORMAT = "txt"

    # Whisper model for speech to text. "turbo" (large-v3-turbo) is much faster
    # than "large" and fits in 8 GB VRAM. Smaller and faster, but less
    # accurate: "medium", "small", "base", "tiny".
    WHISPER_MODEL = "turbo"

    # Spoken language, e.g. "dutch" or "english". None = let Whisper detect it.
    LANGUAGE: str | None = "dutch"

    # pyannote model for speaker diarization (who speaks when).
    DIARIZATION_MODEL = "pyannote/speaker-diarization-community-1"

    # Number of speakers per recording, if you know it (e.g. 2 for an
    # interview). Setting it makes the result more reliable. None = let the
    # model decide.
    NUM_SPEAKERS: int | None = None

    # Speakers are named "<SPEAKER_PREFIX> 1", "<SPEAKER_PREFIX> 2", ... in the
    # order in which they first speak.
    SPEAKER_PREFIX = "Speaker"
    return (
        AUDIO_EXTENSIONS,
        DIARIZATION_MODEL,
        INPUT_DIR,
        LANGUAGE,
        NUM_SPEAKERS,
        OUTPUT_DIR,
        OUTPUT_FORMAT,
        SPEAKER_PREFIX,
        WHISPER_MODEL,
        YOUTUBE_URL,
    )


@app.cell(hide_code=True)
def _():
    mo.md(r"""
    ## Class
    """)
    return


@app.class_definition
class Segment(TypedDict):
    """A sentence that Whisper wrote down.

    Attributes:
        start (float): The start time in seconds.
        end (float): The end time in seconds.
        text (str): What was said.
    """

    start: float
    end: float
    text: str


@app.class_definition
class SpeakerTurn(NamedTuple):
    """A stretch of time in which one speaker talks, found by pyannote.

    Attributes:
        start (float): The start time in seconds.
        end (float): The end time in seconds.
        speaker (str): pyannote's label for the speaker, e.g. "SPEAKER_00".
    """

    start: float
    end: float
    speaker: str


@app.function
def format_timestamp(seconds: float) -> str:
    """Formats a time in seconds as a timestamp like "[1m23.4s]".

    Args:
        seconds (float): The time in seconds.

    Returns:
        timestamp (str): The time as "[<minutes>m<seconds>s]".
    """
    minutes = int(seconds // 60)
    timestamp = f"[{minutes}m{seconds % 60:.1f}s]"

    return timestamp


@app.function
def distance_to_turn(time: float, turn: SpeakerTurn) -> float:
    """Measures how far a moment is from the start or end of a speaker turn.

    Args:
        time (float): The moment in seconds.
        turn (SpeakerTurn): The speaker turn.

    Returns:
        distance (float): The number of seconds to the turn's nearest edge.
    """
    to_start = abs(time - turn.start)
    to_end = abs(time - turn.end)
    distance = min(to_start, to_end)

    return distance


@app.function
def find_speaker(segment: Segment, turns: list[SpeakerTurn]) -> str:
    """Finds who said a sentence.

    That is the speaker who talks most during the sentence. When no one talks
    during it, it is the speaker of the nearest turn.

    Args:
        segment (Segment): The sentence.
        turns (list[SpeakerTurn]): All speaker turns of the recording.

    Returns:
        speaker (str): pyannote's label for the speaker, or "?" when the
            recording has no speaker turns at all.
    """
    overlap: dict[str, float] = {}
    for turn in turns:
        latest_start = max(segment["start"], turn.start)
        earliest_end = min(segment["end"], turn.end)
        seconds = earliest_end - latest_start
        if seconds > 0:
            overlap[turn.speaker] = overlap.get(turn.speaker, 0.0) + seconds

    if overlap:
        speaker = max(overlap, key=lambda name: overlap[name])
    elif turns:
        middle = (segment["start"] + segment["end"]) / 2
        nearest = min(turns, key=lambda turn: distance_to_turn(middle, turn))
        speaker = nearest.speaker
    else:
        speaker = "?"

    return speaker


@app.function
def download_youtube_audio(url: str, output_dir: Path) -> Path:
    """Downloads the audio of a YouTube video.

    YouTube only serves its videos to clients that solve a JavaScript challenge,
    so this needs deno or node installed.

    Args:
        url (str): The URL of the YouTube video.
        output_dir (Path): The folder to save the audio file in.

    Returns:
        file_path (Path): The audio file, named after the video's title.

    Raises:
        yt_dlp.utils.DownloadError: When the video can't be downloaded.
    """
    # The options are written inline so that type checkers can check them
    # against yt-dlp's list of options.
    with YoutubeDL(
        {
            "format": "bestaudio/best",
            "paths": {"home": str(output_dir)},
            "outtmpl": "%(title)s.%(ext)s",
            "quiet": True,
            "noprogress": True,
            # yt-dlp only turns on deno by default; also allow node.
            "js_runtimes": {"deno": {}, "node": {}},
        }
    ) as downloader:
        info = downloader.extract_info(url, download=True)
        downloaded_path = downloader.prepare_filename(info)

    file_path = Path(downloaded_path)

    return file_path


@app.function
def load_diarization_pipeline(model_name: str) -> Pipeline:
    """Loads a pyannote speaker diarization pipeline, on the GPU if possible.

    The model needs a free Hugging Face account. One-time setup:

    1. Accept the conditions on the model's page: hf.co/<model_name>.
    2. Create a "Read" token on hf.co/settings/tokens.
    3. Run `uv run hf auth login` and paste the token, or set the HF_TOKEN
       environment variable.

    Args:
        model_name (str): The model's name on Hugging Face.

    Returns:
        pipeline (Pipeline): The loaded pipeline.

    Raises:
        RuntimeError: When the model can't be loaded, usually because of a
            missing token or unaccepted conditions.
    """
    # None = use the token saved by `hf auth login`.
    token = os.environ.get("HF_TOKEN")
    pipeline = Pipeline.from_pretrained(model_name, token=token)
    if pipeline is None:
        raise RuntimeError(
            f"Could not load {model_name}: check the Hugging Face token and "
            f"that you accepted the conditions on hf.co/{model_name}"
        )

    if torch.cuda.is_available():
        gpu = torch.device("cuda")
        pipeline.to(gpu)

    return pipeline


@app.function
def gpu_info() -> dict[str, str]:
    """Collects facts about the GPU setup, to debug a slow or failing run.

    Transcription is much faster on a GPU. If "CUDA available" is "False",
    PyTorch can't use the GPU: check the GPU driver, and check that the
    installed torch was built for CUDA ("built for CUDA" is not "None").

    Returns:
        info (dict[str, str]): The torch version, the CUDA version torch was
            built for, whether CUDA is available and the GPU's name.
    """
    cuda_available = torch.cuda.is_available()
    info = {
        "torch": torch.__version__,
        "built for CUDA": str(torch.version.cuda),
        "CUDA available": str(cuda_available),
    }

    if cuda_available:
        info["GPU"] = torch.cuda.get_device_name(0)

    return info


@app.cell
def _(
    AUDIO_EXTENSIONS,
    DIARIZATION_MODEL,
    INPUT_DIR,
    LANGUAGE,
    NUM_SPEAKERS,
    OUTPUT_DIR,
    OUTPUT_FORMAT,
    SPEAKER_PREFIX,
    WHISPER_MODEL,
    YOUTUBE_URL,
):
    class SpeechToText:
        """Converts recordings into transcripts that show who said what.

        Each recording goes through three steps. Whisper writes down what is
        said, pyannote finds who speaks when, and then each sentence gets the
        speaker who talks most during it. Sentences in a row by the same speaker
        become one paragraph. The transcript is saved in the output folder under
        the recording's name.

        The defaults come from the constants in the Settings section.

        Attributes:
            _input_dir (Path): The folder with the recordings.
            _output_dir (Path): The folder the transcripts are saved in.
            _audio_extensions (tuple[str, ...]): The file types to convert.
            _output_format (str): The transcript's file type, "txt" or "md".
            _language (str | None): The spoken language, None to detect it.
            _num_speakers (int | None): The number of speakers, None to detect
                it.
            _speaker_prefix (str): The start of each speaker's name.
            _input_files (list[Path]): The recordings to convert.
            _whisper_model (whisper.Whisper): The speech to text model.
            _diarization_pipeline (Pipeline): The speaker diarization model.

        Example:
            >>> converter = SpeechToText(num_speakers=2)
            >>> converter.convert()
            [PosixPath('/home/me/notebooks/data/output/interview.txt')]
        """

        def __init__(
            self,
            youtube_url: str | None = YOUTUBE_URL,
            input_dir: Path = INPUT_DIR,
            output_dir: Path = OUTPUT_DIR,
            audio_extensions: tuple[str, ...] = AUDIO_EXTENSIONS,
            output_format: str = OUTPUT_FORMAT,
            whisper_model: str = WHISPER_MODEL,
            language: str | None = LANGUAGE,
            diarization_model: str = DIARIZATION_MODEL,
            num_speakers: int | None = NUM_SPEAKERS,
            speaker_prefix: str = SPEAKER_PREFIX,
        ) -> None:
            """Creates the folders, finds the recordings and loads the models.

            Args:
                youtube_url (str | None): A YouTube video to download into
                    input_dir and convert. None converts every recording in
                    input_dir instead.
                input_dir (Path): The folder with the recordings.
                output_dir (Path): The folder to save the transcripts in.
                audio_extensions (tuple[str, ...]): The file types in input_dir
                    to convert.
                output_format (str): The transcript's file type, "txt" or "md".
                whisper_model (str): The name of the Whisper model.
                language (str | None): The spoken language, None to detect it.
                diarization_model (str): The name of the pyannote model.
                num_speakers (int | None): The number of speakers, None to
                    detect it.
                speaker_prefix (str): The start of each speaker's name, e.g.
                    "Speaker" for "Speaker 1".

            Raises:
                ValueError: When output_format is not "txt" or "md".
                FileNotFoundError: When youtube_url is None and input_dir has no
                    recordings.
            """
            if output_format not in ("txt", "md"):
                raise ValueError(
                    f'Unknown output format "{output_format}": use "txt" or "md"'
                )

            self._input_dir = input_dir
            self._output_dir = output_dir
            self._audio_extensions = audio_extensions
            self._output_format = output_format
            self._language = language
            self._num_speakers = num_speakers
            self._speaker_prefix = speaker_prefix
            self._create_folders()
            self._input_files = self._collect_input_files(youtube_url)
            self._whisper_model = whisper.load_model(whisper_model)
            self._diarization_pipeline = load_diarization_pipeline(diarization_model)

        def _create_folders(self) -> None:
            """Creates the input and output folders if they don't exist yet."""
            self._input_dir.mkdir(parents=True, exist_ok=True)
            self._output_dir.mkdir(parents=True, exist_ok=True)

        def _find_audio_files(self) -> list[Path]:
            """Finds the recordings in the input folder.

            Returns:
                audio_files (list[Path]): The recordings, sorted by name.

            Raises:
                FileNotFoundError: When the input folder has no recordings.
            """
            audio_files: list[Path] = []
            paths = self._input_dir.iterdir()
            for path in sorted(paths):
                suffix = path.suffix.lower()
                if path.is_file() and suffix in self._audio_extensions:
                    audio_files.append(path)

            if not audio_files:
                extensions = ", ".join(self._audio_extensions)
                raise FileNotFoundError(
                    f"No recordings ({extensions}) in {self._input_dir}: put them "
                    f"there, or set YOUTUBE_URL"
                )

            return audio_files

        def _collect_input_files(self, youtube_url: str | None) -> list[Path]:
            """Gets the recordings to convert.

            Args:
                youtube_url (str | None): A YouTube video to download into the
                    input folder. None takes every recording in the input folder
                    instead.

            Returns:
                input_files (list[Path]): The recordings to convert.
            """
            if youtube_url is not None:
                downloaded_file = download_youtube_audio(youtube_url, self._input_dir)
                input_files = [downloaded_file]
            else:
                input_files = self._find_audio_files()

            return input_files

        def _transcribe(self, audio: torch.Tensor) -> list[Segment]:
            """Writes down what is said, sentence by sentence, with Whisper.

            Args:
                audio (torch.Tensor): The recording as 16 kHz mono samples.

            Returns:
                segments (list[Segment]): The sentences with their start and end
                    times.

            Raises:
                TypeError: When Whisper doesn't return a list of sentences.
            """
            # task defaults to "transcribe" (keeps the language); turbo can't
            # do "translate".
            result = self._whisper_model.transcribe(audio, language=self._language)
            raw_segments = result["segments"]
            if not isinstance(raw_segments, list):
                raise TypeError(
                    f"Expected a list of segments from Whisper: {raw_segments}"
                )

            segments: list[Segment] = []
            for raw_segment in raw_segments:
                text = raw_segment["text"].strip()
                segment = Segment(
                    start=raw_segment["start"], end=raw_segment["end"], text=text
                )

                segments.append(segment)

            return segments

        def _find_speaker_turns(self, audio: torch.Tensor) -> list[SpeakerTurn]:
            """Finds who speaks when, with pyannote.

            Args:
                audio (torch.Tensor): The recording as 16 kHz mono samples.

            Returns:
                turns (list[SpeakerTurn]): The speaker turns, in time order.

            Raises:
                TypeError: When the pipeline is not a speaker diarization
                    pipeline, so it doesn't return a DiarizeOutput.
            """
            # pyannote wants a (channel, time) waveform.
            waveform = audio[None]
            diarization = self._diarization_pipeline(
                {"waveform": waveform, "sample_rate": whisper.audio.SAMPLE_RATE},
                num_speakers=self._num_speakers,
            )

            if not isinstance(diarization, DiarizeOutput):
                raise TypeError(
                    f"Expected a DiarizeOutput from pyannote: {diarization}"
                )

            # The "exclusive" version has no overlapping speech, which lines up
            # better with Whisper's sentences.
            annotation = diarization.exclusive_speaker_diarization
            turns: list[SpeakerTurn] = []
            for section, label in annotation:
                speaker = str(label)
                turn = SpeakerTurn(
                    start=section.start, end=section.end, speaker=speaker
                )

                turns.append(turn)

            return turns

        def _format_paragraph(self, start: float, speaker: str, text: str) -> str:
            """Formats the start of a paragraph: timestamp, speaker and text.

            Args:
                start (float): The paragraph's start time in seconds.
                speaker (str): The speaker's name, e.g. "Speaker 1".
                text (str): The paragraph's first sentence.

            Returns:
                paragraph (str): The paragraph in the output format.
            """
            timestamp = format_timestamp(start)
            if self._output_format == "md":
                paragraph = f"**{timestamp} {speaker}:** {text}"
            else:
                paragraph = f"{timestamp} {speaker}: {text}"

            return paragraph

        def _build_transcript(
            self, title: str, segments: list[Segment], turns: list[SpeakerTurn]
        ) -> str:
            """Combines Whisper's sentences and pyannote's speaker turns.

            Each sentence gets the speaker who talks most during it. Sentences
            in a row by the same speaker become one paragraph that starts with a
            timestamp and the speaker's name.

            Args:
                title (str): The transcript's title, used as the heading in
                    Markdown.
                segments (list[Segment]): Whisper's sentences.
                turns (list[SpeakerTurn]): pyannote's speaker turns.

            Returns:
                transcript (str): The transcript, with a blank line between
                    paragraphs.
            """
            # pyannote's label -> name, e.g. "SPEAKER_00" -> "Speaker 1".
            names: dict[str, str] = {}
            paragraphs: list[str] = []
            previous_name = None
            for segment in segments:
                speaker = find_speaker(segment, turns)
                next_name = f"{self._speaker_prefix} {len(names) + 1}"
                name = names.setdefault(speaker, next_name)
                if name == previous_name:
                    paragraphs[-1] += f" {segment['text']}"
                else:
                    paragraph = self._format_paragraph(
                        segment["start"], name, segment["text"]
                    )

                    paragraphs.append(paragraph)
                    previous_name = name

            if self._output_format == "md":
                paragraphs.insert(0, f"# {title}")

            transcript = "\n\n".join(paragraphs)

            return transcript

        def convert_file(self, file_path: Path) -> Path:
            """Converts one recording into a transcript file.

            Args:
                file_path (Path): The recording.

            Returns:
                output_path (Path): The transcript file in the output folder,
                    e.g. "interview.txt" for "interview.mp3".
            """
            # Whisper's loader decodes any format with ffmpeg into 16 kHz mono.
            path_text = str(file_path)
            samples = whisper.load_audio(path_text)
            audio = torch.from_numpy(samples)
            segments = self._transcribe(audio)
            turns = self._find_speaker_turns(audio)
            transcript = self._build_transcript(file_path.stem, segments, turns)
            output_path = self._output_dir / f"{file_path.stem}.{self._output_format}"
            output_path.write_text(transcript, encoding="utf-8")

            return output_path

        def convert(self) -> list[Path]:
            """Converts every recording into a transcript file, one by one.

            Returns:
                output_paths (list[Path]): The transcript files, in the same
                    order as the recordings.
            """
            output_paths: list[Path] = []
            for file_path in mo.status.progress_bar(
                self._input_files, title="Converting"
            ):
                output_path = self.convert_file(file_path)
                output_paths.append(output_path)

            return output_paths

    return (SpeechToText,)


@app.cell(hide_code=True)
def _():
    mo.md(r"""
    ## Run Workflow
    """)
    return


@app.cell
def _(SpeechToText):
    converter = SpeechToText()
    converter.convert()
    return


@app.cell(hide_code=True)
def _():
    mo.md(r"""
    ## GPU check (optional)

    Transcription is much faster on a GPU. If a run is slow or fails, this
    shows whether PyTorch can use the GPU.
    """)
    return


@app.cell
def _():
    gpu_info()
    return


if __name__ == "__main__":
    app.run()
