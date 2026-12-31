"""Checks for the prior-influence curves on the Configuration Summary.

w(n) = p / (p + n), with p = m0 / SD^2 for a coefficient (m0 = nu sigma0^2 / (nu - 2)) and
p = nu - 2 for the error variance; see apps/home/prior_influence.py.
"""
import copy
import math

import pytest

from apps.home.prior_influence import (build_prior_influence, coefficient_prior_units,
                                       error_prior_mean, prior_weight)

COVS = {
    # Listed out of creation order on purpose: series follow created_on
    "b": {"covariate_name": "Stress", "tailoring_variable": "yes", "created_on": "2026-01-02",
          "main_effect_prior_mean": "0.1", "main_effect_prior_standard_deviation": "0.25",
          "interaction_coefficient_prior_mean": "-0.3",
          "interaction_coefficient_prior_standard_deviation": "0.4"},
    "a": {"covariate_name": "Location", "tailoring_variable": "yes", "created_on": "2026-01-01",
          "main_effect_prior_mean": "0.05", "main_effect_prior_standard_deviation": "0.5",
          "interaction_coefficient_prior_mean": "0.1",
          "interaction_coefficient_prior_standard_deviation": "0.2"},
    "c": {"covariate_name": "Prev steps", "tailoring_variable": "no", "created_on": "2026-01-03",
          "main_effect_prior_mean": "0", "main_effect_prior_standard_deviation": "1"},
}


def project(covs=None, model=None, intervention=None):
    base_model = {"intercept_prior_mean": "0", "intercept_prior_standard_deviation": "1",
                  "treatment_prior_mean": "0.2", "treatment_prior_standard_deviation": "0.5",
                  "error_scale": "1", "error_degree_of_freedom": "5", "intervention_cost": "0.2"}
    base_int = {"intervention_probability_lower_bound": "0.1",
                "intervention_probability_upper_bound": "0.9",
                "decision_point_frequency": "4", "decision_point_frequency_time": "Day"}
    base_model.update(model or {})
    base_int.update(intervention or {})
    return {"covariates": copy.deepcopy(COVS if covs is None else covs),
            "model_settings": base_model, "intervention_settings": base_int}


def all_series(pi):
    return pi["alpha"] + pi["beta"] + [pi["error"]]


def ps(pi):
    return {s["id"]: s["p"] for s in all_series(pi)}


# --- the weight function -------------------------------------------------------------

@pytest.mark.parametrize("p", [1e-12, 0.01, 3, 6.5, 1e4, 1e12])
def test_weight_properties(p):
    assert prior_weight(0, p) == 1.0
    assert prior_weight(p, p) == pytest.approx(0.5)
    ns = [0, 0.5, 1, 2, 10, 100, 1e6, 1e300]
    ws = [prior_weight(n, p) for n in ns]
    assert all(0 < w <= 1 for w in ws)
    assert all(a >= b for a, b in zip(ws, ws[1:]))
    for n, w in zip(ns, ws):
        assert w + (1 - w) == pytest.approx(1)
        assert w == pytest.approx(1 / (1 + n / p), rel=1e-12)


def test_weight_stays_finite_at_the_extremes():
    # n/p would overflow to inf here; the result may underflow to 0 but is never NaN or an error
    w = prior_weight(1e308, 1e-300)
    assert math.isfinite(w) and 0 <= w < 1e-300
    assert prior_weight(1e-300, 1e308) == 1.0
    assert prior_weight(1e308, 1e308) == pytest.approx(0.5)


@pytest.mark.parametrize("n, p", [(-1, 3), (math.nan, 3), (math.inf, 3), (1, 0), (1, -2),
                                  (1, math.nan), (1, math.inf)])
def test_weight_rejects_invalid_input(n, p):
    with pytest.raises(ValueError):
        prior_weight(n, p)


@pytest.mark.parametrize("nu", [2, 1.5, 0, -3])
def test_error_prior_mean_needs_nu_above_two(nu):
    with pytest.raises(ValueError):
        error_prior_mean(1.0, nu)


