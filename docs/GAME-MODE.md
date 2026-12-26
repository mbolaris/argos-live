# Game mode

The **Game mode** switch on Home keeps the graphics card free while the owner plays.

While it is on:

- No evaluation, exam or campaign starts. `workload.reserve` refuses with `Paused`, a kind of `Busy`, so the
  assistant, the command line and scheduled work all see an ordinary busy moment they can retry.
- Buttons that would put a model to work are turned away with a reason (`NEEDS_THE_CARD` in `web/server.py`).
- Any loaded model is unloaded, and so is any model loaded later. Chat still works: Ollama finishes the answer
  first, then the model leaves. It takes graphics memory from the game while it answers.

Work that was already running is left alone. A test finishes before its model is unloaded, and Home says that the
card is still busy. A Shakedown lap or queue stops between steps and carries on when Game mode ends. Auto Climb and
improvement campaigns count as one piece of work, so pause or stop them first to play sooner.

A restart of the computer turns Game mode off. A restart of the dashboard does not. The phone shows that Game mode
is on but cannot switch it.

The state is `~/.local/state/argos-live/game-mode.json`. Checked by `tests/test_game_mode.py` and in a browser with a
stand-in model server.
