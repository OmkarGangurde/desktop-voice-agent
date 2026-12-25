"""Unit tests for backend.system.hardware."""

from __future__ import annotations

from unittest.mock import patch

from backend.system import hardware
from backend.system.hardware import GPUInfo, OllamaInfo


def test_classify_tier_local_heavy() -> None:
    gpu = GPUInfo(detected=True, name="RTX 4060", vram_total_mb=8192, vram_free_mb=7800)
    tier, local_model, stt_model = hardware.classify_tier(32.0, gpu)
    assert tier == "local_heavy"
    assert local_model == "phi4-mini"
    assert stt_model == "small.en"


def test_classify_tier_rtx_3050_ti_hybrid() -> None:
    gpu = GPUInfo(detected=True, name="RTX 3050 Ti", vram_total_mb=4096, vram_free_mb=3962)
    tier, local_model, stt_model = hardware.classify_tier(15.69, gpu)
    assert tier == "hybrid"
    assert local_model == "qwen2.5:3b"
    assert stt_model == "base.en"


def test_classify_tier_ultrabook_igpu() -> None:
    tier, local_model, stt_model = hardware.classify_tier(16.0, GPUInfo(detected=False))
    assert tier == "hybrid"
    assert local_model == "qwen2.5:3b"
    assert stt_model == "base.en"


def test_classify_tier_budget_office() -> None:
    tier, local_model, stt_model = hardware.classify_tier(8.0, GPUInfo(detected=False))
    assert tier == "cloud_first"
    assert local_model == "llama3.2:1b"
    assert stt_model == "tiny.en"


def test_optimal_stt_threads_avoids_hybrid_ecore_thrash() -> None:
    assert hardware.compute_optimal_stt_threads(2) == 2
    assert hardware.compute_optimal_stt_threads(4) == 3
    assert hardware.compute_optimal_stt_threads(6) == 4
    assert hardware.compute_optimal_stt_threads(8) == 4
    assert hardware.compute_optimal_stt_threads(14) == 6  # i7-12700H


def test_detect_hardware_ttl_cache() -> None:
    hardware.invalidate_hardware_cache()
    fake_ollama = OllamaInfo(reachable=False, error="offline")
    with patch.object(hardware, "probe_ollama", return_value=fake_ollama) as mock_probe:
        p1 = hardware.detect_hardware(ollama_url="http://127.0.0.1:11434")
        p2 = hardware.detect_hardware(ollama_url="http://127.0.0.1:11434")
        assert p1 is p2
        assert mock_probe.call_count == 1
        assert p1.effective_tier == "cloud_first"

        hardware.detect_hardware(ollama_url="http://127.0.0.1:11434", force_refresh=True)
        assert mock_probe.call_count == 2