def test_fractional_nu_above_two_is_fine_for_the_pure_functions():
    # The Error page enforces nu >= 5, but the math itself only needs nu > 2
    assert error_prior_mean(1.0, 2.5) == pytest.approx(5.0)
    assert coefficient_prior_units(1.0, 1.0, 2.5) == pytest.approx(5.0)


# --- fixtures ------------------------------------------------------------------------

def test_fixture_sd_half_sigma0_one_nu_five():
    # v = 0.25 * 3/5 = 0.15, n50 = 1/v = 20/3, w(10) = 1/(1 + 1.5) = 0.4
    p = coefficient_prior_units(0.5, 1.0, 5)
    assert p == pytest.approx(20 / 3)
    assert 1 / p == pytest.approx(0.15)
    assert prior_weight(10, p) == pytest.approx(0.4)


def test_fixture_sd_one_sigma0_four_nu_ten():
    # m0 = 10 * 4 / 8 = 5 and SD = 1, so n50 = 5
    assert coefficient_prior_units(1.0, 4.0, 10) == pytest.approx(5.0)


def test_fixture_error_variance_nu_five():
    pi = build_prior_influence(project(model={"error_degree_of_freedom": "5"}))
    p = pi["error"]["p"]
    assert p == 3
    assert prior_weight(3, p) == pytest.approx(0.5)
    assert prior_weight(9, p) == pytest.approx(0.25)


def test_n50_is_error_prior_mean_over_sd_squared():
    pi = build_prior_influence(project(model={"error_scale": "1.5", "error_degree_of_freedom": "8"}))
    m0 = 8 * 1.5 / 6
    assert pi["m0"] == pytest.approx(m0)
    assert ps(pi)["beta0"] == pytest.approx(m0 / 0.5 ** 2)
    assert ps(pi)["alpha:b"] == pytest.approx(m0 / 0.25 ** 2)


# --- series from the project settings ------------------------------------------------

def test_series_order_labels_and_entities():
    pi = build_prior_influence(project(), "u1")
    assert not pi["missing"]
    assert [s["id"] for s in pi["alpha"]] == ["alpha0", "alpha:a", "alpha:b", "alpha:c"]
    assert [s["label"] for s in pi["alpha"]] == ["α₀ (intercept)", "α: Location", "α: Stress",
                                                 "α: Prev steps"]
    # Only tailoring variables get a beta series; a covariate keeps its entity in both panels
    assert [s["id"] for s in pi["beta"]] == ["beta0", "beta:a", "beta:b"]
    assert [s["label"] for s in pi["beta"]][1] == "β: Location × treatment"
    assert [s["entity"] for s in pi["alpha"]] == [0, 1, 2, 3]
    assert [s["entity"] for s in pi["beta"]] == [0, 1, 2]
    assert pi["error"]["id"] == "sigma2"


def test_decision_points_are_passed_through():
    pi = build_prior_influence(project())
    assert (pi["decision_points_n"], pi["decision_points_period"]) == (4, "Day")
    pi = build_prior_influence(project(intervention={"decision_point_frequency": ""}))
    assert (pi["decision_points_n"], pi["decision_points_period"]) == (None, None)


def test_identical_sds_give_identical_curves_but_distinct_series():
    covs = copy.deepcopy(COVS)
    covs["b"]["main_effect_prior_standard_deviation"] = covs["a"]["main_effect_prior_standard_deviation"]
    p = ps(build_prior_influence(project(covs=covs)))
    assert p["alpha:a"] == p["alpha:b"]


def test_no_tailoring_variables_leaves_only_beta0():
    covs = {"c": COVS["c"]}
    pi = build_prior_influence(project(covs=covs))
    assert [s["id"] for s in pi["beta"]] == ["beta0"]
    assert [s["id"] for s in pi["alpha"]] == ["alpha0", "alpha:c"]


def test_many_predictors():
    covs = {f"k{i:02d}": {"covariate_name": f"X{i}", "tailoring_variable": "yes",
                          "created_on": f"2026-01-{i + 1:02d}",
                          "main_effect_prior_standard_deviation": str(0.1 * (i + 1)),
                          "interaction_coefficient_prior_standard_deviation": "0.3"}
            for i in range(20)}
    pi = build_prior_influence(project(covs=covs))
    assert len(pi["alpha"]) == 21 and len(pi["beta"]) == 21
    assert len({s["id"] for s in all_series(pi)}) == 43


