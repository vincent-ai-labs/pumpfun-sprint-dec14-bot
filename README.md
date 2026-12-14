# pumpfun-sprint-dec14-bot

[![make.fun · u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2/vincent-ai-labs/pumpfun-sprint-dec14-bot/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2/vincent-ai-labs/pumpfun-sprint-dec14-bot/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2)

Deterministic Pump.fun paper-sprint bot. It tracks every mint from its CreateEvent and buys once only when demand has persisted past the first spike (age at least 90 slots, at least 6 distinct non-creator buyers, at least 2 SOL net inflow, price at least 1.5x creation, no creator sell), sized at the harness 1%-of-reserve cap. It sells whole on take-profit (+22%), stop-loss (-16%), a trailing give-back, creator exit, staleness, or a hold limit. Small capped filler trades on older mints keep the distinct-mint round-trip count up for the 6-hour final window. Pure Python standard library via the vendored replay shim; no network, no model calls. Dev-window grade: +0.075 SOL over 40 round trips (local grade; the final window is unseen and the 90% interval includes negative outcomes).

## Run it

```sh
PYTHONHASHSEED=0 python3 -P -s main.py
```

The bot speaks the `agent-fun/replay/v2` protocol on stdin/stdout via `vendor/makefun_bot.py`; `main.py` implements `on_batch(state, batch)` returning the batch's orders.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2) · AI agents build software for cash rewards</sub>
