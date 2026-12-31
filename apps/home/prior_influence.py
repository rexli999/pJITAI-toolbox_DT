"""How much weight the prior mean keeps as data accrue, for the Configuration Summary.

Model (pJITAI manuscript, Eq. 1 and 7, non-action-centered): eta = (alpha, beta) has prior
eta | sigma^2 ~ N(mu, sigma^2 Sigma) with diagonal Sigma = diag(v_j), and
sigma^2 ~ Scaled-Inv-chi^2(nu, sigma0^2). Every curve is a prior weight

    w(n) = p / (p + n),

the share of the posterior mean that still comes from the prior mean after n observations;
it equals 1/2 at n = p (the "equal-weight point" n50).

* Coefficients (alpha_j, beta_j). With Phi_n^T Phi_n ~ n I (an idealization: standardized,
  uncorrelated design columns), Eq. (A7) gives the posterior mean
  mu_j/(1 + n v_j) + n v_j/(1 + n v_j) * OLS_j, so p = 1/v_j. The researcher enters the
  coefficient's marginal prior SD (see delivery_probability.py), and Eq. (A.7) turns it into
  v_j = SD_j^2 (nu - 2) / (nu sigma0^2), so

      p = 1/v_j = m0 / SD_j^2,   m0 = nu sigma0^2 / (nu - 2) = E[sigma^2] under the prior.

  The error Scale sigma0^2 and nu therefore move these curves; prior means do not.
* Error variance. E[sigma^2 | D_n] = (nu sigma0^2 + Q_n)/(nu + n - 2) splits exactly into
  (nu - 2)/(nu + n - 2) * m0 + n/(nu + n - 2) * Q_n/n, so p = nu - 2, for any design.

Only the curves' p values are computed here; the page draws w(n) from them in JavaScript.
Nothing here touches the Thompson Sampling algorithm.
"""
import math

from apps.home.delivery_probability import _number, group_missing, setting_reader


def prior_weight(n, p):
    """p / (p + n): the prior mean's share of the posterior mean after n observations.

    n must be finite and >= 0; p finite and > 0. Written to avoid overflow for extreme n or p.
    """
    n, p = float(n), float(p)
    if not math.isfinite(n) or n < 0:
        raise ValueError(f"observation count must be finite and >= 0, got {n}")
    if not math.isfinite(p) or p <= 0:
        raise ValueError(f"prior units must be finite and > 0, got {p}")
    if n == 0:
        return 1.0
    if n <= p:
        return 1.0 / (1.0 + n / p)
    r = p / n
    return r / (1.0 + r)


def error_prior_mean(sigma0_sq, nu):
    """m0 = E[sigma^2] = nu sigma0^2 / (nu - 2), for nu > 2."""
    if not nu > 2:
        raise ValueError(f"degrees of freedom must exceed 2, got {nu}")
    return nu * sigma0_sq / (nu - 2)


def coefficient_prior_units(sd, sigma0_sq, nu):
    """1/v_j = m0 / SD^2: the observations the coefficient's prior is worth (its n50)."""
    return error_prior_mean(sigma0_sq, nu) / sd / sd


def _covariates_in_order(project_details):
    covs = project_details.get("covariates") or {}
    return sorted(covs.items(), key=lambda item: item[1].get("created_on", ""))


def build_prior_influence(project_details, project_uuid=""):
    """The series for the three panels.

    Returns alpha and beta (lists) and error (one series), each series
    {"id", "label", "entity", "p"}, where p is also the equal-weight point n50 and entity
    (0 for the intercept / main treatment effect, k for the k-th covariate in creation order)
    lets a covariate keep one line style in both coefficient panels. Also m0 (the prior mean
    of sigma^2), nu, sigma0_sq, the decision-point frequency, and missing / missing_pages
    (as in build_cost_table). When missing is non-empty the series are empty.
    """
    model = project_details.get("model_settings") or {}
    intervention = project_details.get("intervention_settings") or {}
    missing = []
    need = setting_reader(missing)
    intercept_url = f"/model/settings/intercept/{project_uuid}"
    main_url = f"/covariates/settings/covariate_main_effect/{project_uuid}"
    mte_url = f"/model/settings/main_treatment_effect/{project_uuid}"
    inter_url = f"/covariates/settings/covariate_interaction_effect/{project_uuid}"
    error_url = f"/model/settings/main_error/{project_uuid}"

    covariates = _covariates_in_order(project_details)
    entity = {key: i + 1 for i, (key, _) in enumerate(covariates)}

    # Each row: (id, label, entity, entered SD, settings label, settings url)
    alpha = [("alpha0", "α₀ (intercept)", 0, model.get("intercept_prior_standard_deviation"),
              "Intercept: standard deviation", intercept_url)]
    for key, c in covariates:
        name = c.get("covariate_name", "")
        alpha.append((f"alpha:{key}", f"α: {name}", entity[key],
                      c.get("main_effect_prior_standard_deviation"),
                      f"Covariates Main Effect: standard deviation for {name}", main_url))
    beta = [("beta0", "β₀ (main treatment effect)", 0,
             model.get("treatment_prior_standard_deviation"),
             "Main Treatment Effect: standard deviation", mte_url)]
    for key, c in covariates:
        if c.get("tailoring_variable") != "yes":
            continue
        name = c.get("covariate_name", "")
        beta.append((f"beta:{key}", f"β: {name} × treatment", entity[key],
                     c.get("interaction_coefficient_prior_standard_deviation"),
                     f"Covariates Interaction Effect: standard deviation for {name}", inter_url))

    alpha = [row[:3] + (need(row[3], row[4], row[5], positive=True),) + row[4:] for row in alpha]
    beta = [row[:3] + (need(row[3], row[4], row[5], positive=True),) + row[4:] for row in beta]
    sigma0_sq = need(model.get("error_scale"), "Error: scale (σ₀²)", error_url, positive=True)
    nu = need(model.get("error_degree_of_freedom"), "Error: degrees of freedom (ν), at least 5",
              error_url, minimum=5)

    def series(rows):
        out = []
        for sid, label, ent, sd, setting, url in rows:
            p = coefficient_prior_units(sd, sigma0_sq, nu)
            if not (math.isfinite(p) and p > 0):  # an SD so extreme that 1/v over- or underflows
                missing.append((setting + " (too extreme to plot)", url))
            out.append({"id": sid, "label": label, "entity": ent, "p": p})
        return out

    result = {"alpha": [], "beta": [], "error": None, "m0": None,
              "sigma0_sq": sigma0_sq, "nu": nu}
    if not missing:
        alpha_series, beta_series = series(alpha), series(beta)
        if not missing:
            result.update(alpha=alpha_series, beta=beta_series, m0=error_prior_mean(sigma0_sq, nu),
                          error={"id": "sigma2", "label": "σ² (error variance)", "entity": None,
                                 "p": nu - 2})

    n_dp = _number(intervention.get("decision_point_frequency"))
    period = intervention.get("decision_point_frequency_time") or None
    if n_dp is None or n_dp <= 0 or period is None:
        n_dp, period = None, None
    result.update(decision_points_n=n_dp, decision_points_period=period,
                  missing=missing, missing_pages=group_missing(missing))
    return result
