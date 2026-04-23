"""Telegram-подобные UI-токены для mobile-чата."""
from __future__ import annotations

from kivy.metrics import dp

BG_APP = (0.07, 0.09, 0.12, 1)
BG_SURFACE = (0.10, 0.12, 0.16, 1)
BG_INCOMING = (0.16, 0.19, 0.24, 1)
BG_OUTGOING = (0.21, 0.47, 0.89, 1)
BG_REPLY = (0.14, 0.17, 0.22, 1)
TEXT_PRIMARY = (0.96, 0.97, 0.99, 1)
TEXT_SECONDARY = (0.72, 0.76, 0.83, 1)
TEXT_MUTED = (0.58, 0.63, 0.72, 1)
ACCENT = (0.23, 0.52, 0.96, 1)

BUBBLE_RADIUS = [dp(16), dp(16), dp(16), dp(16)]
BUBBLE_RADIUS_GROUPED_LEFT = [dp(16), dp(16), dp(16), dp(8)]
BUBBLE_RADIUS_GROUPED_RIGHT = [dp(16), dp(16), dp(8), dp(16)]

PADDING_CHAT = dp(10)
SPACING_MESSAGES = dp(4)
BUBBLE_MAX_WIDTH = 0.82
