import marimo

__generated_with = "0.23.14"
app = marimo.App()

with app.setup:
    # Imports. They live in marimo's setup cell, which marimo always shows at
    # the top, so that the functions and classes below can use them in type
    # hints that type checkers understand.
    import os
    from html import escape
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
       is said, sentence by sentence, with start and end times. It only hears
       words, not voices, so it can't tell who is speaking.
    2. [pyannote](https://github.com/pyannote/pyannote-audio) does what Whisper
       can't: it finds who speaks when ("speaker diarization"). It tells voices
       apart, but doesn't know names, so the speakers are called "Speaker 1",
       "Speaker 2", and so on.

    Each sentence then gets the speaker who talks most during it, and
    sentences in a row by the same speaker become one paragraph.

    - **Input:** every audio file (mp3, m4a, wav, ...) and video file (mp4,
      mov, mkv, ...) in `data/input/`, or a YouTube video. Of a video only the
      sound is used, so there's no need to extract the audio first.
    - **Output:** one file per recording in `data/output/`, named after the
      recording: a transcript (`.txt` or `.md`) or subtitles (`.srt` or
      `.vtt`).

    ## How to run

    **One-time setup**

    1. Install [uv](https://docs.astral.sh/uv/). It installs Python and the
       package versions this notebook was tested with.
    2. Install [ffmpeg](https://ffmpeg.org/download.html). It reads the sound
       from audio and video files, in almost any format.
    3. Only for YouTube videos: install [node](https://nodejs.org) or
       [deno](https://deno.com). YouTube only hands out videos to programs that
       solve a JavaScript puzzle, and the downloader (yt-dlp) needs one of
       these to solve it.
    4. In the repository's root folder, run `uv sync` to install the Python
       packages.
    5. Get access to pyannote's model. It's free, but its makers ask you to
       accept their conditions first, and the download checks that with a
       Hugging Face token. Whisper's models need no account.
        1. Make a free [Hugging Face](https://huggingface.co) account, and
           accept the conditions on
           [pyannote/speaker-diarization-community-1](https://huggingface.co/pyannote/speaker-diarization-community-1).
        2. Create a "Read" token on
           [huggingface.co/settings/tokens](https://huggingface.co/settings/tokens).
        3. Run `uv run hf auth login` and paste the token, or put it in the
           `HF_TOKEN` environment variable.

    **Each run**

    1. Put your recordings in `data/input/`, or set `YOUTUBE_URL` in the
       Settings section. The `data/` folders are created on the first run.
    2. Check the Settings section, especially `LANGUAGE`, `NUM_SPEAKERS` and
       `WHISPER_MODEL`.
    3. Open the notebook with `uv run marimo edit notebooks/speech_to_text.py`
       and run all cells. Or run it without the editor:
       `uv run python notebooks/speech_to_text.py`.
    4. The transcripts are in `data/output/`.

    The first run downloads the models (about 1.5 GB for `turbo`). If a run is
    slow, the GPU check at the bottom shows whether the GPU is used.

    ## Choosing a Whisper model

    Bigger models make fewer mistakes, but need more memory and time. These
    times were measured on a 1-minute recording and scaled up to 1 hour, on an
    NVIDIA RTX 3070 (8 GB) and on an AMD Ryzen 5 5600X (6 cores) without the
    GPU:

    | Model | GPU memory | 1 hour on the GPU | 1 hour on the CPU | Accuracy |
    | --- | --- | --- | --- | --- |
    | `tiny`, `base` | ~1 GB | not measured | ~5 min | lowest |
    | `small` | ~1.5 GB | ~3 min | ~12 min | fair |
    | `medium` | ~4.5 GB | ~5 min | ~33 min | good |
    | `turbo` (default) | ~4.5 GB | ~2 min | ~21 min | close to `large` |
    | `large` | ~10 GB | not measured | not measured | best |

    pyannote comes on top of this: about 1.5 GB of GPU memory, and about 1.5
    minutes per hour of audio on the GPU, or 27 minutes on the CPU. The GPU
    memory of `tiny`, `base` and `large` is OpenAI's estimate.

    - **NVIDIA GPU with 8 GB or more:** `turbo`. Together with pyannote it
      uses about 6 GB.
    - **NVIDIA GPU with less than 8 GB:** `small`.
    - **No NVIDIA GPU:** still `turbo`. On a CPU it's faster than `medium`, and
      pyannote takes about as long as Whisper, so a smaller model saves less
      time than you'd expect. Pick `base` only when speed matters more than
      accuracy.
    - **12 GB or more of GPU memory, and accuracy matters most:** `large`. It's
      slower than `turbo` and only slightly more accurate.
    - **English only:** `tiny.en`, `base.en`, `small.en` and `medium.en` are a
      bit more accurate for English than the versions for all languages.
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
    # audio and video file in INPUT_DIR.
    YOUTUBE_URL: str | None = None

    # Input and output folders, inside the project root (the folder above
    # notebooks/). They are created when they don't exist yet.
    _notebook_dir = mo.notebook_dir()
    if _notebook_dir is None:
        raise RuntimeError("Can't find the folder this notebook is in")

    PROJECT_ROOT = _notebook_dir.parent
    INPUT_DIR = PROJECT_ROOT / "data" / "input"
    OUTPUT_DIR = PROJECT_ROOT / "data" / "output"

    # File types in INPUT_DIR that get converted. Of a video only the sound is
    # used, so there's no need to extract the audio first. Any format that
    # ffmpeg can read works, so you can add more.
    AUDIO_EXTENSIONS = (".mp3", ".m4a", ".wav", ".flac", ".ogg", ".opus", ".webm")
    VIDEO_EXTENSIONS = (".mp4", ".m4v", ".mov", ".mkv", ".avi")
    INPUT_EXTENSIONS = AUDIO_EXTENSIONS + VIDEO_EXTENSIONS

    # Output file type:
    # - "txt": a transcript in plain text, one paragraph per speaker turn.
    # - "md": the same in Markdown, with the timestamps and speakers in bold.
    # - "srt": subtitles, one per sentence, for video players and editors.
    # - "vtt": subtitles (WebVTT) for video on web pages. Each subtitle is also
    #   tagged with its speaker.
    OUTPUT_FORMAT = "txt"

    # Whisper model for speech to text: "tiny", "base", "small", "medium",
    # "turbo" or "large". See "Choosing a Whisper model" in the introduction.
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
        DIARIZATION_MODEL,
        INPUT_DIR,
        INPUT_EXTENSIONS,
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
    ## Functions
    """)
    return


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
def format_subtitle_time(seconds: float, decimal_mark: str) -> str:
    """Formats a time in seconds as a subtitle time like "00:01:23,400".

    Args:
        seconds (float): The time in seconds.
        decimal_mark (str): The mark before the milliseconds: "," for SRT and
            "." for VTT.

    Returns:
        subtitle_time (str): The time as "HH:MM:SS<decimal_mark>mmm".
    """
    milliseconds = round(seconds * 1000)
    hours, milliseconds = divmod(milliseconds, 3_600_000)
    minutes, milliseconds = divmod(milliseconds, 60_000)
    whole_seconds, milliseconds = divmod(milliseconds, 1000)
    subtitle_time = (
        f"{hours:02d}:{minutes:02d}:{whole_seconds:02d}{decimal_mark}{milliseconds:03d}"
    )

    return subtitle_time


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


@app.cell(hide_code=True)
def _():
    mo.md(r"""
    ## Classes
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

    def overlap_with(self, start: float, end: float) -> float:
        """Measures how long the turn overlaps with a stretch of time.

        Args:
            start (float): The start of the stretch in seconds.
            end (float): The end of the stretch in seconds.

        Returns:
            overlap (float): The overlap in seconds, 0.0 when there is none.
        """
        latest_start = max(start, self.start)
        earliest_end = min(end, self.end)
        overlap = max(earliest_end - latest_start, 0.0)

        return overlap

    def distance_to(self, time: float) -> float:
        """Measures how far a moment is from the start or end of the turn.

        Args:
            time (float): The moment in seconds.

        Returns:
            distance (float): The number of seconds to the turn's nearest edge.
        """
        to_start = abs(time - self.start)
        to_end = abs(time - self.end)
        distance = min(to_start, to_end)

        return distance


@app.cell
def _(
    DIARIZATION_MODEL,
    INPUT_DIR,
    INPUT_EXTENSIONS,
    LANGUAGE: str | None,
    NUM_SPEAKERS: int | None,
    OUTPUT_DIR,
    OUTPUT_FORMAT,
    SPEAKER_PREFIX,
    WHISPER_MODEL,
    YOUTUBE_URL: str | None,
):
    class SpeechToText:
        """Converts recordings into transcripts that show who said what.

        Each recording goes through three steps. Whisper writes down what is
        said, pyannote finds who speaks when, and then each sentence gets the
        speaker who talks most during it. The result is saved in the output
        folder under the recording's name: a transcript, in which sentences in a
        row by the same speaker become one paragraph, or subtitles with one
        subtitle per sentence.

        The defaults come from the constants in the Settings section.

        Attributes:
            _input_dir (Path): The folder with the recordings.
            _output_dir (Path): The folder the transcripts are saved in.
            _input_extensions (tuple[str, ...]): The file types to convert.
            _output_format (str): The output file type: "txt", "md", "srt" or
                "vtt".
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
            input_extensions: tuple[str, ...] = INPUT_EXTENSIONS,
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
                input_extensions (tuple[str, ...]): The file types in input_dir
                    to convert.
                output_format (str): The output file type: "txt" or "md" for a
                    transcript, "srt" or "vtt" for subtitles.
                whisper_model (str): The name of the Whisper model.
                language (str | None): The spoken language, None to detect it.
                diarization_model (str): The name of the pyannote model.
                num_speakers (int | None): The number of speakers, None to
                    detect it.
                speaker_prefix (str): The start of each speaker's name, e.g.
                    "Speaker" for "Speaker 1".

            Raises:
                ValueError: When output_format is not "txt", "md", "srt" or
                    "vtt".
                FileNotFoundError: When youtube_url is None and input_dir has no
                    recordings.
            """
            if output_format not in ("txt", "md", "srt", "vtt"):
                raise ValueError(
                    f'Unknown output format "{output_format}": use "txt", "md", '
                    f'"srt" or "vtt"'
                )

            self._input_dir = input_dir
            self._output_dir = output_dir
            self._input_extensions = input_extensions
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

        @staticmethod
        def _find_speaker(segment: Segment, turns: list[SpeakerTurn]) -> str:
            """Finds who said a sentence.

            That is the speaker who talks most during the sentence. When no one
            talks during it, it is the speaker of the nearest turn.

            Args:
                segment (Segment): The sentence.
                turns (list[SpeakerTurn]): All speaker turns of the recording.

            Returns:
                speaker (str): pyannote's label for the speaker, or "?" when the
                    recording has no speaker turns at all.
            """
            overlap: dict[str, float] = {}
            for turn in turns:
                seconds = turn.overlap_with(segment["start"], segment["end"])
                if seconds > 0:
                    overlap[turn.speaker] = overlap.get(turn.speaker, 0.0) + seconds

            if overlap:
                speaker = max(overlap, key=lambda name: overlap[name])
            elif turns:
                middle = (segment["start"] + segment["end"]) / 2
                nearest = min(turns, key=lambda turn: turn.distance_to(middle))
                speaker = nearest.speaker
            else:
                speaker = "?"

            return speaker

        def _find_recordings(self) -> list[Path]:
            """Finds the recordings in the input folder.

            Returns:
                recordings (list[Path]): The recordings, sorted by name.

            Raises:
                FileNotFoundError: When the input folder has no recordings.
            """
            recordings: list[Path] = []
            paths = self._input_dir.iterdir()
            for path in sorted(paths):
                suffix = path.suffix.lower()
                if path.is_file() and suffix in self._input_extensions:
                    recordings.append(path)

            if not recordings:
                extensions = ", ".join(self._input_extensions)
                raise FileNotFoundError(
                    f"No recordings ({extensions}) in {self._input_dir}: put them "
                    f"there, or set YOUTUBE_URL"
                )

            return recordings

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
                input_files = self._find_recordings()

            return input_files

        def _transcribe(self, audio: torch.Tensor) -> list[Segment]:
            """Writes down what is said, sentence by sentence, with Whisper.

            Args:
                audio (torch.Tensor): The recording as 16 kHz mono samples.

            Returns:
                segments (list[Segment]): The sentences with their start and end
                    times, all within the recording.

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

            # Whisper hears 30 seconds at a time and pads the last piece with
            # silence, in which it sometimes makes up sentences. Those start
            # after the end of the recording, so they are dropped.
            duration = audio.shape[0] / whisper.audio.SAMPLE_RATE
            segments: list[Segment] = []
            for raw_segment in raw_segments:
                if raw_segment["start"] >= duration:
                    continue

                end = min(raw_segment["end"], duration)
                text = raw_segment["text"].strip()
                segment = Segment(start=raw_segment["start"], end=end, text=text)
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

        def _name_speakers(
            self, segments: list[Segment], turns: list[SpeakerTurn]
        ) -> list[str]:
            """Finds who said each sentence, and names the speakers.

            The speakers are numbered in the order in which they first speak,
            e.g. "Speaker 1" for the first one.

            Args:
                segments (list[Segment]): Whisper's sentences.
                turns (list[SpeakerTurn]): pyannote's speaker turns.

            Returns:
                names (list[str]): The speaker's name for each sentence.
            """
            # pyannote's label -> name, e.g. "SPEAKER_00" -> "Speaker 1".
            label_names: dict[str, str] = {}
            names: list[str] = []
            for segment in segments:
                label = self._find_speaker(segment, turns)
                next_name = f"{self._speaker_prefix} {len(label_names) + 1}"
                name = label_names.setdefault(label, next_name)
                names.append(name)

            return names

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
            names = self._name_speakers(segments, turns)
            paragraphs: list[str] = []
            previous_name = None
            for segment, name in zip(segments, names, strict=True):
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

        def _format_cue(self, number: int, segment: Segment, text: str) -> str:
            """Formats one subtitle: its number (SRT only), times and text.

            Args:
                number (int): The subtitle's number, counted from 1.
                segment (Segment): The sentence the subtitle shows.
                text (str): The text to show.

            Returns:
                cue (str): The subtitle in the output format.
            """
            if self._output_format == "srt":
                start = format_subtitle_time(segment["start"], ",")
                end = format_subtitle_time(segment["end"], ",")
                cue = f"{number}\n{start} --> {end}\n{text}"
            else:
                start = format_subtitle_time(segment["start"], ".")
                end = format_subtitle_time(segment["end"], ".")
                cue = f"{start} --> {end}\n{text}"

            return cue

        def _build_subtitles(
            self, segments: list[Segment], turns: list[SpeakerTurn]
        ) -> str:
            """Turns Whisper's sentences into subtitles, one per sentence.

            A subtitle starts with the speaker's name when the speaker changes.
            VTT also tags every subtitle with its speaker, e.g. "<v Speaker 1>",
            which web players and scripts can use.

            Args:
                segments (list[Segment]): Whisper's sentences.
                turns (list[SpeakerTurn]): pyannote's speaker turns.

            Returns:
                subtitles (str): The subtitles in the output format.
            """
            names = self._name_speakers(segments, turns)
            named_segments = zip(segments, names, strict=True)
            cues: list[str] = []
            previous_name = None
            for number, (segment, name) in enumerate(named_segments, start=1):
                text = segment["text"]
                if self._output_format == "vtt":
                    # VTT reads "&", "<" and ">" as markup.
                    text = escape(text, quote=False)

                if name != previous_name:
                    text = f"{name}: {text}"

                if self._output_format == "vtt":
                    text = f"<v {name}>{text}"

                cue = self._format_cue(number, segment, text)
                cues.append(cue)
                previous_name = name

            if self._output_format == "vtt":
                cues.insert(0, "WEBVTT")

            cue_text = "\n\n".join(cues)
            subtitles = f"{cue_text}\n"

            return subtitles

        def convert_file(self, file_path: Path) -> Path:
            """Converts one recording into a transcript or subtitle file.

            Args:
                file_path (Path): The recording.

            Returns:
                output_path (Path): The file in the output folder, e.g.
                    "interview.txt" or "interview.srt" for "interview.mp3".

            Raises:
                RuntimeError: When ffmpeg can't read the sound in the file, for
                    example a video without a sound track.
            """
            # Whisper's loader decodes any format with ffmpeg into 16 kHz mono.
            # Of a video it only decodes the sound.
            path_text = str(file_path)
            try:
                samples = whisper.load_audio(path_text)
            except RuntimeError as error:
                raise RuntimeError(
                    f"Can't read the sound in {file_path.name}: is it an audio file, "
                    f"or a video with a sound track?"
                ) from error

            audio = torch.from_numpy(samples)
            segments = self._transcribe(audio)
            turns = self._find_speaker_turns(audio)
            if self._output_format in ("srt", "vtt"):
                output_text = self._build_subtitles(segments, turns)
            else:
                output_text = self._build_transcript(file_path.stem, segments, turns)

            output_path = self._output_dir / f"{file_path.stem}.{self._output_format}"
            output_path.write_text(output_text, encoding="utf-8")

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
