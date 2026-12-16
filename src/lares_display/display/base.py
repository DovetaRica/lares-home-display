from abc import ABC, abstractmethod


class DisplaySink(ABC):
    @abstractmethod
    def show(self, image, *, full=False):
        """Publish a validated image; return display metadata."""
