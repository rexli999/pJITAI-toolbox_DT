"""Checks for the initial delivery probability on the Intervention Cost page.

p_A(x, c) = P(Delta(x) > c) with Delta(x) ~ t_nu(m(x), s(x)); see
apps/home/delivery_probability.py for the formula and how settings are read.
"""
import math

import pytest
from scipy.stats import t

from apps.home.delivery_probability import (build_cost_table, intervention_probability,
                                            location_scale, read_prior)


def project(covs=None, model=None, intervention=None):
    base_model = {"treatment_prior_mean": "0.2", "treatment_prior_standard_deviation": "0.5",
                  "error_scale": "1.5", "error_degree_of_freedom": "5"}
    base_int = {"intervention_probability_lower_bound": "0.1",
                "intervention_probability_upper_bound": "0.9",
                "decision_point_frequency": "4", "decision_point_frequency_time": "Day"}
    base_model.update(model or {})
    base_int.update(intervention or {})
    return {"covariates": covs or {}, "model_settings": base_model, "intervention_settings": base_int}


TWO_COVS = {
    # Listed out of creation order on purpose: columns follow created_on
    "b": {"covariate_name": "Stress", "tailoring_variable": "yes", "covariate_type": "Continuous",
          "created_on": "2026-01-02", "interaction_coefficient_prior_mean": "-0.3",
          "interaction_coefficient_prior_standard_deviation": "0.4"},
    "a": {"covariate_name": "Location", "tailoring_variable": "yes", "covariate_type": "Binary",
          "created_on": "2026-01-01", "interaction_coefficient_prior_mean": "0.1",
          "interaction_coefficient_prior_standard_deviation": "0.2"},
    "c": {"covariate_name": "Prev steps", "tailoring_variable": "no", "created_on": "2026-01-03"},
}


def test_no_tailoring_variables_centred_prior_gives_one_half():
    assert intervention_probability([], [0.0], [1.0], 2.0, 5, 0.0) == pytest.approx(0.5)


def test_location_scale_by_hand():
    loc, scale = location_scale([1, -1], [0.2, 0.1, -0.3], [0.25, 0.04, 0.16], 1.5)
    assert loc == pytest.approx(0.2 + 0.1 + 0.3)
    assert scale == pytest.approx(math.sqrt(1.5 * (0.25 + 0.04 + 0.16)))


def test_matches_scipy_directly():
    x, mu, var, s0, nu, c = [1, -1], [0.2, 0.1, -0.3], [0.25, 0.04, 0.16], 1.5, 5, 0.35
    expected = t.sf((c - 0.6) / math.sqrt(1.5 * 0.45), df=nu)
    assert intervention_probability(x, mu, var, s0, nu, c) == pytest.approx(expected)


def test_clipping_and_no_bounds():
    big = dict(x=[], mu=[5.0], var=[0.01], sigma0_sq=1.0, nu=5, c=0.0)
    assert intervention_probability(**big) > 0.99
    assert intervention_probability(**big, lower=0.1, upper=0.9) == 0.9
    small = dict(big, mu=[-5.0])
    assert intervention_probability(**small, lower=0.1, upper=0.9) == 0.1


def test_read_prior_orders_betas_like_the_table_and_converts_sds():
    prior = read_prior(project(TWO_COVS))
    assert prior["missing"] == []
    assert prior["mu"] == [0.2, 0.1, -0.3]            # beta_0, Location, Stress
    assert prior["sd"] == [0.5, 0.2, 0.4]
    # Eq. A.7: sigma_k^2 = SD^2 / sigma0^2 * (nu - 2) / nu, with sigma0^2 = 1.5 and nu = 5
    assert prior["var"] == pytest.approx([sd * sd / 1.5 * 3 / 5 for sd in (0.5, 0.2, 0.4)])
    assert prior["sigma0_sq"] == 1.5                   # the Scale is sigma0^2 itself
    assert (prior["nu"], prior["lower"], prior["upper"]) == (5, 0.1, 0.9)


@pytest.mark.parametrize("model, expected_label", [
    ({"error_scale": ""}, "Error: scale (σ₀²)"),
    ({"error_degree_of_freedom": "0"}, "Error: degrees of freedom (ν), at least 5"),
    ({"error_degree_of_freedom": "4.9"}, "Error: degrees of freedom (ν), at least 5"),
    ({"treatment_prior_standard_deviation": "-1"}, "Main Treatment Effect: standard deviation"),
    ({"treatment_prior_mean": "abc"}, "Main Treatment Effect: prior mean"),
])
def test_read_prior_reports_missing_or_invalid(model, expected_label):
    labels = [label for label, _ in read_prior(project(model=model), "u1")["missing"]]
    assert labels == [expected_label]


def test_missing_interaction_prior_names_the_covariate():
    covs = {"a": dict(TWO_COVS["a"], interaction_coefficient_prior_mean="")}
    missing = read_prior(project(covs), "u1")["missing"]
    assert missing == [("Covariates Interaction Effect: prior mean for Location",
                        "/covariates/settings/covariate_interaction_effect/u1")]


def test_build_cost_table_rows_match_the_reference():
    pd = project(TWO_COVS)
    table = build_cost_table(pd, "u1", cost="0.3")
    assert table["vars"] == ["Location", "Stress"]
    assert len(table["rows"]) == 6                     # 2 (binary) x 3 (continuous)
    prior = read_prior(pd)
    for row in table["rows"]:
        expected = intervention_probability(row["values"], prior["mu"], prior["var"],
                                            prior["sigma0_sq"], prior["nu"], 0.3, 0.1, 0.9)
        assert row["prob"] == pytest.approx(expected)
    assert table["decision_points_n"] == 4


def test_build_cost_table_without_settings_has_no_probabilities():
    table = build_cost_table(project(model={"error_scale": ""}), "u1", cost="0.3")
    assert table["missing"]
    assert all(r["prob"] is None and r["loc"] is None for r in table["rows"])


def test_blank_cost_counts_as_zero():
    pd = project()
    assert build_cost_table(pd, cost="")["rows"][0]["prob"] == \
        build_cost_table(pd, cost="0")["rows"][0]["prob"]


@pytest.mark.parametrize("scale, nu", [("1", "5"), ("1.5", "5"), ("4", "10")])
def test_entered_sd_is_the_coefficients_marginal_sd(scale, nu):
    """With no tailoring variables Delta = beta_0, whose prior SD must be the entered 0.5."""
    prior = read_prior(project(model={"error_scale": scale, "error_degree_of_freedom": nu}))
    _, s = location_scale([], prior["mu"], prior["var"], prior["sigma0_sq"])
    assert t.std(prior["nu"], scale=s) == pytest.approx(0.5)


def test_error_scale_does_not_change_the_probability():
    probs = {build_cost_table(project(TWO_COVS, model={"error_scale": sc}), cost="0.1")["rows"][4]["prob"]
             for sc in ("0.5", "1", "4")}
    assert len({round(p, 12) for p in probs}) == 1
