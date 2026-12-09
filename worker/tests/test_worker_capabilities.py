from types import ModuleType, SimpleNamespace

from polygen_worker import runner


def _mock_modules(monkeypatch, cuda_available):
    torch = ModuleType("torch")
    torch.cuda = SimpleNamespace(is_available=lambda: cuda_available)
    monkeypatch.setitem(__import__("sys").modules, "torch", torch)
    monkeypatch.setattr(runner, "find_spec", lambda name: object())


def test_base_worker_only_advertises_sklearn_capabilities(monkeypatch):
    monkeypatch.setattr(runner, "find_spec", lambda name: None)
    assert runner.get_supported_capabilities() == [
        {"framework": "scikit-learn", "task_type": "classification"},
        {"framework": "scikit-learn", "task_type": "regression"},
    ]


def test_transformers_worker_without_cuda_does_not_advertise_qlora(monkeypatch):
    _mock_modules(monkeypatch, cuda_available=False)
    capabilities = runner.get_supported_capabilities()
    assert {"framework": "transformers", "task_type": "text-classification"} in capabilities
    assert {"framework": "transformers", "task_type": "text-generation"} not in capabilities


def test_qlora_requires_dependencies_and_cuda(monkeypatch):
    _mock_modules(monkeypatch, cuda_available=True)
    capabilities = runner.get_supported_capabilities()
    assert {"framework": "transformers", "task_type": "text-generation"} in capabilities


def test_qlora_is_not_advertised_when_peft_dependency_is_missing(monkeypatch):
    _mock_modules(monkeypatch, cuda_available=True)
    monkeypatch.setattr(
        runner,
        "find_spec",
        lambda name: None if name == "peft" else object(),
    )
    capabilities = runner.get_supported_capabilities()
    assert {"framework": "transformers", "task_type": "text-generation"} not in capabilities
