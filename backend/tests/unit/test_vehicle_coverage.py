"""Unit tests for multi-vehicle catalog, VIN decoding, applicability, and source manifests (Issue #10)."""
import pytest

from voltwrench.sources.registry import all_sources
from voltwrench.vehicles.catalog import applicability, load_catalog
from voltwrench.vehicles.vin import decode_vin


def _profile(model: str, gen: str | None = None, trim: str | None = None) -> dict:
    attrs = {"model": {"value": model, "status": "user_supplied"}}
    if gen:
        attrs["generation"] = {"value": gen, "status": "user_supplied"}
    if trim:
        attrs["trim"] = {"value": trim, "status": "user_supplied"}
    return {"attributes": attrs}


@pytest.mark.parametrize("vin,expected_model,expected_year", [
    ("7SAYGDEE5SF000001", "model_y", 2025),
    ("7SAYGDEE5NF000001", "model_y", 2022),
    ("5YJ3E1EA5KF000001", "model_3", 2019),
    ("5YJ3E1EA5RF000001", "model_3", 2024),
    ("5YJSA1E25MF000001", "model_s", 2021),
    ("5YJXCBE25GF000001", "model_x", 2016),
    ("7G2CEHED5RA000001", "cybertruck", 2024),
])
def test_vin_decode_covers_all_supported_models(vin, expected_model, expected_year):
    d = decode_vin(vin)
    assert d.valid_format
    assert d.attributes["model"]["value"] == expected_model
    assert d.attributes["model"]["status"] == "inferred"
    assert d.attributes["model_year"]["value"] == expected_year
    assert "generation" not in d.attributes  # never invented from VIN


@pytest.mark.parametrize("model,gen_a,gen_b", [
    ("model_y", "2025+", "2020-2024"),
    ("model_3", "2024+", "2017-2023"),
    ("model_s", "2021+", "2012-2020"),
    ("model_x", "2021+", "2015-2020"),
])
def test_generation_applicability_isolates_adjacent_generations(model, gen_a, gen_b):
    doc_a = {"models": [model], "generations": [gen_a]}
    assert applicability(doc_a, _profile(model, gen_a))[0] == "applies"
    assert applicability(doc_a, _profile(model, gen_b))[0] == "not_applicable"
    assert applicability(doc_a, _profile(model, None))[0] == "uncertain"


def test_cybertruck_and_semi_in_catalog():
    cat = load_catalog()["models"]
    assert "cybertruck" in cat and cat["cybertruck"]["generations"] == []
    assert "semi" in cat and cat["semi"]["generations"] == []
    doc_ct = {"models": ["cybertruck"], "generations": []}
    assert applicability(doc_ct, _profile("cybertruck"))[0] == "unrestricted"
    assert applicability(doc_ct, _profile("model_y", "2025+"))[0] == "not_applicable"


def test_all_vehicle_service_manual_manifests_are_registered():
    ids = set(all_sources().keys())
    expected = {
        "tesla-roadster-service-manual",
        "tesla-model-3-2017-2023-service-manual",
        "tesla-model-3-2024-service-manual",
        "tesla-model-y-2020-2024-service-manual",
        "tesla-model-y-2025-service-manual",
        "tesla-model-s-2012-2020-service-manual",
        "tesla-model-s-2021-service-manual",
        "tesla-model-x-2015-2020-service-manual",
        "tesla-model-x-2021-service-manual",
        "tesla-cybertruck-service-manual",
    }
    assert expected <= ids
