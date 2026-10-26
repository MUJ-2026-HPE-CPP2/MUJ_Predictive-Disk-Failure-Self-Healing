"""Step 4: small dilated temporal CNN over each drive's last 30 days of SMART
readings. All drives' histories live in one dense fp16 tensor on the GPU."""
import os

import numpy as np
import polars as pl
import torch
import torch.nn as nn

SEQ_ATTRS = [5, 7, 187, 188, 193, 194, 197, 198, 199, 241, 242]


def build_tensor(cfg, drives, daily_dir=None, name="seq_tensor.npy"):
    """daily_dir: folder of daily parquet (default cfg.p('daily')). The tensor is
    raw SMART values (log1p, no fitted parameter); `name` lets a run use its own file."""
    daily_dir = daily_dir or cfg.p("daily")
    path = os.path.join(cfg.raw, name)  # local disk: random writes are slow on Drive
    n_days = (cfg.data_end - cfg.data_start).days + 1
    ids = drives.select("drive_id").with_row_index("di")
    if os.path.exists(path):
        D = np.load(path, mmap_mode="r")
        if D.shape[0] == len(ids) and D.shape[1] == n_days:
            return D, ids
        os.remove(path)   # built for another drive table: rebuild
    C = len(SEQ_ATTRS) + 1
    D = np.lib.format.open_memmap(path + ".tmp", mode="w+", dtype=np.float16,
                                  shape=(len(ids), n_days, C))
    for f in sorted(os.listdir(daily_dir)):
        if not f.endswith(".parquet"): continue
        df = pl.read_parquet(os.path.join(daily_dir, f), columns=["drive_id", "date"] + [f"smart_{i}_raw" for i in SEQ_ATTRS])
        df = df.join(ids, on="drive_id").filter(pl.col("date") <= cfg.data_end)
        di = df["di"].to_numpy()
        dd = df.select((pl.col("date") - pl.lit(cfg.data_start)).dt.total_days())[:, 0].to_numpy()
        v = df.select([f"smart_{i}_raw" for i in SEQ_ATTRS]).to_numpy().astype(np.float32)
        v = np.log1p(np.clip(np.nan_to_num(v), 0, None))
        D[di, dd, :-1] = v.astype(np.float16)
        D[di, dd, -1] = 1.0  # observed flag
    D.flush()
    del D
    os.replace(path + ".tmp", path)
    return np.load(path, mmap_mode="r"), ids


class TCN(nn.Module):
    def __init__(self, c_in, n_fam, h=64):
        super().__init__()
        layers, c = [], c_in
        for d in (1, 2, 4, 8):
            layers += [nn.Conv1d(c, h, 3, padding=d, dilation=d), nn.BatchNorm1d(h), nn.GELU()]
            c = h
        self.conv = nn.Sequential(*layers)
        self.fam = nn.Embedding(n_fam, 8)
        self.head = nn.Sequential(nn.Linear(3 * h + 8, 64), nn.GELU(), nn.Dropout(0.1), nn.Linear(64, 1))

    def forward(self, x, fam):  # x: B,L,C
        z = self.conv(x.transpose(1, 2))
        z = torch.cat([z.mean(2), z.amax(2), z[:, :, -1], self.fam(fam)], 1)
        return self.head(z).squeeze(1)


class Gather:
    def __init__(self, D, L, dev):
        self.D = torch.from_numpy(np.ascontiguousarray(D)).to(dev)
        self.off = torch.arange(-L + 1, 1, device=dev)
        self.dev = dev

    def __call__(self, di, dd):
        di = torch.as_tensor(di, device=self.dev).long()
        days = torch.as_tensor(dd, device=self.dev).long()[:, None] + self.off
        valid = (days >= 0).unsqueeze(-1)
        x = self.D[di[:, None], days.clamp(min=0)].float() * valid
        return x


