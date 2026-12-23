from dataclasses import dataclass


@dataclass
class IconPickerState:
    """State for the icon picker in project dialog."""
    current_icon: str
    original_icon: str

    @classmethod
    def create(cls, icon: str) -> "IconPickerState":
        """Create a new icon picker state."""
        return cls(current_icon=icon, original_icon=icon)

    def select(self, icon: str) -> None:
        """Select a new icon."""
        self.current_icon = icon

    def confirm(self) -> str:
        """Confirm selection and return the icon."""
        return self.current_icon

    def cancel(self) -> str:
        """Cancel and return original icon."""
        return self.original_icon


@dataclass
class ColorPickerState:
    """State for the color picker in project dialog."""
    current_color: str
    original_color: str

    @classmethod
    def create(cls, color: str) -> "ColorPickerState":
        """Create a new color picker state."""
        return cls(current_color=color, original_color=color)

    def select(self, color: str) -> None:
        """Select a new color."""
        self.current_color = color

    def confirm(self) -> str:
        """Confirm selection and return the color."""
        return self.current_color
