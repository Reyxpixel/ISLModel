import torch
from torch import nn


class SignBiLSTM(nn.Module):
    """Two-layer bidirectional LSTM over the frame features, then a linear classifier."""

    def __init__(self, n_features, n_classes, hidden=128, layers=2, dropout=0.3):
        super().__init__()
        self.lstm = nn.LSTM(n_features, hidden, num_layers=layers, batch_first=True,
                            bidirectional=True, dropout=dropout)
        self.head = nn.Sequential(nn.Dropout(dropout), nn.Linear(4 * hidden, n_classes))

    def forward(self, x):                       # x: (batch, frames, features)
        out, _ = self.lstm(x)                   # (batch, frames, 2 * hidden)
        pooled = torch.cat([out.mean(dim=1), out.max(dim=1).values], dim=1)
        return self.head(pooled)


TIPS = [0, 4, 8, 12, 16, 20]        # wrist and fingertips
PAIRS = [(i, j) for i in range(6) for j in range(i + 1, 6)]


class Extra(nn.Module):
    """Adds measurements computed from the input features. No change to the app's preprocessing needed."""

    def __init__(self, n_features):
        super().__init__()
        self.position = n_features > 128
        self.register_buffer("pi", torch.tensor([TIPS[i] for i, _ in PAIRS]), persistent=False)
        self.register_buffer("pj", torch.tensor([TIPS[j] for _, j in PAIRS]), persistent=False)
        self.out = n_features + 126 + 2 * len(PAIRS) + ((4 + 2) if self.position else 0)

    @staticmethod
    def speed(v, shown):
        """Change since the previous frame; zero unless it was visible in both."""
        d = torch.zeros_like(v[:, :1])
        both = shown[:, 1:] * shown[:, :-1]
        return torch.cat([d, (v[:, 1:] - v[:, :-1]) * both], 1)

    def forward(self, x):
        B, T = x.shape[:2]
        a, pa, b, pb = x[..., :63], x[..., 63:64], x[..., 64:127], x[..., 127:128]
        out = [x, self.speed(a, pa) * 2, self.speed(b, pb) * 2]
        for h, p in ((a, pa), (b, pb)):
            q = h.reshape(B, T, 21, 3)
            out.append(((q[:, :, self.pi] - q[:, :, self.pj]).pow(2).sum(-1) + 1e-6).sqrt() * p)
        if self.position:
            ra, rb = x[..., 128:130], x[..., 130:132]
            out += [self.speed(ra, pa) * 4, self.speed(rb, pb) * 4, (ra - rb) * pa * pb]
        return torch.cat(out, -1)


class ConvBlock(nn.Module):
    def __init__(self, d, k, dropout):
        super().__init__()
        self.up, self.down = nn.Linear(d, 2 * d), nn.Linear(2 * d, d)
        self.conv = nn.Conv1d(2 * d, 2 * d, k, padding=k // 2, groups=2 * d)
        self.norm, self.gate, self.drop = nn.BatchNorm1d(2 * d), nn.Conv1d(1, 1, 5, padding=2), nn.Dropout(dropout)

    def forward(self, x):
        h = nn.functional.silu(self.up(x)).transpose(1, 2)
        h = self.norm(self.conv(h))
        h = h * torch.sigmoid(self.gate(h.mean(2, keepdim=True).transpose(1, 2))).transpose(1, 2)
        return x + self.drop(self.down(h.transpose(1, 2)))


class AttentionBlock(nn.Module):
    def __init__(self, d, heads, dropout):
        super().__init__()
        self.n1, self.n2 = nn.LayerNorm(d), nn.LayerNorm(d)
        self.attn = nn.MultiheadAttention(d, heads, dropout=dropout, batch_first=True)
        self.ff = nn.Sequential(nn.Linear(d, 2 * d), nn.SiLU(), nn.Dropout(dropout), nn.Linear(2 * d, d))
        self.drop = nn.Dropout(dropout)

    def forward(self, x):
        h = self.n1(x)
        x = x + self.drop(self.attn(h, h, h, need_weights=False)[0])
        return x + self.drop(self.ff(self.n2(x)))


class ConvFormer(nn.Module):
    def __init__(self, n_features, n_classes, dim=192, dropout=0.2, head_dropout=0.5, stages=2):
        super().__init__()
        self.extra = Extra(n_features)
        self.inp = nn.Linear(self.extra.out, dim)
        self.norm = nn.LayerNorm(dim)
        self.pos = nn.Parameter(torch.zeros(1, 32, dim))
        self.body = nn.Sequential(*[m for _ in range(stages) for m in
                                    (ConvBlock(dim, 5, dropout), ConvBlock(dim, 5, dropout), AttentionBlock(dim, 4, dropout))])
        self.top = nn.Linear(dim, 2 * dim)
        self.head = nn.Sequential(nn.Dropout(head_dropout), nn.Linear(4 * dim, n_classes))

    def forward(self, x):
        h = self.top(self.body(self.norm(self.inp(self.extra(x))) + self.pos))
        return self.head(torch.cat([h.mean(1), h.max(1).values], 1))


class Together(nn.Module):
    """Several trained copies of the same network, averaged. Returns log-probabilities, so the softmax that
    every script applies to a model's output gives back exactly that average."""

    def __init__(self, n_features, n_classes, n=3, **kw):
        super().__init__()
        self.models = nn.ModuleList([ConvFormer(n_features, n_classes, **kw) for _ in range(n)])

    def forward(self, x):
        return torch.stack([m(x).softmax(1) for m in self.models]).mean(0).clamp(min=1e-9).log()


KINDS = {"bilstm": SignBiLSTM, "convformer": ConvFormer, "together": Together}


def load_model(path):
    """(model ready to use, checkpoint) from a .pt file. Files without a "model" entry are the BiLSTM."""
    ckpt = torch.load(path, map_location="cpu")
    model = KINDS[ckpt.get("model", "bilstm")](ckpt["features"], len(ckpt["labels"]), **ckpt.get("model_args", {}))
    model.load_state_dict(ckpt["state_dict"])
    return model.eval(), ckpt
