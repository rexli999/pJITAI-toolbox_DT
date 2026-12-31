"""Initial delivery probability of Intervention Option A, for the Intervention Cost page.

At the first decision point no data have been collected, so the treatment effect of
Option A over Option B,

    Delta(x) = beta_0 + beta_1 x_1 + ... + beta_K x_K,

follows its prior. With beta_k | sigma^2 ~ N(mu_k, sigma^2 sigma_k^2) and
sigma^2 ~ Scaled-Inv-chi^2(nu, sigma0^2), integrating out sigma^2 gives a Student's t:

    Delta(x) ~ t_nu(m(x), s(x)),
    m(x) = mu_0 + sum_k mu_k x_k,
    s(x) = sqrt(sigma0^2 (sigma_0^2 + sum_k sigma_k^2 x_k^2)),

and the probability of delivering Option A at cost c is P(Delta(x) > c), clipped to the
bounds set on the Intervention Probability page. This is the first-decision-point case of
Eq. (A5) in the pJITAI JBI paper. The page computes the same thing in JavaScript as the
cost changes (studentTSf in intervention_cost.html); this module gives the first values.

The entered "Standard deviation" of a prior is the coefficient's actual (marginal) prior SD,
not the multiplier sigma_k (decided 2026-12-27). Marginally beta_k ~ t_nu(mu_k, sigma0 sigma_k),
whose SD is sigma0 sigma_k sqrt(nu / (nu - 2)), so Eq. (A.7) gives the multiplier:

    sigma_k^2 = SD_k^2 / sigma0^2 * (nu - 2) / nu.

The Error page's "Scale" is sigma0^2 itself. It cancels out of s(x), which becomes
sqrt((nu - 2) / nu * sum_k SD_k^2 x_k^2), but it is still a required setting.
nu must be at least 5 (the Error page enforces it), so nu - 2 > 0.
The Configuration Summary shows the same table, fixed at the saved cost.
"""
import itertools
import math

from scipy.stats import t


def _number(value):
    """A user-entered number, or None when blank or not a number."""
    if value is None or (isinstance(value, str) and value.strip() == ""):
        return None
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def setting_reader(missing):
    """need(value, label, url, positive=False, minimum=None): the setting as a number, or
    None after adding (label, url) to missing when it is blank, not a number or out of range."""
    def need(value, label, url, positive=False, minimum=None):
        x = _number(value)
        if x is None or (positive and x <= 0) or (minimum is not None and x < minimum):
            missing.append((label, url))
            return None
        return x
    return need


def tailoring_covariates(project_details):
    """Tailoring covariates in creation order: the table's column order."""
    covs = project_details.get("covariates") or {}
    return sorted((c for c in covs.values() if c.get("tailoring_variable") == "yes"),
                  key=lambda c: c.get("created_on", ""))


def read_prior(project_details, project_uuid=""):
    """Prior hyperparameters for Delta(x), with beta_0 first, then each tailoring variable.

    Returns mu, sd (the entered marginal SDs) and var (the multipliers sigma_k^2, from Eq. A.7) lists, sigma0_sq, nu, the clipping bounds lower and
    upper (None when unset), and missing: (label, url) for each blank or invalid setting.
    When missing is non-empty the probability can't be computed.
    """
    model = project_details.get("model_settings") or {}
    intervention = project_details.get("intervention_settings") or {}
    missing = []
    mte_url = f"/model/settings/main_treatment_effect/{project_uuid}"
    inter_url = f"/covariates/settings/covariate_interaction_effect/{project_uuid}"
    error_url = f"/model/settings/main_error/{project_uuid}"
    need = setting_reader(missing)

    mu = [need(model.get("treatment_prior_mean"), "Main Treatment Effect: prior mean", mte_url)]
    sd = [need(model.get("treatment_prior_standard_deviation"),
               "Main Treatment Effect: standard deviation", mte_url, positive=True)]
    for c in tailoring_covariates(project_details):
        name = c.get("covariate_name", "")
        mu.append(need(c.get("interaction_coefficient_prior_mean"),
                       f"Covariates Interaction Effect: prior mean for {name}", inter_url))
        sd.append(need(c.get("interaction_coefficient_prior_standard_deviation"),
                       f"Covariates Interaction Effect: standard deviation for {name}",
                       inter_url, positive=True))
    sigma0_sq = need(model.get("error_scale"), "Error: scale (σ₀²)", error_url, positive=True)
    nu = need(model.get("error_degree_of_freedom"), "Error: degrees of freedom (ν), at least 5",
              error_url, minimum=5)

    lower = _number(intervention.get("intervention_probability_lower_bound"))
    upper = _number(intervention.get("intervention_probability_upper_bound"))
    # Eq. (A.7): the multiplier sigma_k^2 that gives beta_k the entered marginal SD
    if sigma0_sq is None or nu is None:
        var = [None] * len(sd)
    else:
        var = [None if s is None else s * s / sigma0_sq * (nu - 2) / nu for s in sd]
    return {"mu": mu, "sd": sd, "var": var,
            "sigma0_sq": sigma0_sq, "nu": nu, "lower": lower, "upper": upper,
            "missing": missing}


