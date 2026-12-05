"""Camera prototype: YOLOv8 vehicle masks -> ConvLSTM clip classifier.

    pip install ultralytics torch opencv-python
    python prototype/video_crash.py clip.mp4 --weights convlstm.pt
"""
from __future__ import annotations

import argparse

import numpy as np
import torch
from torch import nn

FRAMES, SIZE = 16, 64


class ConvLSTMCell(nn.Module):
    def __init__(self, cin: int, hidden: int):
        super().__init__()
        self.hidden = hidden
        self.gates = nn.Conv2d(cin + hidden, 4 * hidden, 3, padding=1)

    def forward(self, x, state):
        h, c = state
        i, f, o, g = self.gates(torch.cat([x, h], 1)).chunk(4, 1)
        c = torch.sigmoid(f) * c + torch.sigmoid(i) * torch.tanh(g)
        h = torch.sigmoid(o) * torch.tanh(c)
        return h, c


class ClipClassifier(nn.Module):
    def __init__(self, hidden: int = 16):
        super().__init__()
        self.cell = ConvLSTMCell(1, hidden)
        self.head = nn.Sequential(nn.AdaptiveAvgPool2d(1), nn.Flatten(), nn.Linear(hidden, 1))

    def forward(self, clip):  # clip: (B, T, 1, H, W) vehicle masks
        b, _, _, hgt, wid = clip.shape
        h = c = clip.new_zeros(b, self.cell.hidden, hgt, wid)
        for t in range(clip.shape[1]):
            h, c = self.cell(clip[:, t], (h, c))
        return torch.sigmoid(self.head(h))[:, 0]


def vehicle_masks(video: str) -> torch.Tensor:
    import cv2
    from ultralytics import YOLO

    detector = YOLO("yolov8n.pt")
    cap, frames = cv2.VideoCapture(video), []
    while len(frames) < FRAMES:
        ok, frame = cap.read()
        if not ok:
            break
        mask = np.zeros((SIZE, SIZE), np.float32)
        h, w = frame.shape[:2]
        for box in detector(frame, classes=[2, 3, 5, 7], verbose=False)[0].boxes.xyxy.cpu().numpy():
            x1, y1, x2, y2 = (box / [w, h, w, h] * SIZE).astype(int)
            mask[y1:y2, x1:x2] = 1.0
        frames.append(mask)
    return torch.tensor(np.stack(frames))[None, :, None]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("video")
    parser.add_argument("--weights")
    args = parser.parse_args()
    model = ClipClassifier()
    if args.weights:
        model.load_state_dict(torch.load(args.weights, map_location="cpu"))
    with torch.no_grad():
        print(f"crash probability: {model(vehicle_masks(args.video)).item():.2f}")


if __name__ == "__main__":
    main()