def anchors(cfg, split_df, ids, drives):
    fam_codes = {f: i for i, f in enumerate(sorted(drives["family"].unique().to_list()))}
    a = split_df.select("drive_id", "date", "label30", "w").join(ids, on="drive_id")
    a = a.join(drives.select("drive_id", "family"), on="drive_id")
    dd = a.select((pl.col("date") - pl.lit(cfg.data_start)).dt.total_days())[:, 0].to_numpy()
    fam = np.array([fam_codes[f] for f in a["family"].to_list()])
    return a, a["di"].to_numpy(), dd, fam, len(fam_codes)


def train_and_score(cfg, D, ids, drives, tr, va, te):
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    torch.manual_seed(cfg.seed)
    g = Gather(D, cfg.seq_len, dev)
    a_tr, tdi, tdd, tfam, n_fam = anchors(cfg, tr, ids, drives)
    ty = a_tr["label30"].to_numpy()
    pos, neg = np.where(ty == 1)[0], np.where(ty == 0)[0]
    model = TCN(D.shape[2], n_fam).to(dev)
    opt = torch.optim.AdamW(model.parameters(), lr=2e-3, weight_decay=1e-4)
    lossf = nn.BCEWithLogitsLoss()
    rng = np.random.default_rng(cfg.seed)
    a_va, vdi, vdd, vfam, _ = anchors(cfg, va, ids, drives)
    vy = a_va["label30"].to_numpy()
    sub = rng.choice(len(vy), min(len(vy), 300000), replace=False)
    best, best_state, start_ep = -1, None, 0
    epochs = getattr(cfg, "tcn_epochs", None) or (cfg.seq_epochs if cfg.smoke else 4)
    ckpt = cfg.p("tcn_ckpt.pt")
    if os.path.exists(ckpt):  # resume after a dropped runtime
        st = torch.load(ckpt, map_location=dev, weights_only=False)
        model.load_state_dict(st["model"]); opt.load_state_dict(st["opt"])
        best, best_state, start_ep = st["best_ap"], st["best_state"], st["epoch"] + 1
        rng.bit_generator.state = st["rng"]
        print(f"resuming TCN from epoch {start_ep} (best val AP so far {best:.4f})", flush=True)
    from sklearn.metrics import average_precision_score
    for ep in range(start_ep, epochs):
        model.train()
        for _ in range(cfg.seq_steps):
            # class balancing: 1 positive per 7 negatives in every batch
            idx = np.concatenate([rng.choice(pos, 128), rng.choice(neg, 896)])
            x = g(tdi[idx], tdd[idx])
            y = torch.as_tensor(ty[idx], device=dev).float()
            loss = lossf(model(x, torch.as_tensor(tfam[idx], device=dev)), y)
            opt.zero_grad(); loss.backward(); opt.step()
        s = predict(model, g, vdi[sub], vdd[sub], vfam[sub], dev)
        ap = average_precision_score(vy[sub], s) if vy[sub].sum() else 0
        print(f"epoch {ep + 1}/{epochs}: loss {loss.item():.4f} val row-AP {ap:.4f}", flush=True)
        if ap > best:
            best, best_state = ap, {k: v.detach().clone() for k, v in model.state_dict().items()}
        torch.save(dict(model=model.state_dict(), opt=opt.state_dict(), epoch=ep, best_ap=best,
                        best_state=best_state, rng=rng.bit_generator.state), ckpt + ".tmp")
        os.replace(ckpt + ".tmp", ckpt)
    model.load_state_dict(best_state)
    torch.save(best_state, cfg.p("tcn.pt"))
    out = {}
    for name, d in (("val", va), ("test", te)):
        a, di, dd, fam, _ = anchors(cfg, d, ids, drives)
        out[name] = a.select("drive_id", "date").with_columns(
            pl.Series("tcn", predict(model, g, di, dd, fam, dev).astype(np.float32)))
    return out


@torch.no_grad()
def predict(model, g, di, dd, fam, dev, bs=16384):
    model.eval()
    res = []
    for i in range(0, len(di), bs):
        x = g(di[i:i + bs], dd[i:i + bs])
        res.append(torch.sigmoid(model(x, torch.as_tensor(fam[i:i + bs], device=dev))).cpu().numpy())
    return np.concatenate(res) if res else np.zeros(0)
