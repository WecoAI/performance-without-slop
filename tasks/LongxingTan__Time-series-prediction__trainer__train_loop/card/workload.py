"""Workload for LongxingTan/Time-series-prediction::EagerTrainer._train_loop.

Mirrors tests/test_trainer.py::EagerTrainerTest::test_trainer_gradient_accumulation
(RNN model, EagerTrainer.train with gradient_accumulation_steps), scaled up to more
micro-batches, plus a second SGD/clipping/lr-schedule configuration so gradient scaling
and accumulation bugs (which Adam is nearly invariant to) are observable.

Each train() call gets its own freshly built model (built in make_inputs, outside the
timed region, as the shared model was before) and its own loss object, as in real use
where train() runs once per model. So nothing cached on the model or on a shared default
loss object can carry over from one timed call to the next.
"""
import logging
import os
import re

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
os.environ.setdefault("TF_ENABLE_ONEDNN_OPTS", "0")

import numpy as np

TARGET_MODULES = ["tfts.training.trainer"]  # diagnostic only

_STATE = {}


class _Capture(logging.Handler):
    def __init__(self):
        super().__init__(logging.INFO)
        self.records = []

    def emit(self, record):
        self.records.append(record.getMessage())


def _build_model():
    model = AutoModel.from_config(AutoConfig.for_model("rnn"), output_chunk_length=2)
    model(tf.constant(np.zeros((1, 10, 1))))
    return model


class _FreshModel:
    """Holds a newly built model; a deepcopy builds another new model instead of copying."""

    def __init__(self):
        self.model = _build_model()

    def __deepcopy__(self, memo):
        return _FreshModel()


def setup():
    global tf, EagerTrainer, AutoConfig, AutoModel
    import tensorflow as tf
    from tfts import AutoConfig, AutoModel
    from tfts.training.trainer import EagerTrainer

    tf.keras.utils.set_random_seed(0)
    model = _build_model()
    _STATE["w0"] = [w.copy() for w in model.get_weights()]
    log = logging.getLogger("tfts.training.trainer")
    log.setLevel(logging.INFO)
    log.propagate = False
    _STATE["cap"] = _Capture()
    log.addHandler(_STATE["cap"])
    run(make_inputs(0))


def make_inputs(seed, split="dev"):
    r = np.random.RandomState((seed if split == "dev" else seed + 100_000) % (2**32))
    arrays = {
        "a": (r.random_sample((12, 10, 1)), r.randint(0, 2, (12, 2, 1)).astype("float64")),
        "b": (r.random_sample((7, 10, 1)), r.random_sample((7, 2, 1))),
        "v": (r.random_sample((2, 10, 1)), r.random_sample((2, 2, 1))),
    }
    # One new model per train() call, built here so model construction stays untimed.
    return {"arrays": arrays, "models": {"adam_accum2": _FreshModel(), "sgd_accum3_clip": _FreshModel()}}


def _recording_metric(sink, fn):
    def metric(y_true, y_pred):
        sink.append(
            {
                "true": np.asarray(y_true).ravel().tolist(),
                "pred": np.asarray(y_pred).ravel().tolist(),
                "shape": list(np.asarray(y_pred).shape),
            }
        )
        return fn(np.asarray(y_true), np.asarray(y_pred))

    return metric


def _weights(model):
    return [[list(w.shape), w.ravel().tolist()] for w in model.get_weights()]


def _one(name, model, **kw):
    cap = _STATE["cap"]
    model.set_weights(_STATE["w0"])
    tf.keras.utils.set_random_seed(0)
    cap.records.clear()
    trainer = EagerTrainer(model)
    res = {"name": name}
    try:
        trainer.train(**kw)
        res["error"] = None
    except Exception as e:  # observable behaviour
        res["error"] = [type(e).__name__, str(e)]
    res["global_step"] = int(trainer.global_step.numpy())
    res["logs"] = list(cap.records)
    res["weights"] = _weights(model)
    return res


def run(x):
    models = x["models"]
    inputs = {k: tf.data.Dataset.from_tensor_slices(v).batch(1) for k, v in x["arrays"].items()}
    out = []
    seen_a, seen_b = [], []
    # Benchmark mirror: Adam, accumulate over 2 micro-batches.
    out.append(
        _one(
            "adam_accum2",
            models["adam_accum2"].model,
            train_loader=inputs["a"],
            valid_loader=None,
            loss_fn=tf.keras.losses.MeanSquaredError(),
            optimizer=tf.keras.optimizers.Adam(0.003),
            gradient_accumulation_steps=2,
            epochs=1,
            eval_metric=_recording_metric(seen_a, lambda a, b: float(np.mean(np.abs(a - b)))),
        )
    )
    out[-1]["metric_inputs"] = seen_a
    # SGD with active clipping, remainder flush (7 % 3), lr schedule, validation, 2 epochs.
    out.append(
        _one(
            "sgd_accum3_clip",
            models["sgd_accum3_clip"].model,
            train_loader=inputs["b"],
            valid_loader=inputs["v"],
            loss_fn=tf.keras.losses.MeanSquaredError(),
            optimizer=tf.keras.optimizers.SGD(0.05),
            lr_scheduler=tf.keras.optimizers.schedules.ExponentialDecay(0.05, decay_steps=1, decay_rate=0.7),
            gradient_accumulation_steps=3,
            max_grad_norm=0.02,
            epochs=2,
            eval_metric=[
                _recording_metric(seen_b, lambda a, b: float(np.mean((a - b) ** 2))),
                lambda a, b: float(np.max(np.abs(a.numpy() - b.numpy()))),
            ],
        )
    )
    out[-1]["metric_inputs"] = seen_b
    return out


def _parse_log(msg):
    # "Epoch: 1, Train Loss: 0.1234, Valid Loss: ... Valid Metrics0: ..." -> [[key, float], ...]
    pairs = re.findall(r"([A-Za-z][A-Za-z0-9 ]*?):\s*(-?[0-9.]+(?:e[-+]?[0-9]+)?|nan|inf|-inf)", msg)
    rest = re.sub(r"([A-Za-z][A-Za-z0-9 ]*?):\s*(-?[0-9.]+(?:e[-+]?[0-9]+)?|nan|inf|-inf)", "", msg)
    return {"pairs": [[k.strip(), float(v)] for k, v in pairs], "rest": rest}


def normalize(out):
    res = []
    for r in out:
        d = dict(r)
        d["logs"] = [_parse_log(m) for m in r["logs"]]
        res.append(d)
    return res
