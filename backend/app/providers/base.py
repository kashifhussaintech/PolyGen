from abc import ABC, abstractmethod
from dataclasses import dataclass

@dataclass
class GenerationResult:
    status: str
    message: str
    asset_path: str | None = None

class GenerationProvider(ABC):
    name = "base"

    @abstractmethod
    def generate(self, prompt: str) -> GenerationResult:
        raise NotImplementedError
