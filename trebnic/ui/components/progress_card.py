import flet as ft
from config import COLORS, FONT_SIZE_3XL, FONT_SIZE_XL, FONT_SIZE_LG, FONT_SIZE_BASE
from i18n import format_number, t
from services.scoring import progress


def progress_card(tasks, closed):
    p = progress(tasks, closed)
    return ft.Container(
        bgcolor=COLORS["card"], padding=20, border_radius=16,
        content=ft.Column([
            ft.Row([
                ft.Icon(ft.Icons.INSIGHTS, color=COLORS["accent"]),
                ft.Text(t("score_level").format(level=p.level), size=FONT_SIZE_3XL, weight="bold"),
                ft.Container(expand=True),
                ft.Text(f"{format_number(p.xp)} XP", size=FONT_SIZE_BASE, color=COLORS["accent"]),
            ]),
            ft.ProgressBar(value=p.fraction, color=COLORS["accent"], height=8, border_radius=4),
            ft.Text(t("score_next_level").format(points=format_number(50 - p.xp % 50), level=p.level + 1),
                    size=12, color=COLORS["done_text"]),
            ft.Divider(height=16),
            ft.Text(t("score_balance"), size=FONT_SIZE_XL, weight="bold"),
            ft.Text(f"{format_number(p.score)} p", size=FONT_SIZE_LG,
                    color=COLORS["danger"] if p.score < 0 else COLORS["accent"]),
            ft.Text(t("score_breakdown").format(done=format_number(p.completion),
                effort=format_number(p.effort), failed=format_number(p.penalties)), size=13),
            ft.Text(t("score_rules"), size=12, color=COLORS["done_text"]),
        ], spacing=10, tight=True),
    )