# --- what moves the curves, and what doesn't ------------------------------------------

@pytest.mark.parametrize("change", [
    {"model": {"intercept_prior_mean": "3", "treatment_prior_mean": "-1"}},
    {"model": {"intervention_cost": "0.9"}},
    {"intervention": {"intervention_probability_lower_bound": "0.3",
                      "intervention_probability_upper_bound": "0.6"}},
])
def test_means_cost_and_clipping_do_not_move_the_curves(change):
    base = ps(build_prior_influence(project()))
    assert ps(build_prior_influence(project(**change))) == base


def test_covariate_prior_means_do_not_move_the_curves():
    covs = copy.deepcopy(COVS)
    covs["a"]["main_effect_prior_mean"] = "9"
    covs["a"]["interaction_coefficient_prior_mean"] = "-9"
    assert ps(build_prior_influence(project(covs=covs))) == ps(build_prior_influence(project()))


def test_error_scale_moves_only_the_coefficient_curves():
    base = ps(build_prior_influence(project()))
    bigger = ps(build_prior_influence(project(model={"error_scale": "2"})))
    assert bigger["sigma2"] == base["sigma2"]
    for sid in base:
        if sid != "sigma2":
            assert bigger[sid] == pytest.approx(2 * base[sid])  # noisier outcome: prior lasts longer


def test_degrees_of_freedom_move_coefficients_and_error_in_opposite_directions():
    base = ps(build_prior_influence(project(model={"error_degree_of_freedom": "5"})))
    more = ps(build_prior_influence(project(model={"error_degree_of_freedom": "10"})))
    assert more["sigma2"] > base["sigma2"]
    for sid in base:
        if sid != "sigma2":
            assert more[sid] < base[sid]


def test_one_sd_edit_moves_only_its_own_curve():
    covs = copy.deepcopy(COVS)
    covs["b"]["interaction_coefficient_prior_standard_deviation"] = "0.8"
    base, edited = ps(build_prior_influence(project())), ps(build_prior_influence(project(covs=covs)))
    assert {k for k in base if base[k] != edited[k]} == {"beta:b"}
    # A larger SD: less prior information, faster decline
    assert edited["beta:b"] < base["beta:b"]


# --- missing or invalid settings ------------------------------------------------------

def test_missing_settings_are_listed_and_no_series_are_drawn():
    covs = copy.deepcopy(COVS)
    covs["a"]["main_effect_prior_standard_deviation"] = ""
    pi = build_prior_influence(project(covs=covs, model={"error_degree_of_freedom": "4"}), "u1")
    labels = [label for label, _ in pi["missing"]]
    assert "Covariates Main Effect: standard deviation for Location" in labels
    assert "Error: degrees of freedom (ν), at least 5" in labels
    assert pi["alpha"] == [] and pi["beta"] == [] and pi["error"] is None
    urls = {page["url"] for page in pi["missing_pages"]}
    assert urls == {"/covariates/settings/covariate_main_effect/u1", "/model/settings/main_error/u1"}


@pytest.mark.parametrize("sd", ["0", "-1", "abc", "nan", "inf"])
def test_invalid_sd_is_missing(sd):
    pi = build_prior_influence(project(model={"intercept_prior_standard_deviation": sd}), "u1")
    assert ("Intercept: standard deviation", "/model/settings/intercept/u1") in pi["missing"]


def test_sd_too_extreme_to_plot_is_listed():
    pi = build_prior_influence(project(model={"treatment_prior_standard_deviation": "1e-200"}), "u1")
    assert ("Main Treatment Effect: standard deviation (too extreme to plot)",
            "/model/settings/main_treatment_effect/u1") in pi["missing"]
    assert pi["error"] is None


def test_empty_project():
    pi = build_prior_influence({}, "u1")
    assert pi["missing"] and pi["error"] is None
