from app.providers.base import GenerationProvider, GenerationResult

class DemoProvider(GenerationProvider):
    name = "demo"

    def generate(self, prompt: str) -> GenerationResult:
        return GenerationResult(
            status="queued",
            message="Demo provider does not run inference or create mesh files. Configure a real provider to generate assets.",
            asset_path=None,
        )
