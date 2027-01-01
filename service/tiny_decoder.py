"""A single pre-norm causal decoder. Full-sequence cross entropy, handwritten NumPy gradients."""

import numpy as np

SCENES = ("space", "ocean", "city", "forest")
MOODS = ("mystery", "comedy", "action")
TITLES = (
    "eclipse",
    "orbit",
    "nova",
    "abyss",
    "bubbles",
    "tide",
    "shadow",
    "taxi",
    "chase",
    "mist",
    "acorn",
    "wild",
)
# Hold out this combination of opening words across all 12 title pairs.
OPENINGS = ("i like", "we want", "we like", "they like", "they want", "i want")
WIDTH, HEADS, DIM, FF, LENGTH = 12, 2, 6, 24, 6
WORDS = tuple("i we they like want and play".split()) + SCENES + MOODS + TITLES
VOCAB = {w: i for i, w in enumerate(WORDS)}


def examples():
    return np.array(
        [
            [
                VOCAB[w]
                for w in (
                    prefix
                    + " "
                    + SCENES[i // 3]
                    + " and "
                    + MOODS[i % 3]
                    + " play "
                    + title
                ).split()
            ]
            for prefix in OPENINGS
            for i, title in enumerate(TITLES)
        ]
    )


DATA = examples()
TRAIN, TEST = DATA[:-12], DATA[-12:]


def softmax(x):
    p = np.exp(x - x.max(axis=-1, keepdims=True))
    return p / p.sum(axis=-1, keepdims=True)


def norm(x):
    z = x - x.mean(axis=-1, keepdims=True)
    inv = 1 / np.sqrt((z * z).mean(axis=-1, keepdims=True) + 1e-5)
    return z * inv, inv


def norm_back(d, y, inv):
    return inv * (
        d - d.mean(axis=-1, keepdims=True) - y * (d * y).mean(axis=-1, keepdims=True)
    )


def linear_grad(x, d):
    return x.reshape(-1, x.shape[-1]).T @ d.reshape(-1, d.shape[-1])


def init(seed):
    rng = np.random.default_rng(seed)

    def matrix(a, b, scale=None):
        return rng.normal(0, scale or a**-0.5, (a, b))

    return dict(
        word=matrix(len(WORDS), WIDTH, 0.16),
        pos=matrix(LENGTH, WIDTH, 0.07),
        qkv=matrix(WIDTH, 3 * WIDTH),
        out=matrix(WIDTH, WIDTH),
        up=matrix(WIDTH, FF),
        down=matrix(FF, WIDTH),
        vocab=matrix(WIDTH, len(WORDS)),
    )


def forward(w, ids, targets=None, mute=-1, *, ratings=None, seen=None):
    """Language training predicts every position. Movie ranking uses the last query only."""
    b, t = ids.shape
    x = w["word"][ids] + w["pos"][:t]
    rank = ratings is not None
    if rank:
        x += w["stars"][ratings]
    a, inv = norm(x)
    q, k, v = (a @ w["qkv"]).reshape(b, t, 3, HEADS, DIM).transpose(2, 0, 3, 1, 4)
    score = q @ k.swapaxes(-1, -2) / np.sqrt(DIM)
    att = softmax(np.where(np.tri(t, dtype=bool), score, -np.inf))
    gate = (np.arange(HEADS) != mute)[None, :, None, None]
    mix = ((att @ v) * gate).transpose(0, 2, 1, 3).reshape(b, t, WIDTH)
    r = x + mix @ w["out"]
    n, rinv = norm(r)
    u = n @ w["up"]
    # Smooth SiLU activation in the position-wise feed-forward network.
    sigmoid = 1 / (1 + np.exp(-u))
    hidden = u * sigmoid
    y, yinv = norm(r + hidden @ w["down"])
    final = y[:, -1:] if rank else y
    logits = final @ w["vocab"]
    if seen is not None:
        if not rank or seen.shape != (b, logits.shape[-1]) or seen.all(axis=1).any():
            raise ValueError("Expected at least one eligible title per history")
        logits = np.where(seen[:, None, :], -np.inf, logits)
    p = softmax(logits)
    if targets is None:
        return p, att
    if mute != -1:
        raise ValueError("head masking is for inference only")
    steps = final.shape[1]
    index = (np.arange(b)[:, None], np.arange(steps), targets)
    if not p[index].all():
        raise ValueError("Target must be eligible")
    loss = -np.log(p[index]).mean()
    d = p.copy()
    d[index] -= 1
    d /= b * steps
    g = {"vocab": linear_grad(final, d)}
    dy = np.zeros_like(y)
    dy[:, -steps:] = d @ w["vocab"].T
    dr = norm_back(dy, y, yinv)
    g["down"] = linear_grad(hidden, dr)
    du = (dr @ w["down"].T) * sigmoid * (1 + u * (1 - sigmoid))
    g["up"] = linear_grad(n, du)
    dr = dr + norm_back(du @ w["up"].T, n, rinv)
    g["out"] = linear_grad(mix, dr)
    dm = (dr @ w["out"].T).reshape(b, t, HEADS, DIM).transpose(0, 2, 1, 3)
    dv = att.swapaxes(-1, -2) @ dm
    da = dm @ v.swapaxes(-1, -2)
    ds = att * (da - (da * att).sum(axis=-1, keepdims=True)) / np.sqrt(DIM)
    dq, dk = ds @ k, ds.swapaxes(-1, -2) @ q
    dqkv = np.stack((dq, dk, dv), axis=2).transpose(0, 3, 2, 1, 4).reshape(b, t, -1)
    g["qkv"] = linear_grad(a, dqkv)
    dx = dr + norm_back(dqkv @ w["qkv"].T, a, inv)
    g["pos"] = np.zeros_like(w["pos"])
    g["pos"][:t] = dx.sum(axis=0)
    g["word"] = np.zeros_like(w["word"])
    np.add.at(g["word"], ids, dx)
    if rank:
        g["stars"] = np.zeros_like(w["stars"])
        np.add.at(g["stars"], ratings, dx)
    return float(loss), g


class Trainer:
    def __init__(self, seed=42):
        self.seed = seed
        self.w = init(seed)
        self.step = 0
        self.m, self.v = (
            {k: np.zeros_like(x) for k, x in self.w.items()} for _ in range(2)
        )

    def update(self):
        loss, grad = forward(self.w, TRAIN[:, :-1], TRAIN[:, 1:])
        self.apply(grad)
        return loss

    def apply(self, grad, rate=0.018):
        self.step += 1
        for name, g in grad.items():
            self.m[name] = 0.9 * self.m[name] + 0.1 * g
            self.v[name] = 0.999 * self.v[name] + 0.001 * g * g
            self.w[name] -= (
                rate
                * (self.m[name] / (1 - 0.9**self.step))
                / (np.sqrt(self.v[name] / (1 - 0.999**self.step)) + 1e-8)
            )