def location_scale(x, mu, var, sigma0_sq):
    """m(x) and s(x) of the treatment effect's t distribution; x excludes the leading 1."""
    z = [1.0, *x]
    loc = sum(zk * mk for zk, mk in zip(z, mu))
    scale = math.sqrt(sigma0_sq * sum(zk * zk * vk for zk, vk in zip(z, var)))
    return loc, scale


def clip(p, lower=None, upper=None):
    if lower is not None:
        p = max(lower, p)
    if upper is not None:
        p = min(upper, p)
    return p


def intervention_probability(x, mu, var, sigma0_sq, nu, c, lower=None, upper=None):
    """P(Delta(x) > c) under the prior, clipped to [lower, upper] when given."""
    loc, scale = location_scale(x, mu, var, sigma0_sq)
    return clip(float(t.sf(c, df=nu, loc=loc, scale=scale)), lower, upper)


def build_cost_table(project_details, project_uuid="", cost=None):
    """Rows for the Intervention Cost page's delivery-probability table.

    One column per tailoring variable. Covariates are assumed standardized, so a
    continuous one takes -1, 0 and +1 (one SD below, at and above the mean); a binary one
    takes 0 and 1. Covariates saved before covariate_type existed count as continuous.
    Each row is one combination of values, with its t location and scale and, for the
    given cost (blank counts as 0), its probability. These are None when settings are missing.
    """
    tailoring = tailoring_covariates(project_details)
    levels = []
    for c in tailoring:
        if c.get("covariate_type") == "Binary":
            levels.append([(0, "0"), (1, "1")])
        else:
            levels.append([(-1, "−1 (−1 SD)"), (0, "0 (mean)"), (1, "+1 (+1 SD)")])

    prior = read_prior(project_details, project_uuid)
    c_val = _number(cost)
    c_val = 0.0 if c_val is None else c_val
    rows = []
    for combo in itertools.product(*levels):  # one empty combination when no variables
        x = [v for v, _ in combo]
        row = {"cells": list(combo), "values": x, "loc": None, "scale": None, "prob": None}
        if not prior["missing"]:
            row["loc"], row["scale"] = location_scale(x, prior["mu"], prior["var"], prior["sigma0_sq"])
            row["prob"] = intervention_probability(x, prior["mu"], prior["var"], prior["sigma0_sq"],
                                                   prior["nu"], c_val, prior["lower"], prior["upper"])
        rows.append(row)

    intervention = project_details.get("intervention_settings") or {}
    n = _number(intervention.get("decision_point_frequency"))
    period = intervention.get("decision_point_frequency_time") or None
    if n is None or period is None:
        n, period = None, None
    else:
        n = int(n)
    return {"vars": [c.get("covariate_name", "") for c in tailoring], "rows": rows,
            "decision_points_n": n, "decision_points_period": period,
            "nu": prior["nu"], "lower": prior["lower"], "upper": prior["upper"],
            "missing": prior["missing"], "missing_pages": group_missing(prior["missing"])}


def group_missing(missing):
    """Group (label, url) pairs by settings page, so each page is linked once.

    Labels read "Page: setting"; returns [{"page", "url", "settings"}] in first-seen order.
    """
    pages = {}
    for label, url in missing:
        page, _, setting = label.partition(": ")
        entry = pages.setdefault(url, {"page": page, "url": url, "settings": []})
        if setting:
            entry["settings"].append(setting)
    return list(pages.values())
