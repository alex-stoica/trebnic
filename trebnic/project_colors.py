from config import PROJECT_COLORS


def color_key(color: str) -> str:
    value = (color or "").strip().lower()
    if value.startswith("#") and len(value) == 4:
        return "#" + "".join(ch * 2 for ch in value[1:])
    if value.startswith("#ff") and len(value) == 9:
        return "#" + value[3:]
    return value


def available_color(used, preferred=None) -> str:
    reserved = {color_key(value) for value in used}
    for candidate in [preferred, *(color["value"] for color in PROJECT_COLORS)]:
        if candidate and color_key(candidate) not in reserved:
            return candidate
    for index in range(min(len(reserved) + 1, 1 << 24)):
        candidate = f"#{(0xc781ab + index * 0x9e3779) % (1 << 24):06x}"
        if candidate not in reserved:
            return candidate
    raise ValueError("No unused RGB colors remain")


def reconcile_colors(projects):
    """Keep the first owner of each color, reserving other projects' choices."""
    reserved = {color_key(p["color"]) for p in projects if p.get("color")}
    seen = set()
    for project in projects:
        key = color_key(project.get("color"))
        if not key or key in seen:
            project["color"] = available_color(reserved)
            key = color_key(project["color"])
            reserved.add(key)
        seen.add(key)
