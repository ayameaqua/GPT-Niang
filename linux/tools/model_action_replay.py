#!/usr/bin/env python3
"""Replay one action/expression timeline through the desktop pet's Qt renderer."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtGui import QGuiApplication, QImage

from gpt_niang_linux.model.assets import model_directory
from gpt_niang_linux.model.motion import Animator, EXPRESSIONS, MOTIONS, VIEWS
from gpt_niang_linux.model.render import DragonRenderer


def timeline(view, action, expression, fps, start):
    animator = Animator()
    step = 1 / fps
    animator.set_expression(expression)
    for _ in range(round(.2 * fps)):
        animator.advance(step)
    animator.set_view(view)

    if start == "sitting":
        animator.play("sit")
        for _ in range(round(1.6 * fps)):
            animator.advance(step)
        while animator.action or animator.pending:
            animator.advance(step)
    elif start == "carried":
        animator.play("carried")
        for _ in range(round(1.0 * fps)):
            animator.advance(step)

    if not animator.play(action):
        raise ValueError(f"Cannot start {action} from {view}")
    yield animator.pose()
    idle_since = None
    released = False
    for frame in range(1, math.ceil((MOTIONS[action][1] + 8) * fps)):
        seconds = frame / fps
        if (action == "carried" and not released and animator.action == "carried"
                and animator.elapsed >= MOTIONS[action][1] + .8):
            animator.cancel()
            released = True
            idle_since = None
        pose = animator.advance(step)
        if animator.action or animator.pending or animator.fall:
            idle_since = None
        else:
            if idle_since is None:
                idle_since = seconds
            if animator.seat > .001 and not released and seconds - idle_since >= .8:
                animator.cancel()
                released = True
                idle_since = None
                pose = animator.pose()
            elif seconds - idle_since >= 1.0:
                yield pose
                return
        yield pose
    raise RuntimeError("The action did not reach its final idle state")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--view", choices=VIEWS, required=True)
    parser.add_argument("--action", choices=MOTIONS, required=True)
    parser.add_argument("--expression", choices=EXPRESSIONS, default="neutral")
    parser.add_argument("--start", choices=["standing", "sitting", "carried"], default="standing")
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--size", type=int, default=192)
    parser.add_argument("--frames", type=int, nargs="+", help="Zero-based frame numbers. Defaults to the whole action.")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.fps < 1 or not 1 <= args.size <= 2048 or any(n < 0 for n in args.frames or []):
        parser.error("Use a positive frame rate, size 1–2048 and nonnegative frame numbers.")

    app = QGuiApplication([])
    renderer = DragonRenderer(model_directory())
    if len(renderer.rigs) != 7 or renderer.view_errors or renderer.turn_surfaces is None:
        parser.error("Install the Coopanion v1.1.0 pack and the complete dragon extension.")
    args.out.mkdir(parents=True, exist_ok=True)
    selected = set(args.frames or [])
    seen = set()
    for index, pose in enumerate(timeline(args.view, args.action, args.expression, args.fps, args.start)):
        if selected and index not in selected:
            continue
        frame = renderer.render(pose, args.size).convertToFormat(QImage.Format.Format_RGBA8888)
        path = args.out / f"{index:04d}.png"
        if not frame.save(str(path)):
            raise OSError(path)
        print(json.dumps({"frame": index, "poseView": pose.view, "motion": pose.motion,
                          "rgbaSha256": hashlib.sha256(frame.constBits()).hexdigest(), "file": str(path)}))
        seen.add(index)
        if seen == selected:
            break
    if selected - seen:
        parser.error(f"Frames beyond this timeline: {sorted(selected - seen)}")


if __name__ == "__main__":
    main()
