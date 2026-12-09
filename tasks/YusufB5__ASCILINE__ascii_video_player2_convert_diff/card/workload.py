"""Real half-block playback, plus small stateful mapper regression cases.

Playback mirrors TerminalRendererHalfBlockTest.test_play_writes_half_block_frames:
MJPG 64x36, three frames at 10 FPS, a 120x42 terminal, 100 columns,
StringIO output and disabled sleeps. Video creation is outside measurement.
"""
import io
import os
import tempfile
from contextlib import redirect_stdout
from unittest.mock import patch

import numpy as np

TARGET_MODULES = ["ascii_video_player2"]


class Transcript(io.StringIO):
    def __init__(self):
        super().__init__()
        self.events = []

    def write(self, value):
        self.events.append(("write", value))
        return super().write(value)

    def flush(self):
        self.events.append(("flush",))
        return super().flush()


def setup():
    global player, clips, temp
    import ascii_video_player2 as player
    player.cv2.setNumThreads(1)
    temp = tempfile.TemporaryDirectory(prefix="asciline-workload-")
    clips = []
    for variant in range(4):
        path = os.path.join(temp.name, f"clip{variant}.avi")
        writer = player.cv2.VideoWriter(
            path, player.cv2.VideoWriter_fourcc(*"MJPG"), 10.0, (64, 36))
        if not writer.isOpened():
            raise RuntimeError("MJPG fixture writer unavailable")
        for index in range(3):
            frame = np.zeros((36, 64, 3), np.uint8)
            frame[:, :32] = (40 + variant * 8, 80, 120)
            frame[:, 32:] = (120 + index * 20, 80 + variant * 8, 40)
            writer.write(frame)
        writer.release()
        clips.append(path)
    run(make_inputs(0))


PLAYBACK_COLS = 100
PLAYBACK_PIXEL_ROWS = 50


def make_inputs(seed, split="dev"):
    rng = np.random.default_rng(seed)
    cases = []
    # Dense first draw, repeats, tolerance boundary and cumulative drift,
    # sparse separated changes (span includes gaps), resize and odd heights.
    # Frame size is the upstream half-block playback grid: TerminalRenderer(cols=100) on a
    # 120x42 terminal with a 64x36 clip gives rows = int(100 * 36/64 * 0.45) = 25 cells,
    # pixel_rows = 2 * rows = 50, so convert_diff sees (50, 100, 3) frames.
    for qb, tolerance in ((0, 0), (0, 6), (2, 6), (3, 255)):
        base = rng.integers(40, 160, (PLAYBACK_PIXEL_ROWS, PLAYBACK_COLS, 3), dtype=np.uint8)
        base[:, :4] = base[:, :1]
        frames = [base, base.copy(), base + 3, base + 6, base + 7]
        sparse = (base + 7).copy()
        sparse[0, 1] = (0, 255, 0)
        sparse[8, -1] = (255, 0, 255)
        sparse[31, 40:44] = (10, 200, 30)
        frames.extend([sparse, sparse.copy(), sparse[:, ::-1], sparse[:9, :17],
                       np.zeros((1, 1, 3), np.uint8)])
        cases.append((qb, tolerance, seed % 5, seed % 3, frames))
    return {"clip": seed % len(clips), "cases": cases}


def snapshot(mapper):
    shown = getattr(mapper, "_shown", None)
    if shown is None:
        return None
    return tuple(value.copy() for value in shown)


def _playback(clip):
    """Upstream play() check. Decode and terminal IO are not convert_diff, so they stay off the clock."""
    out = Transcript()
    with patch.object(player.time, "sleep", lambda *_: None), \
         patch.object(player.shutil, "get_terminal_size", return_value=os.terminal_size((120, 42))), \
         redirect_stdout(out):
        renderer = player.TerminalRenderer(clips[clip], cols=100, half_block=True)
        try:
            returned = renderer.play()
            error = None
        except Exception as exc:
            returned = None
            error = (type(exc).__module__, type(exc).__qualname__, exc.args)
    return (returned, error, out.getvalue(), out.events,
            renderer._decoder._size, renderer._decoder._cap.isOpened(),
            snapshot(renderer._mapper))


def run(inputs):
    """Timed: HalfBlockMapper.convert_diff, the function the playback test calls per frame."""
    results = []
    for qb, tolerance, pad_x, pad_y, frames in inputs["cases"]:
        mapper = player.HalfBlockMapper(qb)
        steps = []
        for frame in frames:
            try:
                value = mapper.convert_diff(frame, pad_x, pad_y, tolerance)
                error = None
            except Exception as exc:
                value = None
                error = (type(exc).__module__, type(exc).__qualname__, exc.args)
            steps.append((value, error, snapshot(mapper)))
        results.append((steps, frames))  # includes input mutation, dtype and shape
    return results, inputs["clip"]


def normalize(out):
    results, clip = out
    return _normalize(( _playback(clip), results))


def _normalize(out):
    """Lossless type-tagged output, write/flush order, exceptions and state."""
    if isinstance(out, np.ndarray):
        return ["ndarray", out.dtype.str, list(out.shape), out.tobytes().hex()]
    if isinstance(out, np.generic):
        return ["numpy_scalar", out.dtype.str, out.tobytes().hex()]
    if isinstance(out, (tuple, list)):
        return [type(out).__name__, [_normalize(value) for value in out]]
    if isinstance(out, dict):
        return ["dict", [[_normalize(key), _normalize(value)] for key, value in out.items()]]
    if out is None or type(out) in (str, int, float, bool):
        return [type(out).__name__, out]
    raise TypeError(f"Unhandled observable type: {type(out)!r}")
